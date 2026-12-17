package com.compactai.research.service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import org.yaml.snakeyaml.error.YAMLException;

import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.TemplateDetail;
import com.compactai.research.model.Dto.TemplateSummary;
import com.compactai.research.storage.PathSecurity;
import com.compactai.research.storage.RunStore;
import com.compactai.research.web.ApiProblem;

/**
 * Device template library: reads Tural's {@code device_templates/<id>/template.yaml} (safe YAML).
 * A template is {@code available} only when its YAML parses and declares a ready status (or has a
 * card and no status), so the UI never claims e.g. RRAM support merely because a folder exists.
 */
public class TemplateService {

    static final int MAX_TEMPLATE_BYTES = 512 * 1024;
    private static final Set<String> READY = Set.of("available", "ready", "implemented", "stable", "p0");

    private final Path templatesDir;
    private final long ttlNanos;
    private volatile long cachedAt;
    private volatile List<TemplateDetail> cache;

    public TemplateService(Path templatesDir) {
        this.templatesDir = templatesDir;
        this.ttlNanos = 5_000_000_000L;
    }

    public boolean isAvailable() {
        return Files.isDirectory(templatesDir);
    }

    private List<TemplateDetail> loadAll() {
        long now = System.nanoTime();
        List<TemplateDetail> c = cache;
        if (c != null && now - cachedAt < ttlNanos) return c;
        List<Path> entries = new ArrayList<>();
        if (isAvailable()) {
            try (DirectoryStream<Path> stream = Files.newDirectoryStream(templatesDir)) {
                stream.forEach(entries::add);
            } catch (IOException e) {
                entries.clear();
            }
        }
        entries.sort(Comparator.comparing(p -> p.getFileName().toString()));
        List<TemplateDetail> details = new ArrayList<>();
        for (Path entry : entries) {
            String id = entry.getFileName().toString();
            if (!PathSecurity.isPlainDirectory(entry) || !id.matches(Dto.TEMPLATE_ID_PATTERN)) continue;
            if (!PathSecurity.isRegularFile(entry.resolve("template.yaml"))) continue;
            details.add(load(id));
        }
        List<TemplateDetail> result = List.copyOf(details);
        cache = result;
        cachedAt = now;
        return result;
    }

    private String readText(String id, String name) {
        try {
            Path path = PathSecurity.resolveWithin(templatesDir, List.of(id, name));
            if (Files.size(path) > MAX_TEMPLATE_BYTES) return null;
            return new String(Files.readAllBytes(path), StandardCharsets.UTF_8).replace("\r\n", "\n").replace('\r', '\n'); // universal newlines
        } catch (IOException | ApiProblem e) {
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    TemplateDetail load(String id) {
        String card = readText(id, "TEMPLATE_CARD.md");
        String text = readText(id, "template.yaml");
        if (text == null) return TemplateDetail.invalid(id, "template.yaml is unreadable or too large.", false);
        Object parsed;
        try {
            parsed = RunStore.safeYaml(text);
        } catch (YAMLException e) {
            return TemplateDetail.invalid(id, "template.yaml is not valid YAML.", card != null);
        }
        if (!(parsed instanceof Map)) return TemplateDetail.invalid(id, "template.yaml is not a mapping.", card != null);
        Map<String, Object> data = (Map<String, Object>) parsed;

        String declared = data.get("status") == null ? "" : String.valueOf(data.get("status")).strip().toLowerCase(Locale.ROOT);
        String status = !declared.isEmpty() ? (READY.contains(declared) ? "available" : "incomplete") : (card != null ? "available" : "incomplete");
        Object inputs = or(data, "inputs", "input_features", "features");
        Object outputs = or(data, "outputs", "targets", "output_targets");
        TemplateSummary summary = new TemplateSummary(id, firstStr(data, "device", "device_type", "family"),
                firstStr(data, "name", "title"), status, firstStr(data, "description", "summary"), names(inputs), names(outputs),
                names(or(data, "constraints", "physics_constraints")), names(or(data, "models", "supported_models")),
                card != null, null);
        return new TemplateDetail(summary, or(data, "data_source", "data"), or(data, "sweep", "sweeps"),
                names(or(data, "fom", "figures_of_merit")), names(data.get("capabilities")), data, card);
    }

    /** Python {@code a or b or c}: first truthy value. */
    private static Object or(Map<String, Object> data, String... keys) {
        for (String k : keys) {
            Object v = data.get(k);
            if (v != null && !"".equals(v) && !Boolean.FALSE.equals(v)
                    && !(v instanceof Map<?, ?> m && m.isEmpty()) && !(v instanceof List<?> l && l.isEmpty())) {
                return v;
            }
        }
        return null;
    }

    static List<String> names(Object value) {
        List<String> out = new ArrayList<>();
        if (value instanceof Map<?, ?> m) {
            m.keySet().stream().limit(50).forEach(k -> out.add(String.valueOf(k)));
        } else if (value instanceof List<?> list) {
            for (Object item : list.subList(0, Math.min(50, list.size()))) {
                if (item instanceof Map<?, ?> m) {
                    Object name = m.get("name") != null ? m.get("name") : m.get("id");
                    if (name != null && !"".equals(name)) out.add(String.valueOf(name));
                } else if (item != null) {
                    out.add(String.valueOf(item));
                }
            }
        } else if (value instanceof String s) {
            out.add(s);
        }
        return out;
    }

    private static String firstStr(Map<String, Object> data, String... keys) {
        for (String k : keys) {
            if (data.get(k) instanceof String s && !s.isBlank()) {
                String t = s.strip();
                return t.length() > 2000 ? t.substring(0, 2000) : t;
            }
        }
        return null;
    }

    public List<TemplateSummary> list() {
        return loadAll().stream().map(TemplateDetail::summary).toList();
    }

    public TemplateDetail get(String id) {
        if (id == null || !id.matches(Dto.TEMPLATE_ID_PATTERN)) throw ApiProblem.invalidInput("Invalid template_id format.");
        return loadAll().stream().filter(d -> d.summary().templateId().equals(id)).findFirst()
                .orElseThrow(() -> ApiProblem.notFound("Template '" + id + "' was not found."));
    }
}
