package com.compactai.research.knowledge;

import java.util.List;
import java.util.Map;

import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.compactai.research.config.SecurityConfig;
import com.compactai.research.integration.PythonBridge;
import com.compactai.research.web.ApiProblem;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Device materials (datasets, notebooks, figures) and the knowledge index Fizi retrieves from. */
@RestController
@Validated
@Tag(name = "materials")
public class KnowledgeController {

    private final KnowledgeStore store;
    private final PythonBridge bridge;

    public KnowledgeController(KnowledgeStore store, PythonBridge bridge) {
        this.store = store;
        this.bridge = bridge;
    }

    @Operation(summary = "Devices with their material files and datasets")
    @GetMapping("/materials/devices")
    public Map<String, Object> devices() {
        return Map.of("available", store.available(), "devices", store.library());
    }

    @Operation(summary = "Profile of one dataset: columns, units, groups and ranges as read from the file")
    @GetMapping("/materials/datasets/{id}")
    public Map<String, Object> dataset(@PathVariable @Pattern(regexp = "^[a-z0-9_]{1,80}$") String id) {
        return store.dataset(id);
    }

    @Operation(summary = "Chart series of one dataset plot and group (downsampled, values from the file)")
    @GetMapping("/materials/datasets/{id}/series")
    public Map<String, Object> series(@PathVariable @Pattern(regexp = "^[a-z0-9_]{1,80}$") String id,
                                      @RequestParam @Pattern(regexp = "^[a-z0-9_]{1,40}$") String plot,
                                      @RequestParam(defaultValue = "all") @Size(max = 120) String group) {
        return store.series(id, plot, group);
    }

    @Operation(summary = "Device workspace: files, datasets, notebook sections, recorded results, training logs and figures")
    @GetMapping("/materials/devices/{id}")
    public Map<String, Object> device(@PathVariable @Pattern(regexp = "^[a-z0-9_]{1,80}$") String id) {
        return store.workspace(id);
    }

    @Operation(summary = "A figure from a notebook output or an image in the materials folder")
    @GetMapping("/materials/figures/{id}")
    public ResponseEntity<Resource> figure(@PathVariable @Pattern(regexp = "^[0-9a-f]{20}$") String id) {
        java.nio.file.Path file = store.figureFile(id);
        String name = file.getFileName().toString().toLowerCase(java.util.Locale.ROOT);
        MediaType type = name.endsWith(".png") ? MediaType.IMAGE_PNG : MediaType.IMAGE_JPEG;
        return ResponseEntity.ok().contentType(type)
                .cacheControl(CacheControl.maxAge(java.time.Duration.ofHours(1)).cachePrivate())
                .header("X-Content-Type-Options", "nosniff")
                .body(new FileSystemResource(file));
    }

    private static final java.util.regex.Pattern PARAM_KEY = java.util.regex.Pattern.compile("^[a-z_]{1,24}$");
    private static final java.util.regex.Pattern PARAM_VALUE = java.util.regex.Pattern.compile("^[A-Za-z0-9_.+\\-]{1,40}$");

    @Operation(summary = "Deterministic analysis of one dataset group (figures of merit, hysteresis, switching, AM/AM); extra query parameters are passed as analysis inputs")
    @GetMapping("/materials/datasets/{id}/analysis")
    public Map<String, Object> analysis(@PathVariable @Pattern(regexp = "^[a-z0-9_]{1,80}$") String id,
                                        @RequestParam(defaultValue = "all") @Size(max = 120) String group,
                                        @RequestParam Map<String, String> query) {
        Map<String, String> params = new java.util.LinkedHashMap<>();
        for (var e : query.entrySet()) {
            if (e.getKey().equals("group")) continue;
            if (params.size() >= 8 || !PARAM_KEY.matcher(e.getKey()).matches() || !PARAM_VALUE.matcher(e.getValue()).matches())
                throw ApiProblem.invalidInput("Invalid analysis parameter '" + e.getKey() + "'.");
            params.put(e.getKey(), e.getValue());
        }
        store.dataset(id); // 404 for unknown datasets before calling the bridge
        return bridgeCall("/internal/materials/analysis", Map.of("dataset", id, "group", group, "params", params));
    }

    @Operation(summary = "Original rows of one dataset group as CSV (from the materials file)")
    @GetMapping("/materials/datasets/{id}/export")
    public ResponseEntity<String> export(@PathVariable @Pattern(regexp = "^[a-z0-9_]{1,80}$") String id,
                                         @RequestParam(defaultValue = "all") @Size(max = 120) String group) {
        store.dataset(id);
        Map<String, Object> body = bridgeCall("/internal/materials/export", Map.of("dataset", id, "group", group));
        String filename = String.valueOf(body.get("filename")).replaceAll("[^A-Za-z0-9_.-]", "_");
        return ResponseEntity.ok()
                .contentType(new MediaType("text", "csv", java.nio.charset.StandardCharsets.UTF_8))
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"" + filename + "\"")
                .body(String.valueOf(body.get("csv")));
    }

    private Map<String, Object> bridgeCall(String path, Object body) {
        try {
            PythonBridge.Reply reply = bridge.post(path, body);
            if (reply.status() == 400 && reply.body() != null)
                throw ApiProblem.invalidInput(String.valueOf(reply.body().getOrDefault("detail", "Invalid request.")));
            if (!reply.ok()) throw ApiProblem.dependencyUnavailable("The analysis service failed (HTTP " + reply.status() + ").");
            return reply.body();
        } catch (PythonBridge.Unreachable e) {
            throw ApiProblem.dependencyUnavailable("The Python bridge is not running.");
        }
    }

    @Operation(summary = "Knowledge index status")
    @GetMapping("/knowledge/status")
    public Map<String, Object> status() {
        return store.status();
    }

    @Operation(summary = "Search the materials (BM25), as Fizi does")
    @GetMapping("/knowledge/search")
    public List<KnowledgeStore.Hit> search(@RequestParam @Size(min = 2, max = 300) String q,
                                           @RequestParam(defaultValue = "5") int k) {
        return store.search(q, null, Math.max(1, Math.min(10, k)), 6000);
    }

    @Operation(summary = "Re-index changed materials (lab computer only)")
    @PostMapping("/knowledge/reindex")
    public Map<String, Object> reindex(HttpServletRequest request) {
        if (SecurityConfig.caller(request).remote()) throw ApiProblem.forbidden("Re-indexing is only available on the lab computer.");
        try {
            PythonBridge.Reply reply = bridge.post("/internal/knowledge/reindex", Map.of());
            if (reply.status() == 409) throw ApiProblem.conflict("Indexing is already running.");
            if (!reply.ok()) throw ApiProblem.dependencyUnavailable("The indexer failed (HTTP " + reply.status() + ").");
            return reply.body();
        } catch (PythonBridge.Unreachable e) {
            throw ApiProblem.dependencyUnavailable("The Python bridge is not running.");
        }
    }
}
