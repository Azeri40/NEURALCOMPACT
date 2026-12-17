package com.compactai.research.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;

import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.ComparisonResponse;
import com.compactai.research.model.Dto.ComparisonRow;
import com.compactai.research.model.Dto.MetricValue;
import com.compactai.research.model.Dto.PhysicsCheckRow;
import com.compactai.research.model.Dto.PhysicsResponse;
import com.compactai.research.model.Dto.Provenance;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.SimulationResponse;
import com.compactai.research.model.Dto.SpiceRow;
import com.compactai.research.model.RunStatus;

/**
 * Side-by-side comparison of runs with scientific-fairness warnings. It never ranks models: it
 * aligns recorded values and warns when runs differ in dataset, protocol, template or reference.
 */
public class ComparisonService {

    private final MetricsService metrics;

    public ComparisonService(MetricsService metrics) {
        this.metrics = metrics;
    }

    public ComparisonResponse compare(List<String> runIds) {
        List<RunSummary> summaries = runIds.stream().map(id -> metrics.store().getRun(id)).toList();
        Map<String, ComparisonRow> rows = new LinkedHashMap<>();
        Map<String, String> protocols = new LinkedHashMap<>();
        Map<String, String> datasets = new LinkedHashMap<>();
        Map<String, String> references = new LinkedHashMap<>();

        for (RunSummary summary : summaries) {
            String runId = summary.runId();
            BenchmarkResponse bench = metrics.benchmark(runId);
            PhysicsResponse physics = metrics.physics(runId);
            SimulationResponse sim = metrics.simulation(runId);
            protocols.put(runId, bench.evalProtocol());
            datasets.put(runId, bench.datasetHash() != null ? bench.datasetHash() : summary.datasetHash());
            references.put(runId, bench.referenceModel());
            bench.accuracy().forEach(m -> put(rows, "accuracy", m, runId, null));
            bench.figuresOfMerit().forEach(m -> put(rows, "figures_of_merit", m, runId, null));
            bench.performance().forEach(m -> put(rows, "performance", m, runId, null));
            Double duration = summary.durationS();
            put(rows, "performance", new MetricValue("training_duration_s", "Training duration (meta.json)", duration, "s",
                    duration != null ? "available" : "not_available", null, null, null, null,
                    duration != null ? new Provenance(runId, "meta.json", null, "start/end", null, summary.isFixture()) : null), runId, null);
            for (PhysicsCheckRow check : physics.checks()) {
                String status = check.value() != null ? "available" : "not_applicable".equals(check.status()) ? "not_applicable" : "not_available";
                put(rows, "physics", new MetricValue(check.name(), check.label() + " (" + check.status() + ")", check.value(), check.unit(),
                        status, null, null, null, null, check.provenance()), runId, "physics." + check.name());
            }
            for (SpiceRow spice : sim.spiceRows()) {
                put(rows, "spice", MetricValue.of(spice.circuit() + "." + spice.model() + ".convergence_rate",
                        spice.circuit() + " / " + spice.model() + ": convergence", spice.convergenceRate(), "fraction", spice.provenance()), runId, null);
                put(rows, "spice", MetricValue.of(spice.circuit() + "." + spice.model() + ".median_runtime_s",
                        spice.circuit() + " / " + spice.model() + ": median runtime", spice.medianRuntimeS(), "s", spice.provenance()), runId, null);
            }
        }
        // Fill gaps so every row has an explicit entry per run.
        for (ComparisonRow row : rows.values()) {
            for (RunSummary s : summaries) {
                row.values().putIfAbsent(s.runId(), MetricValue.missing(row.metric(), row.label(), row.unit()));
            }
        }
        List<String> warnings = new ArrayList<>();
        boolean comparable = fairness(summaries, datasets, protocols, references, warnings);
        return new ComparisonResponse(summaries, List.copyOf(rows.values()), comparable, warnings);
    }

    private static void put(Map<String, ComparisonRow> rows, String group, MetricValue metric, String runId, String key) {
        String rowKey = key != null ? key : group + "." + metric.name();
        rows.computeIfAbsent(rowKey, k -> new ComparisonRow(metric.name(), metric.label(), metric.unit(), group, new LinkedHashMap<>()))
                .values().put(runId, metric);
    }

    static boolean fairness(List<RunSummary> summaries, Map<String, String> datasets, Map<String, String> protocols,
                            Map<String, String> references, List<String> warnings) {
        boolean comparable = true;
        List<String> missingDs = datasets.entrySet().stream().filter(e -> e.getValue() == null || e.getValue().isEmpty()).map(Map.Entry::getKey).toList();
        Set<String> knownDs = new LinkedHashSet<>(datasets.values().stream().filter(v -> v != null && !v.isEmpty()).toList());
        if (knownDs.size() > 1) {
            comparable = false;
            warnings.add("Runs use different datasets (dataset_hash differs) — the comparison may not be scientifically fair.");
        }
        if (!missingDs.isEmpty()) {
            warnings.add("Dataset hash not recorded for: " + String.join(", ", missingDs) + " — dataset equality cannot be verified.");
        }
        Set<String> knownProtocols = new TreeSet<>(protocols.values().stream().filter(Objects::nonNull).filter(v -> !v.isEmpty()).toList());
        if (knownProtocols.size() > 1) {
            comparable = false;
            warnings.add("Evaluation protocols differ (" + String.join(", ", knownProtocols) + ") — metrics are not directly comparable.");
        }
        if (protocols.values().stream().anyMatch(Objects::isNull)) {
            warnings.add("Evaluation protocol is not recorded for some runs; protocol compatibility cannot be verified.");
        }
        Set<String> templates = new java.util.HashSet<>();
        summaries.forEach(s -> templates.add(String.valueOf(s.template())));
        if (templates.size() > 1) {
            comparable = false;
            warnings.add("Runs belong to different device templates — device-specific metrics are not comparable.");
        }
        Set<String> knownRefs = new LinkedHashSet<>(references.values().stream().filter(Objects::nonNull).filter(v -> !v.isEmpty()).toList());
        if (knownRefs.size() > 1) {
            comparable = false;
            warnings.add("Runs were evaluated against different reference models.");
        }
        if (summaries.stream().anyMatch(RunSummary::isFixture)) {
            warnings.add("Includes DEVELOPMENT / TEST FIXTURE runs — not research results.");
        }
        List<String> unfinished = summaries.stream().filter(s -> s.status() != RunStatus.COMPLETED).map(RunSummary::runId).toList();
        if (!unfinished.isEmpty()) {
            warnings.add("Not completed: " + String.join(", ", unfinished) + " — values may be partial.");
        }
        return comparable;
    }
}
