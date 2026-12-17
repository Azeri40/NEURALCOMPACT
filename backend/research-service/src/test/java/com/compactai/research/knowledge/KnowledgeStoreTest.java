package com.compactai.research.knowledge;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.Statement;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.databind.ObjectMapper;

/** Retrieval ranking and safety of the knowledge index, on a small index with the indexer's schema. */
class KnowledgeStoreTest {

    @TempDir
    static Path dir;
    static KnowledgeStore store;

    static final String SCHEMA = """
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE files(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER NOT NULL, device TEXT, kind TEXT NOT NULL,
              title TEXT, status TEXT NOT NULL, detail TEXT, duplicate_of TEXT, parser INTEGER NOT NULL, indexed_at REAL NOT NULL);
            CREATE TABLE chunks(id INTEGER PRIMARY KEY, path TEXT NOT NULL, device TEXT, kind TEXT NOT NULL, title TEXT,
              section TEXT, locator TEXT, text TEXT NOT NULL);
            CREATE VIRTUAL TABLE chunks_fts USING fts5(text, section, title, content='chunks', content_rowid='id',
              tokenize='porter unicode61 remove_diacritics 2');
            CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN
              INSERT INTO chunks_fts(rowid, text, section, title) VALUES (new.id, new.text, new.section, new.title); END;
            CREATE TABLE datasets(id TEXT PRIMARY KEY, path TEXT NOT NULL, device TEXT, title TEXT, profile TEXT NOT NULL);
            CREATE TABLE series(dataset TEXT NOT NULL, plot TEXT NOT NULL, grp TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(dataset, plot, grp));
            """;

    @BeforeAll
    static void build() throws Exception {
        Path materials = Files.createDirectories(dir.resolve("materials"));
        Files.writeString(materials.resolve("iv.csv"), "V,I,W\n0.1,1e-6,5e-09\n0.2,2e-6,5e-09\n0.1,3e-6,1e-08\n");
        Path db = dir.resolve("knowledge.db");
        try (Connection c = DriverManager.getConnection("jdbc:sqlite:" + db); Statement st = c.createStatement()) {
            for (String sql : SCHEMA.split(";\\s*\\n")) if (!sql.isBlank()) st.execute(sql.contains("BEGIN") ? sql + ";" : sql);
            st.execute("INSERT INTO meta VALUES ('materials_dir', '" + materials.toString().replace("'", "''") + "')");
            st.execute("""
                    INSERT INTO meta VALUES ('devices', '{"rram": {"name": "RRAM", "kind": "memory", "keywords": ["reram", "rram"]},
                      "gaa_fet": {"name": "GAA-FET", "kind": "transistor", "keywords": ["gaa"]}}')""");
            insert(c, "nb.ipynb", "rram", "recorded_result", "5. Transfer Learning", "Target Line: W = 10 nm. [TL W=10nm] Test R²: 0.9702 log10-RMSE 0.221 dec");
            insert(c, "nb.ipynb", "rram", "code", "5. Transfer Learning", "def transfer_learning(model, W): R² = r2_score(y, p) # transfer W 10 nm");
            insert(c, "nb.ipynb", "rram", "notebook_text", "3. PiRNN Architecture", "The recurrent cell evolves the filament gap state; the conduction head uses sinh(V).");
            insert(c, "gaa.ipynb", "gaa_fet", "recorded_result", "Stage 1", "Base GAA log-RMSE 0.0243 dec R²=0.99972 transfer learning W 10");
            insert(c, "code.ipynb", "gaa_fet", "code", "FoM", "dibl = (vth_lin - vth_sat) / (vd_sat - vd_lin) # mean of curves");
            st.execute("INSERT INTO datasets VALUES ('iv', 'iv.csv', 'rram', 'I-V', '{\"id\":\"iv\",\"file\":\"iv.csv\",\"title\":\"I-V\"}')");
            st.execute("INSERT INTO datasets VALUES ('evil', '../secret.csv', 'rram', 'x', '{\"id\":\"evil\",\"file\":\"../secret.csv\"}')");
        }
        store = new KnowledgeStore(db, new ObjectMapper());
    }

    static void insert(Connection c, String path, String device, String kind, String section, String text) throws Exception {
        try (PreparedStatement ps = c.prepareStatement("INSERT INTO chunks(path, device, kind, title, section, locator, text) VALUES (?,?,?,?,?,?,?)")) {
            ps.setString(1, path);
            ps.setString(2, device);
            ps.setString(3, kind);
            ps.setString(4, path);
            ps.setString(5, section);
            ps.setString(6, "cell 1");
            ps.setString(7, text);
            ps.executeUpdate();
        }
    }

    @Test
    void resultQuestionsPreferRecordedResultsOfTheNamedDevice() {
        List<KnowledgeStore.Hit> hits = store.search("What R2 did the ReRAM model reach on W = 10 nm after transfer learning?", null, 3, 4000);
        assertThat(hits).isNotEmpty();
        assertThat(hits.getFirst().kind()).isEqualTo("recorded_result");
        assertThat(hits.getFirst().device()).isEqualTo("rram"); // "R2" also matches the "R²" spelling
    }

    @Test
    void weakCodeMatchesAreDroppedForGeneralQuestions() {
        assertThat(store.search("What does DIBL mean?", null, 3, 4000)).isEmpty();
    }

    @Test
    void architectureQuestionsFindTheArchitectureSection() {
        List<KnowledgeStore.Hit> hits = store.search("Describe the PiRNN architecture for RRAM", null, 2, 4000);
        assertThat(hits).extracting(KnowledgeStore.Hit::section).contains("3. PiRNN Architecture");
    }

    @Test
    void deviceHintsComeFromTheFocusText() {
        List<KnowledgeStore.Hit> hits = store.search("transfer learning W 10 results", "Tell me about the GAA FET", 1, 4000);
        assertThat(hits.getFirst().device()).isEqualTo("gaa_fet");
    }

    @Test
    void queryTermsDropStopWordsAndPunctuation() {
        assertThat(KnowledgeStore.terms("What is the R² of \"PiRNN\" (W=10 nm)?")).containsExactly("r²", "pirnn", "10", "nm"); // single letters carry no signal
        assertThat(store.search("\" OR * NEAR( ) -", null, 3, 4000)).isEmpty(); // FTS syntax is never passed through
    }

    @Test
    void datasetFilesResolveOnlyInsideTheMaterialsFolder() {
        assertThat(store.datasetFile("iv")).endsWith(Path.of("iv.csv"));
        assertThatThrownBy(() -> store.datasetFile("evil")).isInstanceOf(ApiProblem.class);
        assertThatThrownBy(() -> store.dataset("../x")).isInstanceOf(ApiProblem.class);
        assertThatThrownBy(() -> store.series("iv", "pl;ot", "all")).isInstanceOf(ApiProblem.class);
    }

    @Test
    void datasetQueryReturnsExactRows() {
        Map<String, Object> out = DatasetQuery.run(store.datasetFile("iv"), Map.of("W", 5e-9), List.of("V", "I"), 10);
        assertThat(out.get("matched_rows")).isEqualTo(2);
        assertThat(out.get("rows")).asList().first().isEqualTo(Map.of("V", "0.1", "I", "1e-6"));
        assertThatThrownBy(() -> DatasetQuery.run(store.datasetFile("iv"), Map.of("nope", 1), List.of(), 5)).isInstanceOf(ApiProblem.class);
    }

    @Test
    void libraryGroupsDatasetsByDevice() {
        List<Map<String, Object>> lib = store.library();
        assertThat(lib).extracting(d -> d.get("id")).containsExactly("rram", "gaa_fet");
        assertThat(store.mentionedDevices("compare the ReRAM and GAA devices")).containsExactlyInAnyOrder("rram", "gaa_fet");
    }
}
