package com.compactai.research.service;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.ConfigResponse;
import com.compactai.research.model.Dto.LossPoint;
import com.compactai.research.model.Dto.LossResponse;
import com.compactai.research.model.Dto.PhysicsResponse;
import com.compactai.research.model.Dto.ReplayEvent;
import com.compactai.research.model.Dto.ReplayResponse;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.SimulationResponse;
import com.compactai.research.model.RunStatus;
import com.compactai.research.storage.Redactor;
import com.compactai.research.storage.RunStore;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Offline replay of a completed run. It only re-reads recorded artifacts: it never contacts the
 * agent, never submits a job and never invents an event. A run without a recorded agent tool
 * trace says so explicitly.
 */
public class ReplayService {

    static final String LABEL = "REPLAY — Previously completed experiment.";
    static final int MAX_TRAINING_EVENTS = 20;
    static final int MAX_TRACE_EVENTS = 50;

    private final RunService runs;
    private final MetricsService metrics;
    private final ObjectMapper mapper;

    public ReplayService(RunService runs, MetricsService metrics, ObjectMapper mapper) {
        this.runs = runs;
        this.metrics = metrics;
        this.mapper = mapper;
    }

    private record Trace(List<Map<String, Object>> records, String file) {}

    @SuppressWarnings("unchecked")
    private Trace trace(String runId, List<String> notices) {
        RunStore store = runs.store();
        try {
            RunStore.JsonLines lines = store.readJsonl(runId, "agent_trace.jsonl");
            if (lines.skipped() > 0) notices.add(lines.skipped() + " unreadable line(s) in agent_trace.jsonl were skipped.");
            if (lines.truncated()) notices.add("agent_trace.jsonl is large; only its most recent part is replayed.");
            return new Trace(lines.records(), "agent_trace.jsonl");
        } catch (ApiProblem e) {
            if (e.isCorruptOrTooLarge()) notices.add(e.getMessage());
            else if (!e.isNotFound()) throw e;
        }
        try {
            Object data = store.readJson(runId, "agent_trace.json").data();
            Object items = data instanceof Map<?, ?> m ? m.get("steps") : data;
            if (items instanceof List<?> list) {
                List<Map<String, Object>> out = new ArrayList<>();
                list.forEach(i -> { if (i instanceof Map) out.add((Map<String, Object>) i); });
                return new Trace(out, "agent_trace.json");
            }
            notices.add("agent_trace.json has an unexpected format and was not replayed.");
        } catch (ApiProblem e) {
            if (e.isCorruptOrTooLarge()) notices.add(e.getMessage());
            else if (!e.isNotFound()) throw e;
        }
        return new Trace(List.of(), null);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> json(Object value) {
        return mapper.convertValue(value, Map.class);
    }

    public ReplayResponse replay(String runId) {
        RunSummary summary = runs.store().getRun(runId);
        if (summary.status() != RunStatus.COMPLETED) {
            throw ApiProblem.conflict("Replay is available only for completed runs; this run is '" + summary.status().value() + "'.");
        }
        List<ReplayEvent> events = new ArrayList<>();
        List<String> notices = new ArrayList<>();

        ConfigResponse config = runs.config(runId);
        if (config.available()) {
            events.add(event(events, "config", "Validated ExperimentConfig recorded", Map.of("config", config.config()), summary.createdAt(), "config.yaml"));
        } else {
            notices.add("config.yaml is not available for this run.");
        }

        Trace trace = trace(runId, notices);
        if (trace.file() == null) notices.add("No recorded agent tool trace exists for this run; agent steps cannot be replayed.");
        for (Map<String, Object> raw : trace.records().subList(0, Math.min(trace.records().size(), MAX_TRACE_EVENTS))) {
            Map<String, Object> record = Redactor.map(raw);
            boolean isAnswer = "answer".equals(record.get("type")) || record.containsKey("answer") && !record.containsKey("tool");
            String tool = Values.str(record.getOrDefault("tool", "?"), 64);
            Object ts = record.get("timestamp") != null && !"".equals(record.get("timestamp")) ? record.get("timestamp") : record.get("started_at");
            events.add(event(events, isAnswer ? "agent_answer" : "agent_tool", isAnswer ? "Agent answer (recorded)" : "Tool call: " + tool,
                    record, Values.dateTime(ts), trace.file()));
        }

        LossResponse loss = runs.loss(runId);
        if (loss.available()) {
            List<LossPoint> points = loss.points();
            int stride = Math.max(1, (points.size() + MAX_TRAINING_EVENTS - 1) / MAX_TRAINING_EVENTS);
            List<LossPoint> sampled = new ArrayList<>();
            for (int i = 0; i < points.size(); i += stride) sampled.add(points.get(i));
            if (sampled.getLast() != points.getLast()) sampled.add(points.getLast());
            for (LossPoint p : sampled) events.add(event(events, "training", "Epoch " + p.epoch(), json(p), null, "metrics.jsonl"));
        } else {
            notices.add("No recorded training log (metrics.jsonl) for this run.");
        }

        PhysicsResponse physics = metrics.physics(runId);
        if (physics.available()) {
            events.add(event(events, "physics", "Physics validation: " + physics.overallStatus().toUpperCase(),
                    Map.of("checks", physics.checks().stream().map(this::json).toList()), null, "physics_report.json"));
        }
        BenchmarkResponse bench = metrics.benchmark(runId);
        if (bench.available()) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("accuracy", bench.accuracy().stream().filter(m -> "available".equals(m.status())).map(this::json).toList());
            payload.put("figures_of_merit", bench.figuresOfMerit().stream().filter(m -> "available".equals(m.status())).map(this::json).toList());
            events.add(event(events, "benchmark", "Benchmark report recorded", payload, null, "benchmark.json"));
        }
        SimulationResponse sim = metrics.simulation(runId);
        if (sim.exportAvailable()) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("export", sim.export().stream().map(this::json).toList());
            payload.putAll(sim.exportDetails());
            events.add(event(events, "export", "Verilog-A export report recorded", payload, null, "export/export_report.json"));
        }
        if (sim.spiceAvailable()) {
            events.add(event(events, "spice", "SPICE benchmark recorded", Map.of("rows", sim.spiceRows().stream().map(this::json).toList()),
                    null, "spice/spice_report.json"));
        }
        if (summary.endedAt() != null) {
            events.add(event(events, "note", "Run finished", Map.of("ended_at", summary.endedAt().format(java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME)), summary.endedAt(), "meta.json"));
        }
        return new ReplayResponse(LABEL, runId, summary, summary.startedAt() != null ? summary.startedAt() : summary.createdAt(),
                summary.endedAt(), trace.file() != null, loss.available(), events, notices);
    }

    private static ReplayEvent event(List<ReplayEvent> events, String kind, String title, Map<String, Object> payload,
                                     OffsetDateTime timestamp, String source) {
        return new ReplayEvent(events.size(), kind, title, timestamp, payload, source);
    }
}
