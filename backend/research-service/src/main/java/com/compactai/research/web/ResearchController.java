package com.compactai.research.web;

import java.io.InputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.core.io.InputStreamResource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.compactai.research.config.ResearchProperties;
import com.compactai.research.config.SecurityConfig;
import com.compactai.research.config.Version;
import com.compactai.research.fizi.FiziService;
import com.compactai.research.integration.AgentAdapter;
import com.compactai.research.integration.GatewayAdapter;
import com.compactai.research.integration.PythonBridge;
import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.ArtifactManifest;
import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.BudgetStatus;
import com.compactai.research.model.Dto.CancelRequest;
import com.compactai.research.model.Dto.CancelResponse;
import com.compactai.research.model.Dto.CapabilitiesResponse;
import com.compactai.research.model.Dto.ChatRequest;
import com.compactai.research.model.Dto.ChatResponse;
import com.compactai.research.model.Dto.ComparisonRequest;
import com.compactai.research.model.Dto.ComparisonResponse;
import com.compactai.research.model.Dto.ComponentStatus;
import com.compactai.research.model.Dto.ConfigResponse;
import com.compactai.research.model.Dto.ExperimentSubmitRequest;
import com.compactai.research.model.Dto.ExperimentSubmitResponse;
import com.compactai.research.model.Dto.ExperimentValidateRequest;
import com.compactai.research.model.Dto.ExperimentValidateResponse;
import com.compactai.research.model.Dto.HealthResponse;
import com.compactai.research.model.Dto.JobDetail;
import com.compactai.research.model.Dto.JobSummary;
import com.compactai.research.model.Dto.LossResponse;
import com.compactai.research.model.Dto.MetricsResponse;
import com.compactai.research.model.Dto.Page;
import com.compactai.research.model.Dto.PhysicsResponse;
import com.compactai.research.model.Dto.ReadyResponse;
import com.compactai.research.model.Dto.ReplayResponse;
import com.compactai.research.model.Dto.RunDetail;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.SimulationResponse;
import com.compactai.research.model.Dto.TableResponse;
import com.compactai.research.model.Dto.TemplateDetail;
import com.compactai.research.model.Dto.TemplateSummary;
import com.compactai.research.model.RunStatus;
import com.compactai.research.service.ChatService;
import com.compactai.research.service.ComparisonService;
import com.compactai.research.service.JobService;
import com.compactai.research.service.MetricsService;
import com.compactai.research.service.ReplayService;
import com.compactai.research.service.RunService;
import com.compactai.research.service.RunService.RunFilter;
import com.compactai.research.service.TemplateService;
import com.compactai.research.storage.RunStore;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * The CompactAI research API, path-for-path compatible with the former FastAPI backend.
 * Every endpoint is read-only except chat, cancellation and structured submission.
 */
@RestController
public class ResearchController {

    private static final Set<String> INLINE_TYPES = Set.of("image/png", "image/jpeg", "application/json", "text/csv");

    private final ResearchProperties properties;
    private final RunStore store;
    private final RunService runs;
    private final MetricsService metrics;
    private final TemplateService templates;
    private final JobService jobs;
    private final GatewayAdapter gateway;
    private final AgentAdapter agent;
    private final ChatService chat;
    private final ComparisonService comparison;
    private final ReplayService replay;
    private final PythonBridge bridge;
    private final FiziService fizi;

    public ResearchController(ResearchProperties properties, RunStore store, RunService runs, MetricsService metrics,
                              TemplateService templates, JobService jobs, GatewayAdapter gateway, AgentAdapter agent,
                              ChatService chat, ComparisonService comparison, ReplayService replay, PythonBridge bridge,
                              FiziService fizi) {
        this.properties = properties;
        this.store = store;
        this.runs = runs;
        this.metrics = metrics;
        this.templates = templates;
        this.jobs = jobs;
        this.gateway = gateway;
        this.agent = agent;
        this.chat = chat;
        this.comparison = comparison;
        this.replay = replay;
        this.bridge = bridge;
        this.fizi = fizi;
    }

    // ------------------------------------------------------------------ health
    @Tag(name = "health")
    @Operation(summary = "Liveness check")
    @GetMapping("/health")
    public HealthResponse health() {
        return new HealthResponse("ok", Version.SERVICE, Version.VALUE, properties.mode());
    }

    @Tag(name = "health")
    @Operation(summary = "Readiness of storage, agent, Job Gateway and Fizi")
    @GetMapping("/ready")
    public ReadyResponse ready() {
        Map<String, ComponentStatus> components = new LinkedHashMap<>();
        boolean storage = store.isAvailable();
        components.put("runs_storage", new ComponentStatus(storage ? "ok" : "unavailable", storage ? null : "Runs directory is not accessible."));
        boolean tpl = templates.isAvailable();
        components.put("device_templates", new ComponentStatus(tpl ? "ok" : "unavailable", tpl ? null : "Device template library not found."));
        components.put("agent", agentStatus());
        boolean ledger = jobs.isAvailable();
        components.put("job_ledger", new ComponentStatus(ledger ? "ok" : "unavailable", ledger ? null : "jobs.db is not reachable."));
        boolean gatewayDisabled = "disabled".equals(properties.gateway().mode());
        components.put("job_gateway", new ComponentStatus(gatewayDisabled ? "disabled" : gateway.isAvailable() ? "ok" : "unavailable",
                gatewayDisabled ? "Cancellation and submission are disabled." : null));
        components.put("python_bridge", bridge.health() != null ? new ComponentStatus("ok", null)
                : new ComponentStatus("unavailable", "Python scientific bridge is not running."));
        FiziService.Status f = fizi.status();
        components.put("fizi", new ComponentStatus(f.available() ? "ok" : "none".equals(f.provider()) ? "disabled" : "unavailable", f.detail()));
        return new ReadyResponse(storage ? "ready" : "degraded", Version.VALUE, properties.mode(), components);
    }

    private ComponentStatus agentStatus() {
        String mode = agent.mode();
        if (mode.equals("disabled")) return new ComponentStatus("disabled", "Agent unavailable — live integration is not currently connected.");
        if (mode.equals("dev")) return new ComponentStatus("ok", "DEVELOPMENT adapter (not a live LLM agent).");
        boolean ok = agent.isAvailable();
        return new ComponentStatus(ok ? "ok" : "unavailable", ok ? "mode=" + mode : "Agent unavailable — live integration is not currently connected.");
    }

    @Tag(name = "health")
    @Operation(summary = "What this deployment can do")
    @GetMapping("/capabilities")
    public CapabilitiesResponse capabilities() {
        boolean gatewayOk = gateway.isAvailable();
        FiziService.Status f = fizi.status();
        return new CapabilitiesResponse(Version.VALUE, properties.mode(), agent.mode(),
                !agent.mode().equals("disabled") && agent.isAvailable(), gatewayOk, gatewayOk, gatewayOk,
                bridge.capability("shared_experiment_config"), bridge.capability("shared_evaluation_schemas"),
                properties.apiToken() != null, 5.0, "java-spring-boot", f.provider(), f.available());
    }

    // ------------------------------------------------------------------ runs
    @Tag(name = "runs")
    @Operation(summary = "List experiment runs")
    @GetMapping("/runs")
    public Page<RunSummary> listRuns(
            @RequestParam(required = false) @Pattern(regexp = "^[a-z0-9_]{1,64}$") String template,
            @RequestParam(required = false) @Pattern(regexp = "^[a-z0-9_]{1,40}$") String model,
            @RequestParam(required = false) RunStatus status,
            @RequestParam(required = false) @Size(max = 100) String q,
            @RequestParam(required = false) OffsetDateTime since,
            @RequestParam(required = false) OffsetDateTime until,
            @RequestParam(defaultValue = "created_at") @Pattern(regexp = "^(created_at|run_id|template|model|status|duration_s)$") String sort,
            @RequestParam(defaultValue = "desc") @Pattern(regexp = "^(asc|desc)$") String order,
            @RequestParam(defaultValue = "50") @Min(1) @Max(200) int limit,
            @RequestParam(defaultValue = "0") @Min(0) @Max(100_000) int offset) {
        RunFilter filter = new RunFilter(blankToNull(template), blankToNull(model), status, blankToNull(q), since, until);
        return runs.listRuns(filter, sort, "desc".equals(order), limit, offset);
    }

    private static String blankToNull(String s) {
        return s == null || s.isEmpty() ? null : s;
    }

    @Tag(name = "runs")
    @Operation(summary = "Compare 2–8 runs (no ranking)")
    @PostMapping("/runs/compare")
    public ComparisonResponse compare(@Valid @RequestBody ComparisonRequest body) {
        return comparison.compare(body.runIds());
    }

    @Tag(name = "runs")
    @Operation(summary = "Run metadata and configuration")
    @GetMapping("/runs/{runId}")
    public RunDetail getRun(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return runs.detail(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "Validated ExperimentConfig (config.yaml)")
    @GetMapping("/runs/{runId}/config")
    public ConfigResponse config(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return runs.config(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "Training/validation loss (metrics.jsonl)")
    @GetMapping("/runs/{runId}/loss")
    public LossResponse loss(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return runs.loss(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "benchmark.json + physics_report.json")
    @GetMapping("/runs/{runId}/metrics")
    public MetricsResponse metrics(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return metrics.metrics(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "Physics validation report")
    @GetMapping("/runs/{runId}/physics")
    public PhysicsResponse physics(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return metrics.physics(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "Accuracy, figures of merit, latency")
    @GetMapping("/runs/{runId}/benchmark")
    public BenchmarkResponse benchmark(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return metrics.benchmark(runId);
    }

    @Tag(name = "runs")
    @Operation(summary = "Verilog-A export and SPICE reports")
    @GetMapping("/runs/{runId}/simulation")
    public SimulationResponse simulation(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return metrics.simulation(runId);
    }

    @Tag(name = "replay")
    @Operation(summary = "Recorded events of a completed run (no agent, no GPU)")
    @GetMapping("/runs/{runId}/replay")
    public ReplayResponse replay(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId) {
        return replay.replay(runId);
    }

    // ------------------------------------------------------------------ artifacts
    @Tag(name = "artifacts")
    @Operation(summary = "Artifact manifest and completeness")
    @GetMapping("/runs/{runId}/artifacts")
    public ArtifactManifest artifacts(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) @Size(max = 128) String runId,
                                      @RequestParam(defaultValue = "false") boolean hashes) {
        return store.manifest(runId, hashes);
    }

    @Tag(name = "artifacts")
    @Operation(summary = "CSV artifact as a JSON table")
    @GetMapping("/runs/{runId}/table/{*path}")
    public TableResponse table(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId, @PathVariable String path,
                               @RequestParam(name = "max_rows", defaultValue = "20000") @Min(1) @Max(50_000) int maxRows) {
        RunStore.CsvTable t = store.readCsv(runId, stripSlash(path), maxRows);
        return new TableResponse(runId, t.provenance().artifact(), t.columns(), t.rows(), t.truncated(), t.provenance());
    }

    @Tag(name = "artifacts")
    @Operation(summary = "Download one artifact (read-only, allowlisted types)")
    @GetMapping("/runs/{runId}/artifacts/{*path}")
    public ResponseEntity<InputStreamResource> download(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId,
                                                        @PathVariable String path) throws java.io.IOException {
        RunStore.ResolvedArtifact artifact = store.resolveArtifact(runId, stripSlash(path));
        String filename = artifact.relative().substring(artifact.relative().lastIndexOf('/') + 1);
        String disposition = INLINE_TYPES.contains(artifact.mediaType()) ? "inline" : "attachment";
        InputStream in = store.openArtifact(artifact);
        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition + "; filename*=UTF-8''" + URLEncoder.encode(filename, StandardCharsets.UTF_8).replace("+", "%20"))
                .header("Content-Security-Policy", "default-src 'none'; sandbox")
                .contentLength(artifact.sizeBytes())
                .contentType(MediaType.parseMediaType(artifact.mediaType()))
                .body(new InputStreamResource(in));
    }

    private static String stripSlash(String path) {
        return path != null && path.startsWith("/") ? path.substring(1) : path;
    }

    // ------------------------------------------------------------------ templates
    @Tag(name = "templates")
    @Operation(summary = "List device templates")
    @GetMapping("/templates")
    public List<TemplateSummary> templates() {
        return templates.list();
    }

    @Tag(name = "templates")
    @Operation(summary = "Template definition and card")
    @GetMapping("/templates/{templateId}")
    public TemplateDetail template(@PathVariable @Pattern(regexp = Dto.TEMPLATE_ID_PATTERN) String templateId) {
        return templates.get(templateId);
    }

    // ------------------------------------------------------------------ jobs
    private String requester(HttpServletRequest request) {
        if (properties.apiToken() != null) {
            String user = request.getHeader("X-CompactAI-User");
            if (user != null) {
                String u = user.strip().toLowerCase();
                if (u.matches("^[a-z]{2,8}$")) return u;
            }
        }
        return properties.localUser();
    }

    private static void requireLocalJobControl(HttpServletRequest request) {
        if (SecurityConfig.caller(request).remote()) {
            throw ApiProblem.forbidden("GPU job control is available only on the lab computer, not through the public site.");
        }
    }

    @Tag(name = "jobs")
    @Operation(summary = "CompactAI jobs from the Gateway ledger")
    @GetMapping("/jobs")
    public Page<JobSummary> listJobs(@RequestParam(required = false) RunStatus state,
                                     @RequestParam(name = "run_id", required = false) @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId,
                                     @RequestParam(defaultValue = "false") boolean active,
                                     @RequestParam(defaultValue = "50") @Min(1) @Max(200) int limit,
                                     @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return jobs.listJobs(state, runId, active, limit, offset);
    }

    @Tag(name = "jobs")
    @Operation(summary = "Remaining GPU budget (from the Gateway only)")
    @GetMapping("/jobs/budget")
    public BudgetStatus budget() {
        return jobs.budget();
    }

    @Tag(name = "jobs")
    @Operation(summary = "Job status, progress and log tail")
    @GetMapping("/jobs/{jobId}")
    public JobDetail job(@PathVariable @Pattern(regexp = Dto.JOB_ID_PATTERN) String jobId, HttpServletRequest request) {
        return jobs.getJob(jobId, requester(request));
    }

    @Tag(name = "runs")
    @Operation(summary = "Cancel the run's active job through the approved Job Gateway",
            description = "Allowed only for active CompactAI jobs recorded in jobs.db and owned by the requester, and only from the lab computer. Never runs scancel directly.")
    @PostMapping("/runs/{runId}/cancel")
    public CancelResponse cancel(@PathVariable @Pattern(regexp = Dto.RUN_ID_PATTERN) String runId, @Valid @RequestBody CancelRequest body,
                                 HttpServletRequest request) {
        requireLocalJobControl(request);
        return jobs.cancelRun(runId, body, requester(request));
    }

    // ------------------------------------------------------------------ chat (agent contract)
    @Tag(name = "chat")
    @Operation(summary = "Ask the CompactAI agent",
            description = "Answer, tool trace, related run/job ids, deterministic result cards and a number-grounding report. "
                    + "503 agent_unavailable when no live agent is connected; status pending when the file bridge has not answered yet.")
    @PostMapping("/chat")
    public ChatResponse chat(@Valid @RequestBody ChatRequest body) {
        return chat.chat(body);
    }

    @Tag(name = "chat")
    @Operation(summary = "Poll a pending chat request")
    @GetMapping("/chat/{requestId}")
    public ChatResponse chatStatus(@PathVariable @Pattern(regexp = "^req-[A-Za-z0-9_\\-]{8,72}$") String requestId) {
        return chat.poll(requestId);
    }

    // ------------------------------------------------------------------ structured experiments
    @Tag(name = "experiments")
    @Operation(summary = "Validate an ExperimentConfig (shared Python schema through the bridge)")
    @PostMapping("/experiments/validate")
    @SuppressWarnings("unchecked")
    public ExperimentValidateResponse validate(@Valid @RequestBody ExperimentValidateRequest body) {
        PythonBridge.Reply reply;
        try {
            reply = bridge.post("/internal/experiments/validate", Map.of("config", body.config()));
        } catch (PythonBridge.Unreachable e) {
            throw ApiProblem.dependencyUnavailable("Experiment validation needs the Python scientific bridge, which is not running.");
        }
        if (!reply.ok()) throw ApiProblem.dependencyUnavailable("Experiment validation is not available right now.");
        Map<String, Object> r = reply.body();
        boolean valid = Boolean.TRUE.equals(r.get("valid"));
        List<String> errors = r.get("errors") instanceof List<?> l ? l.stream().limit(20).map(String::valueOf).toList() : List.of();
        Map<String, Object> normalized = r.get("normalized_config") instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
        String source = "shared".equals(r.get("schema_source")) ? "shared" : "compat";
        String token = null;
        if (valid && gateway.isAvailable()) {
            Map<String, Object> result = gateway.validate(normalized == null ? Map.of() : normalized);
            if (result != null) {
                valid = Boolean.TRUE.equals(result.get("valid"));
                errors = result.get("errors") instanceof List<?> l ? l.stream().limit(20).map(String::valueOf).toList() : List.of();
                if (result.get("normalized_config") instanceof Map<?, ?> m) normalized = (Map<String, Object>) m;
                token = valid && result.get("validation_token") instanceof String t ? t : null;
            }
        }
        return new ExperimentValidateResponse(valid, errors, normalized, token, source);
    }

    @Tag(name = "experiments")
    @Operation(summary = "Submit a validated experiment (lab computer only, explicit GPU confirmation)")
    @PostMapping("/experiments/submit")
    public ExperimentSubmitResponse submit(@Valid @RequestBody ExperimentSubmitRequest body, HttpServletRequest request) {
        requireLocalJobControl(request);
        if (!body.confirmGpuSubmission()) {
            throw ApiProblem.invalidInput("GPU submission requires explicit confirmation (confirm_gpu_submission=true).");
        }
        if (!gateway.isAvailable()) throw ApiProblem.gatewayUnavailable();
        Map<String, Object> record = gateway.submit(body.normalizedConfig(), body.validationToken(), requester(request));
        Object runId = record.get("run_id");
        return new ExperimentSubmitResponse(String.valueOf(record.get("job_id")),
                runId != null && !"".equals(runId) ? String.valueOf(runId) : null, "Submitted through the Job Gateway.");
    }
}
