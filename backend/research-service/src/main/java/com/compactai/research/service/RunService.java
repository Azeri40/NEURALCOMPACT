package com.compactai.research.service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;

import com.compactai.research.model.Dto.ConfigResponse;
import com.compactai.research.model.Dto.JobSummary;
import com.compactai.research.model.Dto.LossPoint;
import com.compactai.research.model.Dto.LossResponse;
import com.compactai.research.model.Dto.Page;
import com.compactai.research.model.Dto.RunDetail;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.RunStatus;
import com.compactai.research.storage.Redactor;
import com.compactai.research.storage.RunStore;
import com.compactai.research.storage.RunStore.JsonLines;
import com.compactai.research.storage.RunStore.Loaded;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;

/** Experiment listing, run detail, configuration and training-loss views. */
public class RunService {

    public static final Set<String> SORT_KEYS = Set.of("created_at", "run_id", "template", "model", "status", "duration_s");
    private static final OffsetDateTime EPOCH = OffsetDateTime.of(1, 1, 1, 0, 0, 0, 0, ZoneOffset.UTC);

    /** Filters for {@link #listRuns}; null fields are ignored. */
    public record RunFilter(String template, String model, RunStatus status, String q, OffsetDateTime since, OffsetDateTime until) {
        boolean matches(RunSummary s) {
            if (template != null && !template.equals(s.template())) return false;
            if (model != null && !model.equals(s.model())) return false;
            if (status != null && s.status() != status) return false;
            String query = q == null ? "" : q.strip().toLowerCase();
            if (!query.isEmpty() && !s.runId().toLowerCase().contains(query)) return false;
            OffsetDateTime stamp = s.startedAt() != null ? s.startedAt() : s.createdAt();
            if (since != null && (stamp == null || stamp.isBefore(since))) return false;
            return until == null || stamp != null && !stamp.isAfter(until);
        }
    }

    private final RunStore store;
    private Function<String, JobSummary> jobStatusLookup;

    public RunService(RunStore store) {
        this.store = store;
    }

    public RunStore store() {
        return store;
    }

    /** {@code lookup(runId) -> JobSummary | null} overlays live gateway state on unfinished runs. */
    public void setJobStatusLookup(Function<String, JobSummary> lookup) {
        this.jobStatusLookup = lookup;
    }

    RunSummary overlay(RunSummary summary) {
        if (jobStatusLookup == null || "meta.json".equals(summary.statusSource()) && RunStatus.TERMINAL.contains(summary.status())) {
            return summary;
        }
        JobSummary job = jobStatusLookup.apply(summary.runId());
        return job == null ? summary : summary.withJobState(job.state(), job.jobId());
    }

    public Page<RunSummary> listRuns(RunFilter filter, String sort, boolean descending, int limit, int offset) {
        List<RunSummary> runs = new ArrayList<>();
        for (RunSummary r : store.listRuns()) {
            RunSummary s = overlay(r);
            if (filter == null || filter.matches(s)) runs.add(s);
        }
        Comparator<RunSummary> cmp = switch (sort) {
            case "run_id" -> Comparator.comparing(RunSummary::runId);
            case "template" -> Comparator.comparing(s -> Objects.requireNonNullElse(s.template(), ""));
            case "model" -> Comparator.comparing(s -> Objects.requireNonNullElse(s.model(), ""));
            case "status" -> Comparator.comparing(s -> s.status().value());
            case "duration_s" -> Comparator.comparing(s -> Objects.requireNonNullElse(s.durationS(), -1.0));
            default -> Comparator.comparing(s -> s.startedAt() != null ? s.startedAt() : s.createdAt() != null ? s.createdAt() : EPOCH);
        };
        runs.sort(descending ? cmp.reversed() : cmp);
        int from = Math.min(offset, runs.size());
        int to = Math.min(from + limit, runs.size());
        return new Page<>(List.copyOf(runs.subList(from, to)), runs.size(), limit, offset);
    }

    public RunSummary summary(String runId) {
        return overlay(store.getRun(runId));
    }

    public RunDetail detail(String runId) {
        RunSummary summary = summary(runId);
        Loaded<Map<String, Object>> meta = store.readMeta(runId);
        Loaded<Map<String, Object>> config = store.readConfig(runId);
        var artifacts = store.listArtifacts(runId);
        return new RunDetail(summary,
                meta.value() != null ? Redactor.map(meta.value()) : Map.of(), meta.error(),
                config.value() != null ? Redactor.map(config.value()) : null, config.error(),
                artifacts.size(), artifacts.stream().anyMatch(a -> a.path().equals("notes.md")));
    }

    @SuppressWarnings("unchecked")
    public ConfigResponse config(String runId) {
        store.runDir(runId);
        try {
            var parsed = store.readYaml(runId, "config.yaml");
            if (!(parsed.data() instanceof Map)) {
                return new ConfigResponse(runId, false, null, "config.yaml is not a mapping.", null);
            }
            return new ConfigResponse(runId, true, Redactor.map((Map<String, Object>) parsed.data()), null, parsed.provenance());
        } catch (ApiProblem e) {
            if (e.isNotFound()) return new ConfigResponse(runId, false, null, null, null);
            if (e.isCorruptOrTooLarge()) return new ConfigResponse(runId, false, null, e.getMessage(), null);
            throw e;
        }
    }

    public LossResponse loss(String runId) {
        return loss(runId, 5000);
    }

    /**
     * Training/validation loss from metrics.jsonl. Progress is reported only when both the current
     * epoch (last record) and the configured total (config.yaml {@code epochs}) are known.
     */
    public LossResponse loss(String runId, int maxPoints) {
        store.runDir(runId);
        Map<String, Object> config = Objects.requireNonNullElse(store.readConfig(runId).value(), Map.of());
        Long total = Values.integral(config.get("epochs"));
        Integer totalEpochs = total != null && total > 0 && total <= Integer.MAX_VALUE ? total.intValue() : null;
        JsonLines lines;
        try {
            lines = store.readJsonl(runId, "metrics.jsonl");
        } catch (ApiProblem e) {
            if (e.isNotFound()) return new LossResponse(runId, false, List.of(), null, totalEpochs, null, false, 0, null);
            throw e;
        }
        int skipped = lines.skipped();
        boolean truncated = lines.truncated();
        List<LossPoint> points = new ArrayList<>();
        for (Map<String, Object> record : lines.records()) {
            Object epochRaw = record.containsKey("epoch") ? record.get("epoch") : record.get("step");
            Integer epoch = Values.smallInt(epochRaw);
            if (epoch == null) {
                skipped++;
                continue;
            }
            points.add(new LossPoint(epoch,
                    Values.finiteOrNull(record.containsKey("train_loss") ? record.get("train_loss") : record.get("loss")),
                    Values.finiteOrNull(record.get("val_loss")),
                    Values.finiteOrNull(record.get("lr")),
                    Values.finiteOrNull(record.containsKey("time_s") ? record.get("time_s") : record.get("elapsed_s"))));
        }
        if (points.size() > maxPoints) {
            int stride = (points.size() + maxPoints - 1) / maxPoints;
            LossPoint last = points.getLast();
            List<LossPoint> sampled = new ArrayList<>();
            for (int i = 0; i < points.size(); i += stride) sampled.add(points.get(i));
            if (sampled.getLast() != last) sampled.add(last);
            points = sampled;
            truncated = true;
        }
        Integer current = points.isEmpty() ? null : points.getLast().epoch();
        Double progress = null;
        if (current != null && totalEpochs != null) {
            // Contract: "epoch" is the 1-based number of completed epochs.
            progress = Math.min(Math.max(current / (double) totalEpochs, 0.0), 1.0);
        }
        return new LossResponse(runId, !points.isEmpty(), points, current, totalEpochs, progress, truncated, skipped, lines.provenance());
    }
}
