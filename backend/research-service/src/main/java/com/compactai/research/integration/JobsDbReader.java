package com.compactai.research.integration;

import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

import org.sqlite.SQLiteConfig;

/**
 * Read-only, schema-inspecting reader for the Job Gateway's SQLite ledger ({@code jobs.db}).
 * Opened with {@code mode=ro} and {@code PRAGMA query_only}; this service never writes to it.
 * Columns are mapped by name; a missing column becomes null rather than an invented value.
 */
public class JobsDbReader {

    public static class Unavailable extends Exception {
        public Unavailable(String message) { super(message, null, false, false); }
    }

    static final Map<String, List<String>> COLUMN_ALIASES = new LinkedHashMap<>();
    static {
        COLUMN_ALIASES.put("job_id", List.of("job_id", "jobid", "slurm_job_id", "slurm_id", "id"));
        COLUMN_ALIASES.put("run_id", List.of("run_id", "run"));
        COLUMN_ALIASES.put("state", List.of("state", "status", "slurm_state"));
        COLUMN_ALIASES.put("job_name", List.of("job_name", "name"));
        COLUMN_ALIASES.put("owner", List.of("owner", "requester", "user", "submitted_by"));
        COLUMN_ALIASES.put("gpu_slice", List.of("slice", "gres", "gpu_slice", "partition"));
        COLUMN_ALIASES.put("submitted_at", List.of("submitted_at", "submit_time", "created_at", "submitted"));
        COLUMN_ALIASES.put("started_at", List.of("started_at", "start_time", "started"));
        COLUMN_ALIASES.put("ended_at", List.of("ended_at", "end_time", "finished_at", "ended"));
        COLUMN_ALIASES.put("reason", List.of("reason", "pending_reason", "state_reason"));
        COLUMN_ALIASES.put("cpus", List.of("cpus", "cpus_per_task", "n_cpus"));
        COLUMN_ALIASES.put("mem", List.of("mem", "memory", "mem_gb"));
        COLUMN_ALIASES.put("time_limit", List.of("time_limit", "timelimit", "requested_time", "max_minutes"));
        COLUMN_ALIASES.put("elapsed_s", List.of("elapsed_s", "elapsed"));
        COLUMN_ALIASES.put("template", List.of("template", "sbatch_template"));
    }
    static final int MAX_ROWS = 2000;
    private static final Pattern SQL_IDENTIFIER = Pattern.compile("^[A-Za-z_][A-Za-z0-9_]{0,63}$");

    private final Path dbPath;
    private volatile long cachedAt;
    private volatile List<Map<String, Object>> cache;

    public JobsDbReader(Path dbPath) {
        this.dbPath = dbPath;
    }

    public boolean isAvailable() {
        return Files.isRegularFile(dbPath);
    }

    private Connection connect() throws Unavailable, SQLException {
        if (!isAvailable()) throw new Unavailable("jobs.db not found");
        SQLiteConfig config = new SQLiteConfig();
        config.setReadOnly(true);
        config.setBusyTimeout(2000);
        String uri = "jdbc:sqlite:file:" + dbPath.toAbsolutePath().toString().replace('\\', '/') + "?mode=ro";
        Connection conn = config.createConnection(uri);
        try (Statement st = conn.createStatement()) {
            st.execute("PRAGMA query_only = ON");
        }
        return conn;
    }

    private record Table(String name, Map<String, String> mapping) {}

    private static Table pickTable(Connection conn) throws SQLException, Unavailable {
        List<String> tables = new ArrayList<>();
        try (Statement st = conn.createStatement(); ResultSet rs = st.executeQuery("SELECT name FROM sqlite_master WHERE type='table'")) {
            while (rs.next()) tables.add(rs.getString(1));
        }
        tables.sort((a, b) -> {
            int pa = a.equalsIgnoreCase("jobs") ? 0 : 1;
            int pb = b.equalsIgnoreCase("jobs") ? 0 : 1;
            return pa != pb ? Integer.compare(pa, pb) : a.compareTo(b);
        });
        for (String table : tables) {
            if (!SQL_IDENTIFIER.matcher(table).matches()) continue; // only plain identifiers reach SQL
            Map<String, String> lower = new LinkedHashMap<>();
            try (Statement st = conn.createStatement(); ResultSet rs = st.executeQuery("PRAGMA table_info(\"" + table + "\")")) {
                while (rs.next()) lower.put(rs.getString("name").toLowerCase(Locale.ROOT), rs.getString("name"));
            }
            Map<String, String> mapping = new LinkedHashMap<>();
            COLUMN_ALIASES.forEach((field, aliases) -> {
                for (String alias : aliases) {
                    if (lower.containsKey(alias)) {
                        mapping.put(field, lower.get(alias));
                        break;
                    }
                }
            });
            if (mapping.containsKey("job_id") && (mapping.containsKey("state") || mapping.containsKey("run_id"))) {
                return new Table(table, mapping);
            }
        }
        throw new Unavailable("jobs.db has no recognisable jobs table");
    }

    /** All job rows (newest first, bounded), keyed by canonical field names. */
    public List<Map<String, Object>> rows() throws Unavailable {
        long now = System.nanoTime();
        List<Map<String, Object>> c = cache;
        if (c != null && now - cachedAt < 1_000_000_000L) return c;
        List<Map<String, Object>> result = new ArrayList<>();
        try (Connection conn = connect()) {
            Table table = pickTable(conn);
            List<String> fields = new ArrayList<>(table.mapping().keySet());
            StringBuilder select = new StringBuilder();
            for (String f : fields) {
                if (!select.isEmpty()) select.append(", ");
                select.append('"').append(table.mapping().get(f)).append('"');
            }
            String orderCol = table.mapping().getOrDefault("submitted_at", table.mapping().get("job_id"));
            // Identifiers are validated plain names equal to our fixed aliases; no request data reaches this query.
            String query = "SELECT " + select + " FROM \"" + table.name() + "\" ORDER BY \"" + orderCol + "\" DESC LIMIT " + MAX_ROWS;
            try (Statement st = conn.createStatement(); ResultSet rs = st.executeQuery(query)) {
                while (rs.next()) {
                    Map<String, Object> row = new LinkedHashMap<>();
                    for (int i = 0; i < fields.size(); i++) row.put(fields.get(i), rs.getObject(i + 1));
                    row.put("job_id", String.valueOf(row.get("job_id")));
                    result.add(row);
                }
            }
        } catch (SQLException e) {
            throw new Unavailable("jobs.db is not readable: " + e.getClass().getSimpleName());
        }
        List<Map<String, Object>> frozen = List.copyOf(result);
        cache = frozen;
        cachedAt = now;
        return frozen;
    }
}
