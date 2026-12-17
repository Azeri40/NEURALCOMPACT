package com.compactai.research.fizi;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.compactai.research.knowledge.DatasetQuery;
import com.compactai.research.knowledge.KnowledgeStore;
import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.ComparisonResponse;
import com.compactai.research.model.Dto.LossPoint;
import com.compactai.research.model.Dto.LossResponse;
import com.compactai.research.model.Dto.MetricValue;
import com.compactai.research.model.Dto.PhysicsResponse;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.TemplateDetail;
import com.compactai.research.model.RunStatus;
import com.compactai.research.service.ComparisonService;
import com.compactai.research.service.MetricsService;
import com.compactai.research.service.RunService;
import com.compactai.research.service.TemplateService;
import com.compactai.research.web.ApiProblem;

/**
 * Read-only research tools Fizi may call. Each returns values exactly as recorded in run artifacts,
 * with the artifact they came from; none of them computes, estimates or submits anything.
 */
public class FiziTools {

    public record Result(Map<String, Object> observation, List<String> runIds, String summary, boolean ok) {}

    private final RunService runs;
    private final MetricsService metrics;
    private final TemplateService templates;
    private final ComparisonService comparison;
    private final KnowledgeStore knowledge;

    public FiziTools(RunService runs, MetricsService metrics, TemplateService templates, ComparisonService comparison, KnowledgeStore knowledge) {
        this.runs = runs;
        this.metrics = metrics;
        this.templates = templates;
        this.comparison = comparison;
        this.knowledge = knowledge;
    }

    private static Map<String, Object> fn(String name, String description, Map<String, Object> properties, List<String> required) {
        Map<String, Object> params = new LinkedHashMap<>();
        params.put("type", "object");
        params.put("properties", properties);
        params.put("required", required);
        return Map.of("type", "function", "function", Map.of("name", name, "description", description, "parameters", params));
    }

    private static Map<String, Object> str(String description) {
        return Map.of("type", "string", "description", description);
    }

    public List<Map<String, Object>> definitions() {
        return List.of(
                fn("list_experiments", "List recorded CompactAI experiment runs (newest first). Use before discussing any run.",
                        Map.of("template", str("Device template id filter, e.g. finfet_n"), "model", str("Model filter, e.g. pcnn_hard"),
                                "status", str("Status filter, e.g. completed"), "limit", Map.of("type", "integer", "description", "Max runs (1-20)")),
                        List.of()),
                fn("get_experiment_results", "Recorded accuracy metrics, figures of merit and physics checks of one run, with provenance.",
                        Map.of("run_id", str("Exact run id")), List.of("run_id")),
                fn("get_training_progress", "Training/validation loss summary of one run from metrics.jsonl.",
                        Map.of("run_id", str("Exact run id")), List.of("run_id")),
                fn("compare_experiments", "Align recorded values of 2-4 runs and report fairness warnings. Never ranks.",
                        Map.of("run_ids", Map.of("type", "array", "items", Map.of("type", "string"), "description", "2-4 run ids")), List.of("run_ids")),
                fn("list_device_templates", "List device templates (FinFET, RRAM...) and their declared status.", Map.of(), List.of()),
                fn("get_device_template", "Inputs, outputs, physics constraints, sweep and supported models of one device template.",
                        Map.of("template_id", str("Template id, e.g. finfet_n")), List.of("template_id")),
                fn("search_materials", "Search the lab's materials (notebooks, recorded notebook outputs, dataset profiles) for passages.",
                        Map.of("query", str("Keywords"), "device", str("Optional device id, e.g. gaa_fet")), List.of("query")),
                fn("materials_overview", "What CompactAI holds per device: datasets, notebooks with the final recorded training metrics, "
                                + "Verilog-A modules the notebooks report, figures. Use for 'which devices/results are available'.",
                        Map.of("device", str("Optional device id, e.g. rram")), List.of()),
                fn("describe_dataset", "Columns, units, groups and value ranges of one materials dataset, as read from the file.",
                        Map.of("dataset_id", str("Dataset id from the catalog")), List.of("dataset_id")),
                fn("query_dataset", "Exact rows of a materials CSV matching column=value filters (max 40 rows). Use for specific data points.",
                        Map.of("dataset_id", str("Dataset id from the catalog"),
                                "filters", Map.of("type", "object", "description", "Column -> value, e.g. {\"lg_nm\": 15, \"Vds\": 0.5}"),
                                "columns", Map.of("type", "array", "items", Map.of("type", "string"), "description", "Columns to return"),
                                "limit", Map.of("type", "integer", "description", "Max rows (1-40)")),
                        List.of("dataset_id")));
    }

    public Result execute(String name, Map<String, Object> args) {
        try {
            return switch (name) {
                case "list_experiments" -> listExperiments(args);
                case "get_experiment_results" -> results(arg(args, "run_id"));
                case "get_training_progress" -> progress(arg(args, "run_id"));
                case "compare_experiments" -> compare(args.get("run_ids"));
                case "list_device_templates" -> listTemplates();
                case "get_device_template" -> template(arg(args, "template_id"));
                case "search_materials" -> searchMaterials(arg(args, "query"), args.get("device") instanceof String d ? d : null);
                case "materials_overview" -> materialsOverview(args.get("device") instanceof String d && !d.isBlank() ? d.strip() : null);
                case "describe_dataset" -> describeDataset(arg(args, "dataset_id"));
                case "query_dataset" -> queryDataset(args);
                default -> new Result(Map.of("error", "Unknown tool."), List.of(), "unknown tool", false);
            };
        } catch (ApiProblem e) {
            return new Result(Map.of("error", e.getMessage()), List.of(), e.getMessage(), false);
        }
    }

    private static String arg(Map<String, Object> args, String key) {
        Object v = args == null ? null : args.get(key);
        if (!(v instanceof String s) || s.isBlank()) throw ApiProblem.invalidInput("Missing argument '" + key + "'.");
        return s.strip();
    }

    private static Map<String, Object> runRow(RunSummary r) {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("run_id", r.runId());
        row.put("template", r.template());
        row.put("model", r.model());
        row.put("status", r.status().value());
        row.put("development_fixture", r.isFixture());
        row.put("created_at", r.createdAt() == null ? null : r.createdAt().toString());
        return row;
    }

    private Result listExperiments(Map<String, Object> args) {
        String template = args.get("template") instanceof String s && !s.isBlank() ? s.strip() : null;
        String model = args.get("model") instanceof String s && !s.isBlank() ? s.strip() : null;
        RunStatus status = null;
        if (args.get("status") instanceof String s && !s.isBlank()) status = RunStatus.normalize(s);
        int limit = args.get("limit") instanceof Number n ? Math.max(1, Math.min(20, n.intValue())) : 10;
        var page = runs.listRuns(new RunService.RunFilter(template, model, status, null, null, null), "created_at", true, limit, 0);
        List<Map<String, Object>> items = page.items().stream().map(FiziTools::runRow).toList();
        Map<String, Object> obs = new LinkedHashMap<>();
        obs.put("total", page.total());
        obs.put("runs", items);
        long fixtures = page.items().stream().filter(RunSummary::isFixture).count();
        obs.put("real_runs", items.size() - fixtures);
        obs.put("development_fixtures", fixtures);
        obs.put("note", fixtures == items.size() && !items.isEmpty()
                ? "ALL of these runs are development/test fixtures: there are no real experiment runs yet. Quote run ids exactly, including the leading '_'."
                : "Runs whose id starts with '_' are development/test fixtures, not research results. Quote run ids exactly.");
        return new Result(obs, page.items().stream().map(RunSummary::runId).toList(), page.total() + " run(s)", true);
    }

    private static Map<String, Object> metric(MetricValue m) {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("name", m.name());
        row.put("label", m.label());
        row.put("value", m.value());
        row.put("unit", m.unit());
        if (m.referenceValue() != null) {
            row.put("reference_value", m.referenceValue());
            row.put("reference_model", m.referenceModel());
            row.put("abs_error", m.absError());
            if (m.relError() != null) row.put("rel_error", m.relError());
        }
        row.put("source", m.provenance() == null ? null : m.provenance().artifact() + (m.provenance().key() != null ? "#" + m.provenance().key() : ""));
        return row;
    }

    private Result results(String runId) {
        RunSummary summary = runs.summary(runId);
        BenchmarkResponse bench = metrics.benchmark(runId);
        PhysicsResponse physics = metrics.physics(runId);
        Map<String, Object> obs = new LinkedHashMap<>(runRow(summary));
        obs.put("benchmark_available", bench.available());
        if (bench.available()) {
            obs.put("reference_model", bench.referenceModel());
            obs.put("eval_protocol", bench.evalProtocol());
            obs.put("accuracy", bench.accuracy().stream().filter(m -> "available".equals(m.status())).map(FiziTools::metric).toList());
            obs.put("figures_of_merit", bench.figuresOfMerit().stream().filter(m -> "available".equals(m.status())).map(FiziTools::metric).toList());
            obs.put("not_applicable", bench.figuresOfMerit().stream().filter(m -> "not_applicable".equals(m.status())).map(MetricValue::name).toList());
        }
        obs.put("physics_available", physics.available());
        if (physics.available()) {
            obs.put("physics_overall", physics.overallStatus());
            obs.put("physics_checks", physics.checks().stream().map(c -> {
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("check", c.label());
                row.put("status", c.status());
                row.put("value", c.value());
                row.put("tolerance", c.tolerance());
                row.put("unit", c.unit());
                return row;
            }).toList());
        }
        return new Result(obs, List.of(runId), "results of " + runId, true);
    }

    private Result progress(String runId) {
        LossResponse loss = runs.loss(runId);
        Map<String, Object> obs = new LinkedHashMap<>();
        obs.put("run_id", runId);
        obs.put("available", loss.available());
        if (loss.available()) {
            List<LossPoint> pts = loss.points();
            obs.put("points", pts.size());
            obs.put("first", Map.of("epoch", pts.getFirst().epoch(), "train_loss", nullable(pts.getFirst().trainLoss()), "val_loss", nullable(pts.getFirst().valLoss())));
            obs.put("last", Map.of("epoch", pts.getLast().epoch(), "train_loss", nullable(pts.getLast().trainLoss()), "val_loss", nullable(pts.getLast().valLoss())));
            pts.stream().filter(p -> p.valLoss() != null).min((a, b) -> Double.compare(a.valLoss(), b.valLoss()))
                    .ifPresent(best -> obs.put("best_val_loss", Map.of("epoch", best.epoch(), "val_loss", best.valLoss())));
            obs.put("total_epochs", loss.totalEpochs());
            obs.put("source", "metrics.jsonl");
        }
        return new Result(obs, List.of(runId), "training log of " + runId, true);
    }

    private static Object nullable(Double d) {
        return d == null ? "n/a" : d;
    }

    private Result compare(Object raw) {
        if (!(raw instanceof List<?> list) || list.size() < 2 || list.size() > 4) throw ApiProblem.invalidInput("Give 2-4 run ids.");
        List<String> ids = list.stream().map(String::valueOf).distinct().toList();
        for (String id : ids) if (!Dto.isValidRunId(id)) throw ApiProblem.invalidInput("Invalid run id.");
        ComparisonResponse cmp = comparison.compare(ids);
        List<Map<String, Object>> rows = new ArrayList<>();
        cmp.rows().forEach(row -> {
            if (row.values().values().stream().noneMatch(v -> v.value() != null)) return;
            Map<String, Object> r = new LinkedHashMap<>();
            r.put("metric", row.label());
            r.put("unit", row.unit());
            Map<String, Object> values = new LinkedHashMap<>();
            row.values().forEach((rid, v) -> values.put(rid, v.value()));
            r.put("values", values);
            rows.add(r);
        });
        Map<String, Object> obs = new LinkedHashMap<>();
        obs.put("comparable", cmp.comparable());
        obs.put("warnings", cmp.warnings());
        obs.put("rows", rows.subList(0, Math.min(rows.size(), 40)));
        return new Result(obs, ids, "compared " + ids.size() + " runs", true);
    }

    private Result listTemplates() {
        List<Map<String, Object>> items = templates.list().stream().map(t -> {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("template_id", t.templateId());
            row.put("device", t.device());
            row.put("name", t.name());
            row.put("status", t.status());
            return row;
        }).toList();
        return new Result(Map.of("templates", items), List.of(), items.size() + " template(s)", true);
    }

    private Result template(String id) {
        TemplateDetail d = templates.get(id);
        Map<String, Object> obs = new LinkedHashMap<>();
        obs.put("template_id", id);
        obs.put("device", d.summary().device());
        obs.put("status", d.summary().status());
        obs.put("inputs", d.summary().inputs());
        obs.put("outputs", d.summary().outputs());
        obs.put("constraints", d.summary().constraints());
        obs.put("supported_models", d.summary().supportedModels());
        obs.put("sweep", d.sweep());
        obs.put("figures_of_merit", d.figuresOfMerit());
        return new Result(obs, List.of(), "template " + id, true);
    }

    // ------------------------------------------------------------------ materials

    private Result searchMaterials(String query, String device) {
        String q = device == null || device.isBlank() ? query : query + " " + device.replace('_', ' ');
        List<KnowledgeStore.Hit> hits = knowledge.search(q, null, 4, 3200);
        List<Map<String, Object>> items = hits.stream().map(h -> {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("source", h.path() + (h.locator() == null || h.locator().isBlank() ? "" : " · " + h.locator()));
            row.put("section", h.section());
            row.put("kind", h.kind());
            row.put("device", h.device());
            row.put("text", h.text());
            return row;
        }).toList();
        return new Result(Map.of("passages", items), List.of(), items.size() + " passage(s)", true);
    }

    @SuppressWarnings("unchecked")
    private Result materialsOverview(String device) {
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Map<String, Object> d : knowledge.library()) {
            if (device != null && !device.equals(d.get("id"))) continue;
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("device", d.get("name"));
            row.put("id", d.get("id"));
            List<Object> files = (List<Object>) d.get("files");
            if (files.isEmpty()) {
                row.put("materials", "none yet");
                out.add(row);
                continue;
            }
            row.put("datasets", ((List<Object>) d.get("datasets")).stream()
                    .map(o -> ((Map<String, Object>) o).get("id") + ": " + ((Map<String, Object>) o).get("title")).toList());
            Map<String, Object> ws = knowledge.workspace(String.valueOf(d.get("id")));
            List<Object> nbs = new java.util.ArrayList<>();
            for (Object o : (List<Object>) ws.get("notebooks")) {
                Map<String, Object> nb = (Map<String, Object>) o;
                Map<String, Object> n = new LinkedHashMap<>();
                n.put("notebook", nb.get("path"));
                n.put("title", nb.get("title"));
                List<Object> finals = new java.util.ArrayList<>();
                for (Object t : (List<Object>) nb.getOrDefault("training", List.of())) {
                    Map<String, Object> run = (Map<String, Object>) t;
                    List<Object> pts = (List<Object>) run.get("points");
                    if (pts == null || pts.isEmpty()) continue;
                    finals.add(Map.of("run", run.get("label"), "source", nb.get("path") + " · " + run.get("locator"), "final", pts.getLast()));
                }
                n.put("recorded_training_results", finals);
                nbs.add(n);
            }
            row.put("notebooks", nbs);
            row.put("verilog_a_reported", ((List<Object>) d.get("verilog_a")).stream().map(o -> ((Map<String, Object>) o).get("module")).toList());
            row.put("figures", ((List<Object>) ws.get("figures")).size());
            out.add(row);
        }
        return new Result(Map.of("devices", out), List.of(), out.size() + " device(s)", true);
    }

    private Result describeDataset(String id) {
        Map<String, Object> p = knowledge.dataset(id);
        Map<String, Object> obs = new LinkedHashMap<>(p);
        obs.remove("plots");
        return new Result(obs, List.of(), "dataset " + id, true);
    }

    @SuppressWarnings("unchecked")
    private Result queryDataset(Map<String, Object> args) {
        String id = arg(args, "dataset_id");
        Map<String, Object> filters = args.get("filters") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        if (filters.size() > 8) throw ApiProblem.invalidInput("At most 8 filters.");
        List<String> columns = args.get("columns") instanceof List<?> l ? l.stream().map(String::valueOf).limit(12).toList() : List.of();
        int limit = args.get("limit") instanceof Number n ? n.intValue() : 20;
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("dataset_id", id);
        out.put("source", String.valueOf(knowledge.dataset(id).get("file")));
        out.putAll(DatasetQuery.run(knowledge.datasetFile(id), filters, columns, limit));
        return new Result(out, List.of(), out.get("matched_rows") + " matching row(s) in " + id, true);
    }
}
