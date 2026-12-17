package com.compactai.research.model;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonUnwrapped;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * The typed API contract (JSON is snake_case). Mirrors the former Pydantic schemas field for field.
 *
 * <p>Rules for every scientific value: a missing value is {@code null} with an explicit status,
 * never 0; every value read from an artifact carries a {@link Provenance}.
 */
public final class Dto {

    private Dto() {}

    public static final String RUN_ID_PATTERN = "^[A-Za-z0-9_][A-Za-z0-9_.\\-]{0,127}$";
    public static final String TEMPLATE_ID_PATTERN = "^[a-z0-9][a-z0-9_]{0,63}$";
    public static final String JOB_ID_PATTERN = "^[0-9]{1,12}(_[0-9]{1,6})?$";
    public static final String SESSION_ID_PATTERN = "^[A-Za-z0-9_\\-]{1,64}$";
    private static final java.util.regex.Pattern RUN_ID = java.util.regex.Pattern.compile(RUN_ID_PATTERN);
    public static final java.util.regex.Pattern CONTROL_CHARS = java.util.regex.Pattern.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]");

    public static boolean isValidRunId(String value) {
        return value != null && RUN_ID.matcher(value).matches() && !value.contains("..");
    }

    // ------------------------------------------------------------------ provenance and values
    public record Provenance(String runId, String artifact, String sha256, String key, OffsetDateTime recordedAt, boolean fixture) {
        public Provenance withKey(String newKey) {
            return new Provenance(runId, artifact, sha256, newKey, recordedAt, fixture);
        }
    }

    public record MetricValue(String name, String label, Double value, String unit, String status,
                              Double referenceValue, String referenceModel, Double absError, Double relError,
                              Provenance provenance) {
        public static MetricValue missing(String name, String label, String unit) {
            return new MetricValue(name, label, null, unit, "not_available", null, null, null, null, null);
        }

        public static MetricValue notApplicable(String name, String label, String unit) {
            return new MetricValue(name, label, null, unit, "not_applicable", null, null, null, null, null);
        }

        public static MetricValue of(String name, String label, Double value, String unit, Provenance provenance) {
            return new MetricValue(name, label, value, unit, value != null ? "available" : "not_available",
                    null, null, null, null, provenance);
        }
    }

    // ------------------------------------------------------------------ generic
    public record Page<T>(List<T> items, int total, int limit, int offset) {}

    public record ComponentStatus(String status, String detail) {}

    public record HealthResponse(String status, String service, String version, String mode) {}

    public record ReadyResponse(String status, String version, String mode, Map<String, ComponentStatus> components) {}

    public record CapabilitiesResponse(String version, String mode, String agentMode, boolean agentAvailable,
                                       boolean gatewayAvailable, boolean cancellationSupported,
                                       boolean structuredSubmissionSupported, boolean sharedExperimentConfig,
                                       boolean sharedEvaluationSchemas, boolean authRequired, double pollIntervalS,
                                       String backend, String fiziProvider, boolean fiziAvailable) {}

    // ------------------------------------------------------------------ runs and artifacts
    public record ArtifactInfo(String path, String kind, String mediaType, long sizeBytes, OffsetDateTime modifiedAt,
                               String sha256, boolean downloadable) {
        public ArtifactInfo withSha256(String hash) {
            return new ArtifactInfo(path, kind, mediaType, sizeBytes, modifiedAt, hash, downloadable);
        }
    }

    public record ArtifactManifest(String runId, List<ArtifactInfo> artifacts, Map<String, Boolean> expectedPresent,
                                   List<String> missing, boolean complete, OffsetDateTime generatedAt) {}

    public record RunSummary(String runId, String template, String model, RunStatus status, String statusSource,
                             OffsetDateTime createdAt, OffsetDateTime startedAt, OffsetDateTime endedAt,
                             Double durationS, Long seed, String slurmJobId, String owner, String datasetHash,
                             String gitSha, Map<String, Boolean> availability, boolean isFixture) {
        public RunSummary withJobState(RunStatus state, String jobId) {
            return new RunSummary(runId, template, model, state, "jobs.db", createdAt, startedAt, endedAt, durationS,
                    seed, slurmJobId != null ? slurmJobId : jobId, owner, datasetHash, gitSha, availability, isFixture);
        }
    }

    public record RunDetail(@JsonUnwrapped RunSummary summary, Map<String, Object> meta, String metaError,
                            Map<String, Object> config, String configError, int artifactCount, boolean notesAvailable) {}

    public record ConfigResponse(String runId, boolean available, Map<String, Object> config, String error, Provenance provenance) {}

    public record LossPoint(int epoch, Double trainLoss, Double valLoss, Double lr, Double timeS) {}

    public record LossResponse(String runId, boolean available, List<LossPoint> points, Integer currentEpoch,
                               Integer totalEpochs, Double progress, boolean truncated, int skippedLines,
                               Provenance provenance) {}

    public record PhysicsCheckRow(String name, String label, Double value, Double tolerance, String unit, String status,
                                  String explanation, Provenance provenance) {}

    public record PhysicsResponse(String runId, boolean available, String overallStatus, List<PhysicsCheckRow> checks,
                                  Provenance provenance, String error) {
        public static PhysicsResponse unavailable(String runId, String error) {
            return new PhysicsResponse(runId, false, "not_available", List.of(), null, error);
        }
    }

    public record BenchmarkResponse(String runId, boolean available, String deviceFamily, String referenceModel,
                                    String datasetHash, String evalProtocol, List<MetricValue> accuracy,
                                    List<MetricValue> figuresOfMerit, List<MetricValue> performance,
                                    Provenance provenance, String error) {
        public static BenchmarkResponse unavailable(String runId, String error) {
            return new BenchmarkResponse(runId, false, null, null, null, null, List.of(), List.of(), List.of(), null, error);
        }
    }

    public record SpiceRow(String circuit, String model, Double convergenceRate, Double medianRuntimeS, Double iqrRuntimeS,
                           Double newtonIterations, Integer nRepeats, Integer nScenarios, Provenance provenance) {}

    public record SimulationResponse(String runId, boolean exportAvailable, List<MetricValue> export,
                                     Map<String, Object> exportDetails, Provenance exportProvenance,
                                     boolean spiceAvailable, List<SpiceRow> spiceRows, Provenance spiceProvenance,
                                     @com.fasterxml.jackson.annotation.JsonProperty("verilog_a_path") String verilogAPath, List<String> curveArtifacts, List<String> errors) {}

    public record MetricsResponse(String runId, BenchmarkResponse benchmark, PhysicsResponse physics) {}

    public record TableResponse(String runId, String artifact, List<String> columns, List<List<Object>> rows,
                                boolean truncated, Provenance provenance) {}

    // ------------------------------------------------------------------ templates
    public record TemplateSummary(String templateId, String device, String name, String status, String description,
                                  List<String> inputs, List<String> outputs, List<String> constraints,
                                  List<String> supportedModels, boolean hasCard, String error) {}

    public record TemplateDetail(@JsonUnwrapped TemplateSummary summary, Object dataSource, Object sweep,
                                 List<String> figuresOfMerit, List<String> capabilities, Map<String, Object> raw,
                                 String cardMarkdown) {
        public static TemplateDetail invalid(String id, String error, boolean hasCard) {
            return new TemplateDetail(new TemplateSummary(id, null, null, "invalid", null, List.of(), List.of(), List.of(),
                    List.of(), hasCard, error), null, null, List.of(), List.of(), Map.of(), null);
        }
    }

    // ------------------------------------------------------------------ jobs
    public record JobSummary(String jobId, String runId, RunStatus state, String rawState, String jobName, String owner,
                             String gpuSlice, OffsetDateTime submittedAt, OffsetDateTime startedAt,
                             OffsetDateTime endedAt, Double durationS, String reason, String reasonExplanation,
                             boolean isActive) {}

    public record TrainingProgress(Integer currentEpoch, Integer totalEpochs, Double fraction, Double lastTrainLoss,
                                   Double lastValLoss) {}

    public record JobDetail(@JsonUnwrapped JobSummary summary, Map<String, Object> requestedResources,
                            TrainingProgress progress, List<String> logTail, boolean cancellable,
                            String cancelBlockedReason) {}

    public record BudgetStatus(boolean available, Double remainingMinutes, Double usedMinutes, Integer openJobs,
                               Integer maxOpenJobs, String source, String message) {
        public static BudgetStatus unavailable(String source, String message) {
            return new BudgetStatus(false, null, null, null, null, source, message);
        }
    }

    public record CancelRequest(
            @NotBlank @Size(min = 3, max = 200) String reason,
            @Pattern(regexp = JOB_ID_PATTERN) String jobId) {
        public CancelRequest {
            reason = reason == null ? null : reason.strip();
            if (reason != null && CONTROL_CHARS.matcher(reason).find()) {
                throw new IllegalArgumentException("reason contains control characters");
            }
        }
    }

    public record CancelResponse(String runId, String jobId, boolean cancelled, String message) {}

    // ------------------------------------------------------------------ chat / agent
    public record ChatMessage(@NotNull @Pattern(regexp = "^(user|assistant)$") String role,
                              @NotNull @Size(max = 8000) String content) {}

    public record ChatRequest(
            @NotBlank @Size(min = 1, max = 4000) String question,
            @Pattern(regexp = SESSION_ID_PATTERN) String sessionId,
            @Valid @Size(max = 20) List<ChatMessage> history,
            @Pattern(regexp = "^[A-Za-z0-9_\\-]{8,64}$") String clientRequestId) {
        public ChatRequest {
            question = question == null ? null : question.strip();
            if (question != null && CONTROL_CHARS.matcher(question).find()) {
                throw new IllegalArgumentException("question contains control characters");
            }
            sessionId = sessionId == null ? "default" : sessionId;
            history = history == null ? List.of() : history;
        }
    }

    public record ToolTraceItem(int step, String tool, Map<String, Object> arguments, String status, String outputSummary,
                                Object observation, List<String> runIds, List<String> jobIds,
                                OffsetDateTime startedAt, Double durationMs, String error) {}

    public record SourceRef(String runId, String artifact, String label) {}

    /** Deterministic result card rendered from run artifacts, never from LLM text. */
    public record ResultCard(String runId, String title, RunStatus status, boolean isFixture, List<MetricValue> metrics,
                             String physicsOverall) {}

    public record GroundingReport(int numbersInAnswer, List<String> grounded, List<String> ungrounded,
                                  List<String> agentReportedCheck) {
        public static GroundingReport empty() {
            return new GroundingReport(0, List.of(), List.of(), null);
        }

        public GroundingReport withAgentCheck(List<String> check) {
            return new GroundingReport(numbersInAnswer, grounded, ungrounded, check);
        }
    }

    public record ChatResponse(String requestId, String sessionId, String status, String answer, String answerTrust,
                               List<ToolTraceItem> toolTrace, List<String> runIds, List<String> jobIds,
                               List<SourceRef> sources, List<ResultCard> resultCards, GroundingReport grounding,
                               String agentMode, boolean developmentFixture, String error, OffsetDateTime createdAt) {}

    // ------------------------------------------------------------------ comparison
    public record ComparisonRequest(@NotNull @Size(min = 2, max = 8) List<@NotNull @Pattern(regexp = RUN_ID_PATTERN) String> runIds) {
        public ComparisonRequest {
            if (runIds != null && runIds.stream().distinct().count() != runIds.size()) {
                throw new IllegalArgumentException("run_ids must be unique");
            }
            if (runIds != null && runIds.stream().anyMatch(r -> r != null && r.contains(".."))) {
                throw new IllegalArgumentException("run_id must not contain '..'");
            }
        }
    }

    public record ComparisonRow(String metric, String label, String unit, String group, Map<String, MetricValue> values) {}

    public record ComparisonResponse(List<RunSummary> runs, List<ComparisonRow> rows, boolean comparable, List<String> warnings) {}

    // ------------------------------------------------------------------ replay
    public record ReplayEvent(int index, String kind, String title, OffsetDateTime timestamp, Map<String, Object> payload,
                              String sourceArtifact) {}

    public record ReplayResponse(String label, String runId, RunSummary run, OffsetDateTime originalStartedAt,
                                 OffsetDateTime originalEndedAt, boolean toolTraceAvailable,
                                 boolean trainingLogAvailable, List<ReplayEvent> events, List<String> notices) {}

    // ------------------------------------------------------------------ structured experiment submission
    public record ExperimentValidateRequest(@NotNull Map<String, Object> config) {}

    public record ExperimentValidateResponse(boolean valid, List<String> errors, Map<String, Object> normalizedConfig,
                                             String validationToken, String schemaSource) {}

    public record ExperimentSubmitRequest(@NotNull Map<String, Object> normalizedConfig,
                                          @NotNull @Pattern(regexp = "^val-[0-9a-f]{16}$") String validationToken,
                                          boolean confirmGpuSubmission) {}

    public record ExperimentSubmitResponse(String jobId, String runId, String message) {}
}
