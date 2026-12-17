package com.compactai.research.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import com.compactai.research.model.Dto.ArtifactInfo;
import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.MetricValue;
import com.compactai.research.model.Dto.MetricsResponse;
import com.compactai.research.model.Dto.PhysicsCheckRow;
import com.compactai.research.model.Dto.PhysicsResponse;
import com.compactai.research.model.Dto.Provenance;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.SimulationResponse;
import com.compactai.research.model.Dto.SpiceRow;
import com.compactai.research.storage.RunStore;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;

/**
 * Normalises teammates' scientific reports into provenance-carrying API values.
 *
 * <p>This class never computes a scientific metric from model outputs. It only <i>reads</i> values that
 * Polad (benchmark.json), Tural (physics_report.json) and Samur (export_report.json,
 * spice_report.json) wrote. The only arithmetic is the error between a reported prediction and a
 * reported reference (absolute, and relative where meaningful), a documented function of two
 * recorded numbers. Accepted shapes: docs/ali/integration_contracts.md.
 */
public class MetricsService {

    record Spec(String name, String label, String unit, List<String> aliases, boolean relativeErrorMeaningful) {
        Spec(String name, String label, String unit, String... aliases) {
            this(name, label, unit, List.of(aliases), false);
        }

        Spec rel() {
            return new Spec(name, label, unit, aliases, true);
        }
    }

    static final List<Spec> ACCURACY = List.of(
            new Spec("mae", "MAE", "A", "mae_a", "mae_on"),
            new Spec("rmse", "RMSE", "A", "rmse_a", "rmse_on"),
            new Spec("nrmse", "NRMSE (on-region)", "fraction", "nrmse_on"),
            new Spec("log_rmse", "Log-RMSE", "dec", "log_rmse_dec", "logrmse"),
            new Spec("max_rel_error", "Max relative error (on-region)", "fraction", "max_rel_err", "max_relative_error"),
            new Spec("iv_transfer_log_rmse", "I–V transfer log-RMSE", "dec"),
            new Spec("iv_output_log_rmse", "I–V output log-RMSE", "dec"),
            new Spec("cv_error", "C–V fit error", "fraction", "cv_fit_error"));
    static final List<Spec> FINFET_FOM = List.of(
            new Spec("vth_lin", "Vth (linear, Vds=0.05 V)", "V", "vth"),
            new Spec("vth_sat", "Vth (saturation)", "V"),
            new Spec("ss", "Subthreshold swing", "mV/dec", "subthreshold_swing").rel(),
            new Spec("dibl", "DIBL", "mV/V"),
            new Spec("ion", "Ion", "A", "i_on").rel(),
            new Spec("ioff", "Ioff", "A", "i_off").rel(),
            new Spec("ion_ioff", "Ion/Ioff", "ratio", "ion_ioff_ratio", "on_off_ratio").rel());
    static final List<Spec> RRAM_FOM = List.of(
            new Spec("r_lrs", "LRS resistance", "Ω", "lrs_resistance").rel(),
            new Spec("r_hrs", "HRS resistance", "Ω", "hrs_resistance").rel(),
            new Spec("ron_roff", "Ron/Roff", "ratio", "ron_roff_ratio").rel());
    static final List<Spec> PERFORMANCE = List.of(
            new Spec("latency_batch1_ms", "Inference latency (batch 1)", "ms", "latency_ms_batch1"),
            new Spec("latency_batch10000_ms", "Inference latency (batch 10 000)", "ms", "latency_ms_batch10000"),
            new Spec("training_time_s", "GPU training time (sacct Elapsed)", "s", "train_time_s", "gpu_training_time_s"),
            new Spec("peak_gpu_memory_gb", "Peak GPU memory", "GB", "peak_gpu_mem_gb"));

    static final Map<String, String[]> PHYSICS_LABELS = Map.of(
            "zero_current", new String[] {"Zero-current constraint", "Ids must vanish at Vds = 0 (no energy source at zero drain bias)."},
            "gummel_symmetry", new String[] {"Gummel symmetry test (GST)", "Vd=+Vx, Vs=−Vx: current and its 1st–3rd derivatives must be symmetric around Vx=0."},
            "smoothness", new String[] {"Derivative smoothness", "No kinks in 2nd/3rd derivatives (kink index on a fine grid)."},
            "monotonicity", new String[] {"Monotonicity in Vgs", "∂Ids/∂Vgs ≥ 0 for Vds > 0."},
            "passivity", new String[] {"Passivity", "Ids·Vds ≥ 0: the device never delivers power."},
            "charge_conservation", new String[] {"Charge conservation", "Qg + Qd + Qs = 0."});
    static final Map<String, String> PHYSICS_ALIASES = Map.of(
            "zero_current_check", "zero_current", "i0", "zero_current", "gst", "gummel_symmetry",
            "gummel_symmetry_check", "gummel_symmetry", "smoothness_check", "smoothness", "kink", "smoothness",
            "monotonicity_check", "monotonicity", "passivity_check", "passivity",
            "charge_conservation_check", "charge_conservation", "q_cons", "charge_conservation");
    private static final Set<String> RESERVED = Set.of("metrics", "accuracy", "fom", "figures_of_merit", "latency",
            "performance", "reference", "predicted", "model");

    private final RunStore store;

    public MetricsService(RunStore store) {
        this.store = store;
    }

    public RunStore store() {
        return store;
    }

    private static Spec canonical(String name, List<Spec> specs) {
        String key = name.strip().toLowerCase(Locale.ROOT);
        for (Spec s : specs) if (key.equals(s.name()) || s.aliases().contains(key)) return s;
        return null;
    }

    /** A metric may be a bare number or {@code {"value": x, "unit": "..."}}. */
    private static Object[] valueAndUnit(Object raw) {
        if (raw instanceof Map<?, ?> m) {
            Object v = m.containsKey("value") ? m.get("value") : m.get("mean");
            return new Object[] {Values.finiteOrNull(v), m.get("unit") instanceof String u ? u : null};
        }
        return new Object[] {Values.finiteOrNull(raw), null};
    }

    private static Provenance prov(Provenance base, String key) {
        return base == null ? null : base.withKey(key);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object o) {
        return o instanceof Map ? (Map<String, Object>) o : null;
    }

    // ------------------------------------------------------------------ benchmark (Polad + Tural FoM)
    public BenchmarkResponse benchmark(String runId) {
        RunSummary summary = store.getRun(runId);
        RunStore.Parsed<Object> parsed;
        try {
            parsed = store.readJson(runId, "benchmark.json");
        } catch (ApiProblem e) {
            if (e.isNotFound()) return BenchmarkResponse.unavailable(runId, null);
            if (e.isCorruptOrTooLarge()) return BenchmarkResponse.unavailable(runId, e.getMessage());
            throw e;
        }
        Map<String, Object> report = asMap(parsed.data());
        if (report == null) return BenchmarkResponse.unavailable(runId, "benchmark.json is not a JSON object.");
        Provenance provenance = parsed.provenance();

        Object familyRaw = report.get("device_family");
        String family = (familyRaw != null && !"".equals(familyRaw) && !Boolean.FALSE.equals(familyRaw)
                ? String.valueOf(familyRaw) : summary.template() != null ? summary.template() : "").toLowerCase(Locale.ROOT);
        boolean isRram = family.startsWith("rram");
        Object refRaw = report.get("reference_model") != null && !"".equals(report.get("reference_model"))
                ? report.get("reference_model") : report.get("reference");
        String referenceModel = refRaw instanceof String s && !s.isEmpty() ? s : null;

        String blockKey = null;
        for (String k : List.of("metrics", "accuracy")) {
            if (report.get(k) instanceof Map) {
                blockKey = k;
                break;
            }
        }
        Map<String, Object> metricsBlock = blockKey != null ? asMap(report.get(blockKey)) : report;
        List<MetricValue> accuracy = flatMetrics(metricsBlock, ACCURACY, provenance, blockKey != null ? blockKey : "", true);

        List<MetricValue> foms = fomMetrics(report, isRram ? RRAM_FOM : FINFET_FOM, provenance, referenceModel);
        if (isRram) {
            // FinFET figures of merit are explicitly not applicable to RRAM (PDF §18.1).
            for (Spec s : FINFET_FOM) foms.add(MetricValue.notApplicable(s.name(), s.label(), s.unit()));
        }

        Map<String, Object> perfBlock = report.get("performance") instanceof Map ? asMap(report.get("performance")) : report;
        Map<String, Object> latency = report.get("latency") instanceof Map ? asMap(report.get("latency")) : Map.of();
        Map<String, Object> merged = new LinkedHashMap<>(perfBlock);
        latency.forEach((k, v) -> merged.put(k.startsWith("latency") ? k : "latency_" + k, v));
        List<MetricValue> performance = flatMetrics(merged, PERFORMANCE, provenance, "performance", false);

        Object ds = report.get("dataset_hash");
        Object protocol = report.get("eval_protocol") != null && !"".equals(report.get("eval_protocol")) ? report.get("eval_protocol") : report.get("split");
        return new BenchmarkResponse(runId, true, isRram ? "rram" : family.isEmpty() ? null : family, referenceModel,
                strOrNull(ds instanceof String s && !s.isEmpty() ? s : summary.datasetHash()), strOrNull(protocol),
                accuracy, foms, performance, provenance, null);
    }

    private List<MetricValue> flatMetrics(Map<String, Object> block, List<Spec> specs, Provenance provenance, String prefix,
                                          boolean includeUnknown) {
        Map<String, MetricValue> found = new LinkedHashMap<>();
        for (Map.Entry<String, Object> e : block.entrySet()) {
            String key = e.getKey();
            if (RESERVED.contains(key)) continue;
            Spec spec = canonical(key, specs);
            Object[] vu = valueAndUnit(e.getValue());
            Double value = (Double) vu[0];
            String unit = (String) vu[1];
            String provKey = prefix.isEmpty() ? key : prefix + "." + key;
            if (spec == null) {
                if (!includeUnknown || value == null || prefix.isEmpty()) continue;
                found.put(key, new MetricValue(key, key, value, unit, "available", null, null, null, null, prov(provenance, provKey)));
                continue;
            }
            found.put(spec.name(), MetricValue.of(spec.name(), spec.label(), value, unit != null ? unit : spec.unit(), prov(provenance, provKey)));
        }
        List<MetricValue> ordered = new ArrayList<>();
        for (Spec s : specs) {
            MetricValue v = found.remove(s.name());
            ordered.add(v != null ? v : MetricValue.missing(s.name(), s.label(), s.unit()));
        }
        ordered.addAll(found.values());
        return ordered;
    }

    private List<MetricValue> fomMetrics(Map<String, Object> report, List<Spec> specs, Provenance provenance, String referenceModel) {
        Object blockRaw = report.get("fom") != null ? report.get("fom") : report.get("figures_of_merit");
        Map<String, Object> block = asMap(blockRaw);
        if (block == null || block.isEmpty()) block = Map.of();
        // Shape 1: {"model": {...}, "reference": {...}}
        Object predRaw = block.get("model") != null ? block.get("model") : block.get("predicted");
        Map<String, Object> predictedMap = asMap(predRaw);
        Map<String, Object> referenceMap = asMap(block.get("reference"));
        List<MetricValue> values = new ArrayList<>();
        for (Spec spec : specs) {
            String keyUsed = null;
            Double predicted = null;
            Double reference = null;
            String unit = null;
            List<String> candidates = new ArrayList<>();
            candidates.add(spec.name());
            candidates.addAll(spec.aliases());
            if (predictedMap != null || referenceMap != null) {
                for (String c : candidates) {
                    if (predictedMap != null && predictedMap.containsKey(c)) {
                        Object[] vu = valueAndUnit(predictedMap.get(c));
                        predicted = (Double) vu[0];
                        unit = (String) vu[1];
                        keyUsed = "fom.model." + c;
                    }
                    if (referenceMap != null && referenceMap.containsKey(c)) {
                        Object[] vu = valueAndUnit(referenceMap.get(c));
                        reference = (Double) vu[0];
                        unit = unit != null ? unit : (String) vu[1];
                        keyUsed = keyUsed != null ? keyUsed : "fom.reference." + c;
                    }
                }
            } else {
                // Shape 2: {"vth_lin": {"predicted": x, "reference": y, "unit": "V"}} or a bare number
                for (String c : candidates) {
                    if (block.containsKey(c)) {
                        Object raw = block.get(c);
                        keyUsed = "fom." + c;
                        if (raw instanceof Map<?, ?> m) {
                            Object p = m.containsKey("predicted") ? m.get("predicted") : m.containsKey("model") ? m.get("model") : m.get("value");
                            predicted = Values.finiteOrNull(p);
                            reference = Values.finiteOrNull(m.get("reference"));
                            unit = m.get("unit") instanceof String u ? u : null;
                        } else {
                            predicted = Values.finiteOrNull(raw);
                        }
                        break;
                    }
                }
            }
            Double absErr = null;
            Double relErr = null;
            if (predicted != null && reference != null) {
                absErr = Math.abs(predicted - reference);
                if (spec.relativeErrorMeaningful() && reference != 0) relErr = absErr / Math.abs(reference);
            }
            values.add(new MetricValue(spec.name(), spec.label(), predicted, unit != null ? unit : spec.unit(),
                    predicted != null ? "available" : "not_available", reference,
                    reference != null ? referenceModel : null, absErr, relErr, keyUsed != null ? prov(provenance, keyUsed) : null));
        }
        return values;
    }

    // ------------------------------------------------------------------ physics (Tural's checks)
    public PhysicsResponse physics(String runId) {
        store.runDir(runId);
        RunStore.Parsed<Object> parsed;
        try {
            parsed = store.readJson(runId, "physics_report.json");
        } catch (ApiProblem e) {
            if (e.isNotFound()) return PhysicsResponse.unavailable(runId, null);
            if (e.isCorruptOrTooLarge()) return PhysicsResponse.unavailable(runId, e.getMessage());
            throw e;
        }
        Map<String, Object> report = asMap(parsed.data());
        if (report == null) return PhysicsResponse.unavailable(runId, "physics_report.json is not a JSON object.");
        Provenance provenance = parsed.provenance();

        List<PhysicsCheckRow> rows = new ArrayList<>();
        if (report.get("checks") instanceof List<?> list) {
            for (int i = 0; i < list.size(); i++) {
                Map<String, Object> item = asMap(list.get(i));
                if (item != null && item.get("name") instanceof String name) rows.add(physicsRow(name, item, provenance, "checks[" + i + "]"));
            }
        } else {
            Map<String, Object> checks = asMap(report.get("checks"));
            Map<String, Object> source = checks != null ? checks : report;
            String prefix = checks != null ? "checks." : "";
            for (Map.Entry<String, Object> e : source.entrySet()) {
                Map<String, Object> item = asMap(e.getValue());
                if (item != null) rows.add(physicsRow(e.getKey(), item, provenance, prefix + e.getKey()));
            }
        }
        Object overallRaw = report.containsKey("overall_pass") ? report.get("overall_pass")
                : report.containsKey("physics_pass") ? report.get("physics_pass") : report.get("passed");
        String overall = statusFrom(overallRaw);
        if (overall == null) {
            boolean anyFail = rows.stream().anyMatch(r -> "fail".equals(r.status()));
            boolean anyPass = rows.stream().anyMatch(r -> "pass".equals(r.status()));
            overall = anyFail ? "fail" : anyPass ? "pass" : "not_available";
        }
        return new PhysicsResponse(runId, true, overall, rows, provenance, null);
    }

    private static PhysicsCheckRow physicsRow(String name, Map<String, Object> item, Provenance provenance, String key) {
        String canonical = PHYSICS_ALIASES.getOrDefault(name.toLowerCase(Locale.ROOT), name.toLowerCase(Locale.ROOT));
        String[] label = PHYSICS_LABELS.getOrDefault(canonical, new String[] {name, null});
        String status;
        if (Boolean.FALSE.equals(item.get("applicable"))) {
            status = "not_applicable";
        } else {
            Object raw = firstKey(item, "passed", "pass", "ok", "status");
            status = statusFrom(raw);
            if (status == null) status = "not_available";
        }
        Double value = Values.finiteOrNull(firstKey(item, "value", "measured", "metric"));
        Object details = truthy(item.get("explanation")) ? item.get("explanation") : truthy(item.get("details")) ? item.get("details") : item.get("message");
        String explanation = truthy(details) ? truncate(String.valueOf(details), 500) : label[1];
        return new PhysicsCheckRow(canonical, label[0], value, Values.finiteOrNull(firstKey(item, "tolerance", "threshold", "tol")),
                item.get("unit") instanceof String u ? u : null, status, explanation, prov(provenance, key));
    }

    /** Python {@code d.get(a, d.get(b, ...))}: the first key that is present, even if its value is null. */
    private static Object firstKey(Map<String, Object> m, String... keys) {
        for (String k : keys) if (m.containsKey(k)) return m.get(k);
        return null;
    }

    private static boolean truthy(Object o) {
        return o != null && !"".equals(o) && !Boolean.FALSE.equals(o);
    }

    public MetricsResponse metrics(String runId) {
        return new MetricsResponse(runId, benchmark(runId), physics(runId));
    }

    // ------------------------------------------------------------------ export and SPICE (Samur)
    public SimulationResponse simulation(String runId) {
        store.runDir(runId);
        List<String> errors = new ArrayList<>();
        List<MetricValue> exportMetrics = new ArrayList<>();
        Map<String, Object> exportDetails = new LinkedHashMap<>();
        Provenance exportProv = null;
        try {
            RunStore.Parsed<Object> parsed = store.readJson(runId, "export/export_report.json");
            exportProv = parsed.provenance();
            Map<String, Object> export = asMap(parsed.data());
            if (export != null) {
                Map<String, Object> eq = asMap(export.get("equivalence"));
                if (eq == null) eq = Map.of();
                String[][] keys = {
                        {"max_rel_error", "Equivalence: max relative error (PyTorch vs ngspice)", "fraction"},
                        {"derivative_error", "Equivalence: derivative error", "fraction"},
                        {"n_points", "Equivalence: bias points compared", "points"}};
                for (String[] k : keys) {
                    exportMetrics.add(MetricValue.of("equivalence_" + k[0], k[1], Values.finiteOrNull(eq.get(k[0])), k[2],
                            prov(exportProv, "equivalence." + k[0])));
                }
                for (String k : List.of("openvaf_version", "weights_sha256", "warnings", "passed")) {
                    if (export.containsKey(k)) exportDetails.put(k, export.get(k));
                }
                if (eq.containsKey("passed")) exportDetails.put("equivalence_passed", eq.get("passed"));
            } else {
                errors.add("export_report.json is not a JSON object.");
            }
        } catch (ApiProblem e) {
            if (e.isCorruptOrTooLarge()) errors.add(e.getMessage());
            else if (!e.isNotFound()) throw e;
        }

        List<SpiceRow> spiceRows = new ArrayList<>();
        Provenance spiceProv = null;
        try {
            RunStore.Parsed<Object> parsed = store.readJson(runId, "spice/spice_report.json");
            spiceProv = parsed.provenance();
            Map<String, Object> spice = asMap(parsed.data());
            if (spice != null && spice.get("circuits") instanceof List<?> circuits) {
                for (int i = 0; i < Math.min(circuits.size(), 200); i++) {
                    Map<String, Object> item = asMap(circuits.get(i));
                    if (item == null) continue;
                    spiceRows.add(new SpiceRow(truncate(String.valueOf(item.getOrDefault("circuit", "?")), 40),
                            truncate(String.valueOf(item.getOrDefault("model", "?")), 40),
                            Values.finiteOrNull(item.get("convergence_rate")), Values.finiteOrNull(item.get("median_runtime_s")),
                            Values.finiteOrNull(item.get("iqr_runtime_s")), Values.finiteOrNull(item.get("newton_iterations")),
                            Values.smallInt(item.get("n_repeats")), Values.smallInt(item.get("n_scenarios")),
                            prov(spiceProv, "circuits[" + i + "]")));
                }
            } else if (parsed.data() != null) {
                errors.add("spice_report.json has no 'circuits' list.");
            }
        } catch (ApiProblem e) {
            if (e.isCorruptOrTooLarge()) errors.add(e.getMessage());
            else if (!e.isNotFound()) throw e;
        }

        List<ArtifactInfo> artifacts = store.listArtifacts(runId);
        List<String> curves = artifacts.stream().filter(a -> "csv".equals(a.kind())).map(ArtifactInfo::path).toList();
        String va = artifacts.stream().filter(a -> "verilog_a".equals(a.kind())).map(ArtifactInfo::path).findFirst().orElse(null);
        return new SimulationResponse(runId, exportProv != null, exportMetrics, exportDetails, exportProv,
                spiceProv != null, spiceRows, spiceProv, va, curves, errors);
    }

    static String statusFrom(Object raw) {
        if (raw instanceof Boolean b) return b ? "pass" : "fail";
        if (raw instanceof String s) {
            String t = s.strip().toLowerCase(Locale.ROOT);
            if (Set.of("pass", "passed", "ok", "true").contains(t)) return "pass";
            if (Set.of("fail", "failed", "false", "violation").contains(t)) return "fail";
            if (Set.of("n/a", "not_applicable", "na").contains(t)) return "not_applicable";
        }
        return null;
    }

    private static String strOrNull(Object v) {
        return v instanceof String s && !s.isEmpty() ? truncate(s, 200) : null;
    }

    private static String truncate(String s, int max) {
        return s.length() > max ? s.substring(0, max) : s;
    }
}
