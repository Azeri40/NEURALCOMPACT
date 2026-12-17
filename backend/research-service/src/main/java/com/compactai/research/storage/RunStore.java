package com.compactai.research.storage;

import java.io.IOException;
import java.io.InputStream;
import java.io.RandomAccessFile;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.constructor.SafeConstructor;
import org.yaml.snakeyaml.error.YAMLException;

import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.ArtifactInfo;
import com.compactai.research.model.Dto.ArtifactManifest;
import com.compactai.research.model.Dto.Provenance;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.RunStatus;
import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.json.JsonReadFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;

/**
 * Results Storage: read-only access to {@code runs/<run_id>/} experiment artifacts.
 *
 * <ul>
 *   <li><b>Read-only.</b> No method creates, modifies or deletes anything under {@code runs/}.</li>
 *   <li><b>Contained.</b> Every client path goes through {@link PathSecurity}: no {@code ..}, no
 *       absolute or Windows paths, no links, no hidden files.</li>
 *   <li><b>Allowlisted.</b> Only known artifact types are served; checkpoints and pickle-based files
 *       are listed but never served or deserialised.</li>
 *   <li><b>Bounded.</b> A file that is still being written (partial JSON, truncated last JSONL line)
 *       is reported as unreadable or skipped, never "repaired" into a fabricated result.</li>
 * </ul>
 */
public class RunStore {

    /** (kind, media type) for each servable extension. */
    public static final Map<String, String[]> ARTIFACT_TYPES = Map.ofEntries(
            Map.entry(".json", new String[] {"json", "application/json"}),
            Map.entry(".jsonl", new String[] {"jsonl", "application/x-ndjson"}),
            Map.entry(".csv", new String[] {"csv", "text/csv"}),
            Map.entry(".png", new String[] {"image", "image/png"}),
            Map.entry(".jpg", new String[] {"image", "image/jpeg"}),
            Map.entry(".jpeg", new String[] {"image", "image/jpeg"}),
            Map.entry(".va", new String[] {"verilog_a", "text/plain"}),
            Map.entry(".osdi", new String[] {"osdi_binary", "application/octet-stream"}),
            Map.entry(".yaml", new String[] {"config", "text/plain"}),
            Map.entry(".yml", new String[] {"config", "text/plain"}),
            Map.entry(".txt", new String[] {"text", "text/plain"}),
            Map.entry(".md", new String[] {"text", "text/plain"}),
            Map.entry(".log", new String[] {"log", "text/plain"}),
            Map.entry(".out", new String[] {"log", "text/plain"}),
            Map.entry(".sh", new String[] {"script", "text/plain"}),
            Map.entry(".cir", new String[] {"netlist", "text/plain"}),
            Map.entry(".sp", new String[] {"netlist", "text/plain"}));
    /** Listed (so the UI can show they exist) but never served: they are pickle-based. */
    public static final Set<String> NON_SERVABLE = Set.of(".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".joblib", ".npy", ".npz", ".safetensors");

    public static final List<String> EXPECTED_LAYOUT = List.of(
            "config.yaml", "meta.json", "metrics.jsonl", "checkpoints/best.pt", "checkpoints/last.pt",
            "physics_report.json", "benchmark.json", "export/model.va", "export/model.osdi",
            "export/export_report.json", "spice/dc.csv", "spice/inverter.csv", "spice/ro11.csv",
            "spice/spice_report.json", "figures/iv_transfer.png", "figures/iv_output.png", "figures/loss.png",
            "figures/gst.png", "reproduce.sh");
    public static final Map<String, String> AVAILABILITY_KEYS = linked(
            "config", "config.yaml", "meta", "meta.json", "training_metrics", "metrics.jsonl",
            "physics_report", "physics_report.json", "benchmark", "benchmark.json", "verilog_a", "export/model.va",
            "export_report", "export/export_report.json", "spice_report", "spice/spice_report.json",
            "reproduce_script", "reproduce.sh", "agent_trace", "agent_trace.jsonl");

    static final Pattern RUN_ID_FORMAT = Pattern.compile(
            "^(?<template>[a-z0-9_]+)-(?<model>[a-z0-9_]+)-(?<date>\\d{8})-(?<time>\\d{4,6})-(?<sha>[0-9a-f]{7,40})$");
    static final int MAX_LISTED_FILES = 5000;
    static final int MAX_WALK_DEPTH = 5;

    public record ArtifactBytes(byte[] data, Provenance provenance) {}

    public record ResolvedArtifact(Path path, String relative, String mediaType, long sizeBytes) {}

    public record Parsed<T>(T data, Provenance provenance) {}

    public record JsonLines(List<Map<String, Object>> records, Provenance provenance, boolean truncated, int skipped) {}

    public record CsvTable(List<String> columns, List<List<Object>> rows, Provenance provenance, boolean truncated) {}

    /** {@code (value, error)}: value is null when missing or unreadable; error explains the latter. */
    public record Loaded<T>(T value, String error) {}

    private final Path runsDir;
    private final int maxJsonBytes;
    private final int maxJsonlBytes;
    private final int maxCsvRows;
    private final long cacheTtlNanos;
    private final ObjectMapper json = JsonMapper.builder().enable(JsonReadFeature.ALLOW_NON_NUMERIC_NUMBERS).build();
    private volatile long listingAt;
    private volatile List<String> listing;
    private final Map<String, Object[]> summaries = new ConcurrentHashMap<>();

    public RunStore(Path runsDir, int maxJsonBytes, int maxJsonlBytes, int maxCsvRows, long cacheTtlMillis) {
        this.runsDir = runsDir;
        this.maxJsonBytes = maxJsonBytes;
        this.maxJsonlBytes = maxJsonlBytes;
        this.maxCsvRows = maxCsvRows;
        this.cacheTtlNanos = cacheTtlMillis * 1_000_000L;
    }

    public ObjectMapper jsonMapper() {
        return json;
    }

    // ------------------------------------------------------------------ directory level
    public boolean isAvailable() {
        return Files.isDirectory(runsDir) && Files.isReadable(runsDir);
    }

    /** Valid run directory names, newest first by name. Cached briefly. */
    public List<String> runIds() {
        long now = System.nanoTime();
        List<String> cached = listing;
        if (cached != null && now - listingAt < cacheTtlNanos) return cached;
        List<String> ids = new ArrayList<>();
        if (isAvailable()) {
            try (DirectoryStream<Path> entries = Files.newDirectoryStream(runsDir)) {
                for (Path entry : entries) {
                    String name = entry.getFileName().toString();
                    if (name.startsWith(".")) continue;
                    if (PathSecurity.isPlainDirectory(entry) && Dto.isValidRunId(name)) ids.add(name);
                }
            } catch (IOException e) {
                ids.clear();
            }
        }
        ids.sort(Comparator.reverseOrder());
        List<String> result = List.copyOf(ids);
        listing = result;
        listingAt = now;
        return result;
    }

    public Path runDir(String runId) {
        if (!Dto.isValidRunId(runId)) throw ApiProblem.invalidInput("Invalid run_id format.");
        try {
            Path path = PathSecurity.resolveWithin(runsDir, List.of(runId));
            if (!Files.isDirectory(path)) throw ApiProblem.runNotFound(runId);
            return path;
        } catch (IOException | ApiProblem e) {
            if (e instanceof ApiProblem p && "run_not_found".equals(p.code())) throw p;
            throw ApiProblem.runNotFound(runId);
        }
    }

    public boolean exists(String runId) {
        try {
            runDir(runId);
            return true;
        } catch (ApiProblem e) {
            return false;
        }
    }

    // ------------------------------------------------------------------ run metadata
    public List<RunSummary> listRuns() {
        List<RunSummary> out = new ArrayList<>();
        for (String id : runIds()) {
            try {
                out.add(getRun(id));
            } catch (ApiProblem e) {
                // deleted between listing and reading
            }
        }
        return out;
    }

    public RunSummary getRun(String runId) {
        Path runPath = runDir(runId);
        List<Object> signature = signature(runPath);
        Object[] cached = summaries.get(runId);
        if (cached != null && cached[0].equals(signature)) return (RunSummary) cached[1];
        RunSummary summary = buildSummary(runId, runPath);
        summaries.put(runId, new Object[] {signature, summary});
        return summary;
    }

    private static List<Object> signature(Path runPath) {
        List<Object> parts = new ArrayList<>();
        List<String> names = new ArrayList<>();
        names.add("");
        names.addAll(AVAILABILITY_KEYS.values());
        for (String name : names) {
            try {
                BasicFileAttributes a = Files.readAttributes(name.isEmpty() ? runPath : runPath.resolve(name),
                        BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
                parts.add(name + ":" + a.lastModifiedTime().toMillis() + ":" + a.size());
            } catch (IOException e) {
                parts.add(name + ":-");
            }
        }
        return parts;
    }

    private RunSummary buildSummary(String runId, Path runPath) {
        Map<String, Object> meta = Objects.requireNonNullElse(readMeta(runId).value(), Map.of());
        Map<String, Object> config = Objects.requireNonNullElse(readConfig(runId).value(), Map.of());
        Matcher idParts = RUN_ID_FORMAT.matcher(runId);
        boolean idMatches = idParts.matches();

        Map<String, Boolean> availability = new LinkedHashMap<>();
        AVAILABILITY_KEYS.forEach((key, rel) -> availability.put(key, PathSecurity.isRegularFile(runPath.resolve(rel))));
        availability.put("figures", PathSecurity.isPlainDirectory(runPath.resolve("figures")));
        availability.put("spice_curves", Arrays.stream(new String[] {"dc.csv", "inverter.csv", "ro11.csv"})
                .anyMatch(n -> PathSecurity.isRegularFile(runPath.resolve("spice").resolve(n))));
        availability.put("checkpoint", PathSecurity.isRegularFile(runPath.resolve("checkpoints").resolve("best.pt")));

        RunStatus status = RunStatus.normalize(meta.get("status"));
        String statusSource = status != null ? "meta.json" : "inferred";
        if (status == null) status = availability.get("benchmark") ? RunStatus.COMPLETED : RunStatus.UNKNOWN;

        OffsetDateTime started = Values.dateTime(Values.first(meta, "start", "started_at", "start_time"));
        OffsetDateTime ended = Values.dateTime(Values.first(meta, "end", "ended_at", "end_time", "finished_at"));
        OffsetDateTime created = Values.dateTime(Values.first(meta, "created_at"));
        if (created == null) created = started;
        if (created == null && idMatches) created = fromRunId(idParts.group("date"), idParts.group("time"));
        Double duration = Values.finiteOrNull(Values.first(meta, "duration_s", "elapsed_s"));
        if (duration == null && started != null && ended != null) {
            duration = Math.max((ended.toInstant().toEpochMilli() - started.toInstant().toEpochMilli()) / 1000.0, 0.0);
        }
        Object seedRaw = Values.first(meta, "seed");
        if (seedRaw == null) seedRaw = config.get("seed");

        String template = firstNonNull(Values.str(Values.first(meta, "template")), Values.str(config.get("template")),
                idMatches ? idParts.group("template") : null);
        String model = firstNonNull(Values.str(Values.first(meta, "model")), Values.str(config.get("model")),
                idMatches ? idParts.group("model") : null);
        return new RunSummary(runId, template, model, status, statusSource, created, started, ended, duration,
                Values.integral(seedRaw), Values.str(Values.first(meta, "slurm_job_id", "job_id")),
                Values.str(Values.first(meta, "owner")), Values.str(Values.first(meta, "data_hash", "dataset_hash")),
                Values.str(Values.first(meta, "git_sha", "git_commit")), availability,
                runId.startsWith("_") || Boolean.TRUE.equals(meta.get("fixture")));
    }

    @SafeVarargs
    private static <T> T firstNonNull(T... values) {
        for (T v : values) if (v != null) return v;
        return null;
    }

    private static OffsetDateTime fromRunId(String date, String clock) {
        try {
            DateTimeFormatter fmt = DateTimeFormatter.ofPattern(clock.length() == 6 ? "yyyyMMddHHmmss" : "yyyyMMddHHmm");
            return LocalDateTime.parse(date + clock, fmt).atOffset(ZoneOffset.UTC);
        } catch (RuntimeException e) {
            return null;
        }
    }

    public Loaded<Map<String, Object>> readMeta(String runId) {
        return optionalJsonObject(runId, "meta.json");
    }

    @SuppressWarnings("unchecked")
    public Loaded<Map<String, Object>> readConfig(String runId) {
        try {
            Object data = readYaml(runId, "config.yaml").data();
            if (!(data instanceof Map)) return new Loaded<>(null, "config.yaml is not a mapping.");
            return new Loaded<>((Map<String, Object>) data, null);
        } catch (ApiProblem e) {
            if (e.isNotFound()) return new Loaded<>(null, null);
            if (e.isCorruptOrTooLarge()) return new Loaded<>(null, e.getMessage());
            throw e;
        }
    }

    @SuppressWarnings("unchecked")
    private Loaded<Map<String, Object>> optionalJsonObject(String runId, String rel) {
        try {
            Object data = readJson(runId, rel).data();
            if (!(data instanceof Map)) return new Loaded<>(null, rel + " is not a JSON object.");
            return new Loaded<>((Map<String, Object>) data, null);
        } catch (ApiProblem e) {
            if (e.isNotFound()) return new Loaded<>(null, null);
            if (e.isCorruptOrTooLarge()) return new Loaded<>(null, e.getMessage());
            throw e;
        }
    }

    // ------------------------------------------------------------------ artifact access
    public ResolvedArtifact resolveArtifact(String runId, String path) {
        Path runPath = runDir(runId);
        List<String> parts = PathSecurity.validateRelativePath(path);
        String relative = String.join("/", parts);
        String suffix = suffix(parts.getLast());
        if (NON_SERVABLE.contains(suffix)) throw ApiProblem.artifactForbidden("Checkpoint and pickle-based files are not served by the API.");
        if (!ARTIFACT_TYPES.containsKey(suffix)) throw ApiProblem.artifactForbidden("This artifact type is not served by the API.");
        Path resolved;
        try {
            resolved = PathSecurity.resolveWithin(runPath, parts);
        } catch (NoSuchFileException e) {
            throw ApiProblem.artifactNotFound("Artifact '" + relative + "' was not found in run '" + runId + "'.");
        } catch (IOException e) {
            throw ApiProblem.artifactNotFound("Artifact '" + relative + "' was not found in run '" + runId + "'.");
        }
        if (!Files.isRegularFile(resolved)) throw ApiProblem.artifactNotFound("Artifact '" + relative + "' was not found in run '" + runId + "'.");
        try {
            return new ResolvedArtifact(resolved, relative, ARTIFACT_TYPES.get(suffix)[1], Files.size(resolved));
        } catch (IOException e) {
            throw ApiProblem.artifactNotFound("Artifact '" + relative + "' was not found in run '" + runId + "'.");
        }
    }

    static String suffix(String name) {
        int dot = name.lastIndexOf('.');
        return dot <= 0 ? "" : name.substring(dot).toLowerCase(Locale.ROOT);
    }

    public ArtifactBytes readArtifact(String runId, String path, Integer maxBytes) {
        ResolvedArtifact artifact = resolveArtifact(runId, path);
        int limit = maxBytes != null ? maxBytes : maxJsonBytes;
        if (artifact.sizeBytes() > limit) {
            throw ApiProblem.artifactTooLarge("Artifact '" + artifact.relative() + "' is larger than the " + (limit / 1024) + " KiB in-memory limit.");
        }
        byte[] data;
        try (InputStream in = Files.newInputStream(artifact.path())) {
            data = in.readNBytes(limit + 1);
        } catch (IOException e) {
            throw ApiProblem.corrupt("Artifact '" + artifact.relative() + "' could not be read.");
        }
        if (data.length > limit) throw ApiProblem.artifactTooLarge("Artifact '" + artifact.relative() + "' grew beyond the read limit.");
        return new ArtifactBytes(data, provenance(runId, artifact.relative(), data));
    }

    public InputStream openArtifact(ResolvedArtifact artifact) throws IOException {
        return Files.newInputStream(artifact.path());
    }

    private static Provenance provenance(String runId, String relative, byte[] data) {
        return new Provenance(runId, relative, sha256(data), null, null, runId.startsWith("_"));
    }

    static String sha256(byte[] data) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static String utf8(byte[] data, String path, boolean stripBom) {
        try {
            String text = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT).decode(java.nio.ByteBuffer.wrap(data)).toString();
            return stripBom && text.startsWith("﻿") ? text.substring(1) : text;
        } catch (CharacterCodingException e) {
            throw ApiProblem.corrupt("Artifact '" + path + "' is not UTF-8 text.");
        }
    }

    public Parsed<Object> readJson(String runId, String path) {
        if (!path.toLowerCase(Locale.ROOT).endsWith(".json")) throw ApiProblem.invalidInput("Not a JSON artifact.");
        ArtifactBytes content = readArtifact(runId, path, null);
        try {
            return new Parsed<>(json.readValue(utf8(content.data(), path, false), Object.class), content.provenance());
        } catch (JsonProcessingException | ApiProblem e) {
            throw ApiProblem.corrupt("Artifact '" + path + "' is unreadable (corrupt, or still being written).");
        }
    }

    /** YAML with a safe constructor only: no arbitrary object construction. */
    public Parsed<Object> readYaml(String runId, String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        if (!lower.endsWith(".yaml") && !lower.endsWith(".yml")) throw ApiProblem.invalidInput("Not a YAML artifact.");
        ArtifactBytes content = readArtifact(runId, path, Math.min(maxJsonBytes, 2 * 1024 * 1024));
        try {
            return new Parsed<>(safeYaml(utf8(content.data(), path, false)), content.provenance());
        } catch (YAMLException | ApiProblem e) {
            throw ApiProblem.corrupt("Artifact '" + path + "' is not valid YAML.");
        }
    }

    public static Object safeYaml(String text) {
        LoaderOptions options = new LoaderOptions();
        options.setAllowDuplicateKeys(true);
        options.setMaxAliasesForCollections(50);
        options.setCodePointLimit(4 * 1024 * 1024);
        return new Yaml(new SafeConstructor(options)).load(text);
    }

    /**
     * JSON-lines records. Files larger than the limit are read from the tail (most recent records).
     * A partially written last line, or any corrupt line, is skipped and counted.
     */
    @SuppressWarnings("unchecked")
    public JsonLines readJsonl(String runId, String path) {
        if (!path.toLowerCase(Locale.ROOT).endsWith(".jsonl")) throw ApiProblem.invalidInput("Not a JSONL artifact.");
        ResolvedArtifact artifact = resolveArtifact(runId, path);
        boolean truncated = artifact.sizeBytes() > maxJsonlBytes;
        byte[] data;
        try (RandomAccessFile file = new RandomAccessFile(artifact.path().toFile(), "r")) {
            long start = truncated ? artifact.sizeBytes() - maxJsonlBytes : 0;
            file.seek(start);
            data = new byte[(int) Math.min(maxJsonlBytes, artifact.sizeBytes() - start)];
            file.readFully(data);
        } catch (IOException e) {
            throw ApiProblem.corrupt("Artifact '" + path + "' could not be read.");
        }
        List<Map<String, Object>> records = new ArrayList<>();
        int skipped = 0;
        int lineStart = 0;
        boolean first = true;
        for (int i = 0; i <= data.length; i++) {
            if (i < data.length && data[i] != '\n') continue;
            byte[] line = Arrays.copyOfRange(data, lineStart, i);
            lineStart = i + 1;
            if (first && truncated) { // first line is very likely cut in the middle
                first = false;
                continue;
            }
            first = false;
            String text = new String(line, StandardCharsets.UTF_8).strip();
            if (text.isEmpty()) continue;
            try {
                Object record = json.readValue(text, Object.class);
                if (record instanceof Map) records.add((Map<String, Object>) record);
                else skipped++;
            } catch (JsonProcessingException e) {
                skipped++;
            }
        }
        return new JsonLines(records, provenance(runId, artifact.relative(), data), truncated, skipped);
    }

    /** CSV as {@code (columns, rows)}: numeric cells become numbers, empty cells null, other text kept. */
    public CsvTable readCsv(String runId, String path, Integer maxRows) {
        if (!path.toLowerCase(Locale.ROOT).endsWith(".csv")) throw ApiProblem.invalidInput("Not a CSV artifact.");
        int limit = maxRows != null ? maxRows : maxCsvRows;
        ArtifactBytes content = readArtifact(runId, path, Math.max(maxJsonBytes, 32 * 1024 * 1024));
        String text = utf8(content.data(), path, true);
        List<List<String>> parsed = Csv.parse(text, limit + 2);
        if (parsed.isEmpty()) throw ApiProblem.corrupt("Artifact '" + path + "' is empty.");
        List<String> columns = parsed.getFirst().stream().map(String::strip).toList();
        List<List<Object>> rows = new ArrayList<>();
        boolean truncated = false;
        for (int i = 1; i < parsed.size(); i++) {
            List<String> raw = parsed.get(i);
            if (rows.size() >= limit) {
                truncated = true;
                break;
            }
            if (raw.isEmpty() || raw.size() == 1 && raw.getFirst().isEmpty()) continue;
            List<Object> row = new ArrayList<>();
            for (int c = 0; c < Math.min(raw.size(), columns.size()); c++) row.add(cell(raw.get(c)));
            rows.add(row);
        }
        return new CsvTable(columns, rows, content.provenance(), truncated);
    }

    private static Object cell(String value) {
        String text = value.strip();
        if (text.isEmpty()) return null;
        Double number = Values.finiteOrNull(text);
        return number != null ? number : text;
    }

    // ------------------------------------------------------------------ manifests and hashes
    public List<ArtifactInfo> listArtifacts(String runId) {
        Path runPath = runDir(runId);
        List<ArtifactInfo> items = new ArrayList<>();
        walk(runPath, runPath, 0, items);
        return items;
    }

    private void walk(Path runPath, Path dir, int depth, List<ArtifactInfo> items) {
        List<Path> files = new ArrayList<>();
        List<Path> dirs = new ArrayList<>();
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(dir)) {
            for (Path entry : entries) {
                if (entry.getFileName().toString().startsWith(".")) continue;
                if (PathSecurity.isPlainDirectory(entry)) dirs.add(entry);
                else if (PathSecurity.isRegularFile(entry)) files.add(entry);
            }
        } catch (IOException e) {
            return;
        }
        files.sort(Comparator.comparing(p -> p.getFileName().toString()));
        dirs.sort(Comparator.comparing(p -> p.getFileName().toString()));
        for (Path file : files) {
            if (items.size() >= MAX_LISTED_FILES) return;
            String suffix = suffix(file.getFileName().toString());
            if (!ARTIFACT_TYPES.containsKey(suffix) && !NON_SERVABLE.contains(suffix)) continue;
            try {
                BasicFileAttributes a = Files.readAttributes(file, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
                String[] type = ARTIFACT_TYPES.getOrDefault(suffix, new String[] {"checkpoint", "application/octet-stream"});
                String rel = runPath.relativize(file).toString().replace('\\', '/');
                items.add(new ArtifactInfo(rel, type[0], type[1], a.size(),
                        a.lastModifiedTime().toInstant().atOffset(ZoneOffset.UTC), null, ARTIFACT_TYPES.containsKey(suffix)));
            } catch (IOException e) {
                // vanished while listing
            }
        }
        if (depth + 1 >= MAX_WALK_DEPTH) return;
        for (Path sub : dirs) {
            if (items.size() >= MAX_LISTED_FILES) return;
            walk(runPath, sub, depth + 1, items);
        }
    }

    public String artifactSha256(String runId, String path) {
        ResolvedArtifact artifact = resolveArtifact(runId, path);
        try (InputStream in = Files.newInputStream(artifact.path())) {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[1 << 20];
            int n;
            while ((n = in.read(buf)) > 0) digest.update(buf, 0, n);
            return HexFormat.of().formatHex(digest.digest());
        } catch (IOException | NoSuchAlgorithmException e) {
            throw ApiProblem.corrupt("Artifact '" + path + "' could not be hashed.");
        }
    }

    public ArtifactManifest manifest(String runId, boolean withHashes) {
        List<ArtifactInfo> artifacts = listArtifacts(runId);
        if (withHashes) {
            artifacts = artifacts.stream().map(a -> a.downloadable() ? a.withSha256(artifactSha256(runId, a.path())) : a).toList();
        }
        Set<String> present = new java.util.HashSet<>();
        artifacts.forEach(a -> present.add(a.path()));
        Map<String, Boolean> expected = new LinkedHashMap<>();
        EXPECTED_LAYOUT.forEach(rel -> expected.put(rel, present.contains(rel)));
        List<String> missing = expected.entrySet().stream()
                .filter(e -> !e.getValue() && !e.getKey().startsWith("checkpoints/last")).map(Map.Entry::getKey).toList();
        return new ArtifactManifest(runId, artifacts, expected, missing, missing.isEmpty(), OffsetDateTime.now(ZoneOffset.UTC));
    }

    private static Map<String, String> linked(String... kv) {
        Map<String, String> map = new LinkedHashMap<>();
        for (int i = 0; i < kv.length; i += 2) map.put(kv[i], kv[i + 1]);
        return java.util.Collections.unmodifiableMap(map);
    }
}
