package com.compactai.research.knowledge;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.sqlite.SQLiteConfig;

import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Read-only view of the materials knowledge index ({@code knowledge.db}, built by
 * {@code python -m backend.knowledge.ingest}). Provides BM25 retrieval for Fizi, dataset profiles and
 * chart series. It never writes to the index and never reads files outside the materials folder.
 */
public class KnowledgeStore {

    private static final Logger log = LoggerFactory.getLogger("compactai.knowledge");
    public static final Pattern DATASET_ID = Pattern.compile("^[a-z0-9_]{1,80}$");
    private static final Pattern VA_EXPORT = Pattern.compile("Exported\\s+(\\S+\\.va)\\b");
    public static final Pattern PLOT_ID = Pattern.compile("^[a-z0-9_]{1,40}$");
    private static final Pattern TOKEN = Pattern.compile("[\\p{L}\\p{N}][\\p{L}\\p{N}_]*");
    private static final Set<String> STOP = Set.of(
            "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "how", "i", "in", "is", "it",
            "its", "me", "of", "on", "or", "please", "show", "tell", "that", "the", "their", "there", "these", "this", "to",
            "use", "used", "using", "was", "what", "when", "where", "which", "who", "why", "with", "you", "your", "about",
            "explain", "describe", "give", "between", "into", "than", "then", "they", "we", "our", "my", "has", "have", "did",
            "will", "would", "should", "could", "fizi", "briefly", "short", "detail", "details");
    private static final Set<String> RESULT_WORDS = Set.of("rmse", "r2", "r²", "accuracy", "error", "result", "results", "performance",
            "nll", "ks", "transfer", "zero", "shot", "scratch", "fom", "foms", "vth", "ion", "ioff", "trained", "training", "test",
            "held", "convergence", "well", "perform", "performed", "accurate", "accurately", "fit", "fits", "reach", "reached", "obtained", "got", "epoch", "epochs", "loss", "mse", "metric", "metrics", "compare", "comparison", "achieved", "score");
    private static final Set<String> CODE_WORDS = Set.of("architecture", "layer", "layers", "parameters", "parameter", "class", "code",
            "verilog", "hyperparameter", "hyperparameters", "optimizer", "activation", "activations", "implementation", "implemented",
            "export", "exporter", "va", "function", "module", "lr", "hidden", "neurons", "structure", "structured", "built");
    private static final Set<String> FIGURE_WORDS = Set.of("figure", "figures", "image", "images", "plot", "plots", "screenshot", "picture");
    /** Spellings the tokenizer keeps apart: the question's form, then the form used in the materials. */
    private static final Map<String, String> ALIASES = Map.of("r2", "r²", "rsquared", "r²", "um", "µm", "uc", "µc", "ohm", "ω");
    private static final Set<String> DATA_WORDS = Set.of("dataset", "datasets", "data", "column", "columns", "rows", "range", "ranges",
            "csv", "measured", "measurement", "sweep", "sweeps", "bias", "grid", "samples", "file", "files", "units", "unit");

    public record Hit(long id, String path, String device, String kind, String title, String section, String locator, String text,
                      double score) {}

    public record Device(String id, String name, String kind, List<String> keywords) {}

    private final Path db;
    private final ObjectMapper mapper;
    private volatile long loadedAt;
    private volatile Map<String, Device> devices = Map.of();

    public KnowledgeStore(Path db, ObjectMapper mapper) {
        this.db = db.toAbsolutePath();
        this.mapper = mapper;
    }

    public boolean available() {
        return Files.isRegularFile(db);
    }

    private Connection open() throws SQLException {
        if (!available()) throw new SQLException("knowledge index not built");
        SQLiteConfig cfg = new SQLiteConfig();
        cfg.setReadOnly(true);
        cfg.setBusyTimeout(3000);
        return cfg.createConnection("jdbc:sqlite:" + db);
    }

    // ------------------------------------------------------------------------------------------
    // devices & status

    @SuppressWarnings("unchecked")
    public Map<String, Device> devices() {
        long now = System.nanoTime();
        if (loadedAt != 0 && now - loadedAt < 10_000_000_000L) return devices;
        Map<String, Device> out = new LinkedHashMap<>();
        try (Connection c = open(); PreparedStatement ps = c.prepareStatement("SELECT value FROM meta WHERE key = 'devices'");
             ResultSet rs = ps.executeQuery()) {
            if (rs.next()) {
                Map<String, Map<String, Object>> raw = mapper.readValue(rs.getString(1), LinkedHashMap.class);
                raw.forEach((id, d) -> out.put(id, new Device(id, String.valueOf(d.get("name")), String.valueOf(d.get("kind")),
                        d.get("keywords") instanceof List<?> k ? k.stream().map(String::valueOf).toList() : List.of())));
            }
        } catch (SQLException | IOException e) {
            log.debug("devices unavailable: {}", e.getMessage());
        }
        devices = out;
        loadedAt = now;
        return out;
    }

    public Map<String, Object> status() {
        Map<String, Object> s = new LinkedHashMap<>();
        s.put("available", available());
        if (!available()) {
            s.put("detail", "Run: python -m backend.knowledge.ingest");
            return s;
        }
        try (Connection c = open()) {
            s.put("files", scalar(c, "SELECT COUNT(*) FROM files"));
            s.put("indexed_files", scalar(c, "SELECT COUNT(*) FROM files WHERE status = 'indexed'"));
            s.put("failed_files", scalar(c, "SELECT COUNT(*) FROM files WHERE status = 'failed'"));
            s.put("chunks", scalar(c, "SELECT COUNT(*) FROM chunks"));
            s.put("datasets", scalar(c, "SELECT COUNT(*) FROM datasets"));
            try (PreparedStatement ps = c.prepareStatement("SELECT value FROM meta WHERE key = 'indexed_at'"); ResultSet rs = ps.executeQuery()) {
                if (rs.next()) s.put("indexed_at", java.time.Instant.ofEpochMilli((long) (Double.parseDouble(rs.getString(1)) * 1000)).toString());
            }
        } catch (SQLException e) {
            s.put("available", false);
            s.put("detail", "Knowledge index unreadable");
        }
        return s;
    }

    private static long scalar(Connection c, String sql) throws SQLException {
        try (PreparedStatement ps = c.prepareStatement(sql); ResultSet rs = ps.executeQuery()) {
            return rs.next() ? rs.getLong(1) : 0;
        }
    }

    /** Devices with their source files and datasets, for the Device Library. */
    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> library() {
        if (!available()) return List.of();
        Map<String, Map<String, Object>> byDevice = new LinkedHashMap<>();
        for (Device d : devices().values()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", d.id());
            m.put("name", d.name());
            m.put("kind", d.kind());
            m.put("files", new ArrayList<>());
            m.put("datasets", new ArrayList<>());
            m.put("verilog_a", new ArrayList<>());
            byDevice.put(d.id(), m);
        }
        try (Connection c = open()) {
            try (PreparedStatement ps = c.prepareStatement(
                    "SELECT path, device, kind, title, status, detail FROM files WHERE status != 'duplicate' ORDER BY path");
                 ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    Map<String, Object> d = byDevice.get(rs.getString(2));
                    if (d == null) continue;
                    Map<String, Object> f = new LinkedHashMap<>();
                    f.put("path", rs.getString(1));
                    f.put("kind", rs.getString(3));
                    f.put("title", rs.getString(4));
                    f.put("status", rs.getString(5));
                    f.put("detail", rs.getString(6));
                    ((List<Object>) d.get("files")).add(f);
                }
            }
            try (PreparedStatement ps = c.prepareStatement("SELECT id, device, profile FROM datasets ORDER BY path");
                 ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    Map<String, Object> d = byDevice.get(rs.getString(2));
                    if (d == null) continue;
                    Map<String, Object> p = mapper.readValue(rs.getString(3), LinkedHashMap.class);
                    Map<String, Object> slim = new LinkedHashMap<>();
                    for (String k : List.of("id", "file", "title", "rows", "group_by", "plots", "notes", "arrays", "analysis")) {
                        if (p.containsKey(k)) slim.put(k, p.get(k));
                    }
                    if (p.get("groups") instanceof List<?> gs) slim.put("groups", gs.stream().map(g -> ((Map<String, Object>) g).get("key")).toList());
                    if (p.get("columns") instanceof List<?> cols) {
                        Map<String, Object> units = new LinkedHashMap<>();
                        for (Object col : cols) {
                            Map<String, Object> cm = (Map<String, Object>) col;
                            units.put(String.valueOf(cm.get("name")), cm.get("unit"));
                        }
                        slim.put("units", units);
                    }
                    ((List<Object>) d.get("datasets")).add(slim);
                }
            }
            // Verilog-A modules a notebook reports having exported, as printed in its recorded output.
            try (PreparedStatement ps = c.prepareStatement(
                    "SELECT device, path, locator, text FROM chunks WHERE kind = 'recorded_result' AND text LIKE '%Exported %.va%' ORDER BY path, id");
                 ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    Map<String, Object> d = byDevice.get(rs.getString(1));
                    if (d == null) continue;
                    var m = VA_EXPORT.matcher(rs.getString(4));
                    while (m.find()) {
                        Map<String, Object> va = new LinkedHashMap<>();
                        va.put("module", m.group(1).replaceAll(".*/", ""));
                        va.put("reported_path", m.group(1));
                        va.put("source", rs.getString(2) + " · " + rs.getString(3));
                        List<Object> list = (List<Object>) d.get("verilog_a");
                        if (list.stream().noneMatch(o -> ((Map<?, ?>) o).get("module").equals(va.get("module")))) list.add(va);
                    }
                }
            }
        } catch (SQLException | IOException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
        return new ArrayList<>(byDevice.values());
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> dataset(String id) {
        if (!DATASET_ID.matcher(id).matches()) throw ApiProblem.notFound("Dataset not found.");
        try (Connection c = open(); PreparedStatement ps = c.prepareStatement("SELECT profile FROM datasets WHERE id = ?")) {
            ps.setString(1, id);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) throw ApiProblem.notFound("Dataset not found.");
                return mapper.readValue(rs.getString(1), LinkedHashMap.class);
            }
        } catch (SQLException | IOException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
    }

    /** Chart series of one plot and group, exactly as stored by the indexer. */
    public Map<String, Object> series(String id, String plot, String group) {
        if (!DATASET_ID.matcher(id).matches() || !PLOT_ID.matcher(plot).matches() || group.length() > 120) {
            throw ApiProblem.notFound("Series not found.");
        }
        try (Connection c = open(); PreparedStatement ps = c.prepareStatement("SELECT data FROM series WHERE dataset = ? AND plot = ? AND grp = ?")) {
            ps.setString(1, id);
            ps.setString(2, plot);
            ps.setString(3, group);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) throw ApiProblem.notFound("Series not found.");
                Map<String, Object> out = new LinkedHashMap<>();
                out.put("dataset", id);
                out.put("plot", plot);
                out.put("group", group);
                out.put("series", mapper.readValue(rs.getString(1), List.class));
                return out;
            }
        } catch (SQLException | IOException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
    }

    /** The source file of a dataset, resolved inside the indexed materials folder only. */
    public Path datasetFile(String id) {
        Map<String, Object> p = dataset(id);
        try (Connection c = open(); PreparedStatement ps = c.prepareStatement("SELECT value FROM meta WHERE key = 'materials_dir'");
             ResultSet rs = ps.executeQuery()) {
            if (!rs.next()) throw ApiProblem.notFound("Dataset file not found.");
            Path root = Path.of(rs.getString(1)).toAbsolutePath().normalize();
            Path file = root.resolve(String.valueOf(p.get("file"))).normalize();
            if (!file.startsWith(root) || !Files.isRegularFile(file)) throw ApiProblem.notFound("Dataset file not found.");
            return file;
        } catch (SQLException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
    }

    // ------------------------------------------------------------------------------------------
    // device workspace

    /** One device: its files, datasets and Verilog-A reports (as in library()), plus notebook structure and figures. */
    @SuppressWarnings("unchecked")
    public Map<String, Object> workspace(String deviceId) {
        if (deviceId == null || !DATASET_ID.matcher(deviceId).matches()) throw ApiProblem.invalidInput("Invalid device id.");
        Map<String, Object> device = library().stream().filter(d -> deviceId.equals(d.get("id"))).findFirst()
                .orElseThrow(() -> ApiProblem.notFound("Device '" + deviceId + "' is not in the materials index."));
        Map<String, Object> out = new LinkedHashMap<>(device);
        List<Object> notebooks = new ArrayList<>();
        List<Object> figures = new ArrayList<>();
        try (Connection c = open()) {
            try (PreparedStatement ps = c.prepareStatement("SELECT path, data FROM notebooks WHERE device = ? ORDER BY path")) {
                ps.setString(1, deviceId);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        Map<String, Object> nb = new LinkedHashMap<>();
                        nb.put("path", rs.getString(1));
                        nb.putAll(mapper.readValue(rs.getString(2), Map.class));
                        notebooks.add(nb);
                    }
                }
            }
            try (PreparedStatement ps = c.prepareStatement(
                    "SELECT id, path, locator, section, caption, source FROM figures WHERE device = ? ORDER BY source DESC, path, rowid")) {
                ps.setString(1, deviceId);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        Map<String, Object> f = new LinkedHashMap<>();
                        f.put("id", rs.getString(1));
                        f.put("path", rs.getString(2));
                        f.put("locator", rs.getString(3));
                        f.put("section", rs.getString(4));
                        f.put("caption", rs.getString(5));
                        f.put("source", rs.getString(6));
                        figures.add(f);
                    }
                }
            }
        } catch (SQLException | IOException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
        out.put("notebooks", notebooks);
        out.put("figures", figures);
        // Full profiles (columns with units and ranges), with the analysis title the library view also carries.
        List<Object> full = new ArrayList<>();
        for (Object o : (List<Object>) device.get("datasets")) {
            Map<String, Object> slim = (Map<String, Object>) o;
            Map<String, Object> p = new LinkedHashMap<>(dataset(String.valueOf(slim.get("id"))));
            p.putIfAbsent("groups", slim.get("groups"));
            p.put("groups", slim.get("groups"));
            p.put("units", slim.get("units"));
            full.add(p);
        }
        out.put("datasets", full);
        return out;
    }

    public static final Pattern FIGURE_ID = Pattern.compile("^[0-9a-f]{20}$");

    /** The image file of a figure: an extracted notebook figure or an image in the materials folder. */
    public Path figureFile(String id) {
        if (id == null || !FIGURE_ID.matcher(id).matches()) throw ApiProblem.invalidInput("Invalid figure id.");
        try (Connection c = open();
             PreparedStatement ps = c.prepareStatement("SELECT source, file FROM figures WHERE id = ?")) {
            ps.setString(1, id);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) throw ApiProblem.notFound("Figure not found.");
                Path root;
                if ("notebook".equals(rs.getString(1))) {
                    root = db.getParent().resolve("knowledge_figures").toAbsolutePath().normalize();
                } else {
                    try (PreparedStatement m = c.prepareStatement("SELECT value FROM meta WHERE key = 'materials_dir'");
                         ResultSet mr = m.executeQuery()) {
                        if (!mr.next()) throw ApiProblem.notFound("Figure not found.");
                        root = Path.of(mr.getString(1)).toAbsolutePath().normalize();
                    }
                }
                Path file = root.resolve(rs.getString(2)).normalize();
                String name = file.getFileName().toString().toLowerCase(Locale.ROOT);
                boolean image = name.endsWith(".png") || name.endsWith(".jpg") || name.endsWith(".jpeg");
                if (!file.startsWith(root) || !image || !Files.isRegularFile(file)) throw ApiProblem.notFound("Figure not found.");
                return file;
            }
        } catch (SQLException e) {
            throw ApiProblem.dependencyUnavailable("The knowledge index could not be read.");
        }
    }

    // ------------------------------------------------------------------------------------------
    // retrieval

    /** Query terms: lower-case words and numbers, stop words removed, at most 16. */
    public static List<String> terms(String text) {
        Set<String> out = new LinkedHashSet<>();
        var m = TOKEN.matcher(text.toLowerCase(Locale.ROOT).replace("–", " ").replace("-", " "));
        while (m.find() && out.size() < 16) {
            String t = m.group();
            if (t.length() < 2 && !Character.isDigit(t.charAt(0))) continue;
            if (!STOP.contains(t)) out.add(t);
        }
        return List.copyOf(out);
    }

    /** Devices the text mentions, by the manifest's keywords. */
    public Set<String> mentionedDevices(String text) {
        String low = " " + text.toLowerCase(Locale.ROOT) + " ";
        Set<String> out = new LinkedHashSet<>();
        for (Device d : devices().values()) {
            if (low.contains(d.name().toLowerCase(Locale.ROOT)) || d.keywords().stream().anyMatch(k -> containsWord(low, k))) out.add(d.id());
        }
        return out;
    }

    private static boolean containsWord(String haystack, String word) {
        int i = haystack.indexOf(word);
        while (i >= 0) {
            boolean left = i == 0 || !Character.isLetterOrDigit(haystack.charAt(i - 1));
            int end = i + word.length();
            boolean right = end >= haystack.length() || !Character.isLetterOrDigit(haystack.charAt(end));
            if (left && right) return true;
            i = haystack.indexOf(word, i + 1);
        }
        return false;
    }

    /**
     * BM25 retrieval with intent and device re-ranking. {@code focus} (e.g. the previous question)
     * only contributes device hints. Returns at most {@code k} chunks within {@code maxChars}.
     */
    public List<Hit> search(String question, String focus, int k, int maxChars) {
        List<String> terms = terms(question);
        if (terms.isEmpty() || !available()) return List.of();
        Set<String> devs = mentionedDevices(question);
        if (devs.isEmpty() && focus != null) devs = mentionedDevices(focus);
        Set<String> qset = Set.copyOf(terms);
        boolean wantsResults = qset.stream().anyMatch(RESULT_WORDS::contains);
        boolean wantsCode0 = qset.stream().anyMatch(CODE_WORDS::contains);
        boolean wantsData = qset.stream().anyMatch(DATA_WORDS::contains);

        List<String> expanded = new ArrayList<>();
        for (String t : terms) {
            expanded.add(t);
            if (ALIASES.containsKey(t)) expanded.add(ALIASES.get(t));
        }
        boolean wantsFigure = qset.stream().anyMatch(FIGURE_WORDS::contains);
        boolean wantsCode = wantsCode0 || question.toLowerCase(Locale.ROOT).contains("learning rate");
        String match = String.join(" OR ", expanded.stream().map(t -> "\"" + t.replace("\"", "") + "\"").toList());
        List<Hit> candidates = new ArrayList<>();
        try (Connection c = open(); PreparedStatement ps = c.prepareStatement("""
                SELECT c.id, c.path, c.device, c.kind, c.title, c.section, c.locator, c.text, bm25(chunks_fts, 1.0, 0.5, 0.5) AS s
                FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid
                WHERE chunks_fts MATCH ? ORDER BY s LIMIT 60""")) {
            ps.setString(1, match);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    candidates.add(new Hit(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getString(5),
                            rs.getString(6), rs.getString(7), rs.getString(8), -rs.getDouble(9)));
                }
            }
        } catch (SQLException e) {
            log.debug("search failed: {}", e.getMessage());
            return List.of();
        }
        List<Hit> scored = new ArrayList<>();
        for (Hit h : candidates) {
            String low = (h.section() + " " + h.title() + " " + h.text()).toLowerCase(Locale.ROOT);
            long matched = terms.stream().filter(t -> low.contains(t.length() > 5 ? t.substring(0, 5) : t)
                    || (ALIASES.containsKey(t) && low.contains(ALIASES.get(t)))).count();
            if (terms.size() >= 2 && matched < 2) continue; // one common word is not enough evidence
            double s = h.score() * (0.6 + 0.4 * matched / terms.size());
            if (!devs.isEmpty()) s *= devs.contains(h.device()) ? 1.6 : 0.45;
            String sec = h.section() == null ? "" : h.section().toLowerCase(Locale.ROOT);
            long inSection = terms.stream().filter(t -> t.length() > 3 && sec.contains(t.length() > 5 ? t.substring(0, 5) : t)).count();
            if (inSection > 0 && ("notebook_text".equals(h.kind()) || wantsResults && "recorded_result".equals(h.kind())))
                s *= 1.0 + 0.35 * Math.min(3, inSection);
            switch (h.kind()) {
                case "recorded_result" -> s *= wantsResults ? 2.4 : 0.9;
                case "notebook_text" -> s *= wantsResults && !wantsCode ? 0.8 : 1.0;
                case "code" -> s *= wantsCode ? 1.25 : 0.55;
                case "dataset" -> s *= wantsData ? 1.6 : 0.85;
                case "figure" -> s *= wantsFigure ? 1.0 : 0.3;
                default -> { }
            }
            // Weak code or figure matches only cost prompt time on a general question.
            if ((h.kind().equals("code") && !wantsCode || h.kind().equals("figure") && !wantsFigure) && s < 10) continue;
            scored.add(new Hit(h.id(), h.path(), h.device(), h.kind(), h.title(), h.section(), h.locator(), h.text(), s));
        }
        scored.sort((a, b) -> Double.compare(b.score(), a.score()));
        List<Hit> out = new ArrayList<>();
        Map<String, Integer> perSection = new HashMap<>();
        int used = 0;
        double top = scored.isEmpty() ? 0 : scored.getFirst().score();
        for (Hit h : scored) {
            if (out.size() >= k || h.score() < top * 0.4) break;
            String key = h.path() + "|" + h.section();
            if (perSection.merge(key, 1, Integer::sum) > 2) continue;
            String text = h.text().length() > 900 ? h.text().substring(0, 900) + " …" : h.text();
            if (used + text.length() > maxChars && !out.isEmpty()) continue;
            used += text.length();
            out.add(new Hit(h.id(), h.path(), h.device(), h.kind(), h.title(), h.section(), h.locator(), text, h.score()));
        }
        return out;
    }
}
