package com.compactai.research.service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import com.compactai.research.integration.GatewayAdapter;
import com.compactai.research.integration.JobsDbReader;
import com.compactai.research.model.Dto.BudgetStatus;
import com.compactai.research.model.Dto.CancelRequest;
import com.compactai.research.model.Dto.CancelResponse;
import com.compactai.research.model.Dto.JobDetail;
import com.compactai.research.model.Dto.JobSummary;
import com.compactai.research.model.Dto.LossPoint;
import com.compactai.research.model.Dto.LossResponse;
import com.compactai.research.model.Dto.Page;
import com.compactai.research.model.Dto.TrainingProgress;
import com.compactai.research.model.RunStatus;
import com.compactai.research.storage.Redactor;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;

/** Job status, progress and authorised cancellation (via the approved Gateway only). */
public class JobService {

    /** squeue reasons (PDF §10.8) with plain-language explanations. */
    static final Map<String, String> REASONS = new LinkedHashMap<>();
    static {
        REASONS.put("resources", "All GPU slices are busy. The job will start when one frees up.");
        REASONS.put("priority", "Other jobs are ahead in the fair-share queue.");
        REASONS.put("assocgrpgres", "The team's slice of this type is already in use (one fast and one debug slice per team).");
        REASONS.put("minutes", "The remaining GPU budget does not cover the requested --time. Reduce --time or check the ledger.");
        REASONS.put("qos", "The team has reached the submitted-job limit (8 per team).");
    }
    private static final Set<String> GATEWAY_PENDING = Set.of("submitted", "inbox", "validated", "accepted", "pending_submit");

    private final JobsDbReader reader;
    private final GatewayAdapter gateway;
    private final RunService runs;

    public JobService(JobsDbReader reader, GatewayAdapter gateway, RunService runs) {
        this.reader = reader;
        this.gateway = gateway;
        this.runs = runs;
    }

    static String explainReason(String reason) {
        if (reason == null) return null;
        String lower = reason.toLowerCase(Locale.ROOT);
        for (var e : REASONS.entrySet()) if (lower.contains(e.getKey())) return e.getValue();
        return null;
    }

    static RunStatus jobState(Object raw, boolean hasSlurmId) {
        String text = raw == null ? "" : String.valueOf(raw).strip().toLowerCase(Locale.ROOT);
        if (GATEWAY_PENDING.contains(text)) return RunStatus.PENDING;
        if (text.equals("pending") && hasSlurmId) return RunStatus.QUEUED; // Slurm PENDING = waiting in the queue
        RunStatus s = RunStatus.normalize(raw instanceof String ? raw : raw == null ? null : String.valueOf(raw));
        return s != null ? s : RunStatus.UNKNOWN;
    }

    private List<Map<String, Object>> rows() {
        try {
            return reader.rows();
        } catch (JobsDbReader.Unavailable e) {
            throw ApiProblem.gatewayUnavailable("Job Gateway unavailable — the jobs ledger (jobs.db) is not reachable.");
        }
    }

    static JobSummary summary(Map<String, Object> row) {
        String jobId = String.valueOf(row.get("job_id"));
        RunStatus state = jobState(row.get("state"), jobId.chars().allMatch(Character::isDigit) && !jobId.isEmpty());
        OffsetDateTime submitted = Values.dateTime(row.get("submitted_at"));
        OffsetDateTime started = Values.dateTime(row.get("started_at"));
        OffsetDateTime ended = Values.dateTime(row.get("ended_at"));
        Double duration = Values.finiteOrNull(row.get("elapsed_s"));
        if (duration == null && started != null) {
            OffsetDateTime end = ended != null ? ended : state == RunStatus.RUNNING ? OffsetDateTime.now(ZoneOffset.UTC) : null;
            if (end != null) duration = Math.max((end.toInstant().toEpochMilli() - started.toInstant().toEpochMilli()) / 1000.0, 0.0);
        }
        Object reasonRaw = row.get("reason");
        String reason = reasonRaw == null || "".equals(reasonRaw) || "None".equals(reasonRaw) ? null : Values.str(reasonRaw, 200);
        return new JobSummary(jobId, truthy(row.get("run_id")) ? String.valueOf(row.get("run_id")) : null, state,
                row.get("state") != null ? String.valueOf(row.get("state")) : null,
                Values.str(row.get("job_name"), 100), Values.str(row.get("owner"), 50), Values.str(row.get("gpu_slice"), 50),
                submitted, started, ended, duration, reason, explainReason(reason), RunStatus.ACTIVE.contains(state));
    }

    private static boolean truthy(Object o) {
        return o != null && !"".equals(o);
    }

    public boolean isAvailable() {
        return reader.isAvailable();
    }

    public Page<JobSummary> listJobs(RunStatus state, String runId, boolean activeOnly, int limit, int offset) {
        List<JobSummary> jobs = new ArrayList<>();
        for (Map<String, Object> r : rows()) {
            JobSummary j = summary(r);
            if (state != null && j.state() != state) continue;
            if (runId != null && !runId.equals(j.runId())) continue;
            if (activeOnly && !j.isActive()) continue;
            jobs.add(j);
        }
        int from = Math.min(offset, jobs.size());
        return new Page<>(List.copyOf(jobs.subList(from, Math.min(from + limit, jobs.size()))), jobs.size(), limit, offset);
    }

    /** Overlays live state on runs; never throws when the ledger is absent. */
    public JobSummary latestJobForRun(String runId) {
        try {
            for (Map<String, Object> row : reader.rows()) {
                if (runId.equals(row.get("run_id"))) return summary(row);
            }
        } catch (JobsDbReader.Unavailable e) {
            return null;
        }
        return null;
    }

    private String cancelBlockReason(JobSummary job, String requester) {
        if (!job.isActive()) return "Job is " + job.state().value() + "; only pending, queued or running jobs can be cancelled.";
        if (!gateway.isAvailable()) return "Cancellation requires the approved Job Gateway, which is not connected.";
        if (!isOwner(job, requester)) return "Only the member who submitted this job may cancel it.";
        return null;
    }

    static boolean isOwner(JobSummary job, String requester) {
        if (job.owner() != null) return job.owner().equalsIgnoreCase(requester);
        if (job.jobName() != null) return job.jobName().toLowerCase(Locale.ROOT).startsWith(requester.toLowerCase(Locale.ROOT) + "-");
        return false; // ownership cannot be established -> deny
    }

    public JobDetail getJob(String jobId, String requester) {
        Map<String, Object> row = rows().stream().filter(r -> jobId.equals(String.valueOf(r.get("job_id")))).findFirst()
                .orElseThrow(() -> ApiProblem.notFound("Job '" + jobId + "' is not recorded in the CompactAI job ledger."));
        JobSummary summary = summary(row);
        Map<String, Object> resources = new LinkedHashMap<>();
        for (String k : List.of("cpus", "mem", "time_limit", "gpu_slice", "template")) {
            if (row.get(k) != null) resources.put(k, row.get(k));
        }
        TrainingProgress progress = null;
        if (summary.runId() != null && runs.store().exists(summary.runId())) {
            LossResponse loss = runs.loss(summary.runId());
            LossPoint last = loss.points().isEmpty() ? null : loss.points().getLast();
            progress = new TrainingProgress(loss.currentEpoch(), loss.totalEpochs(), loss.progress(),
                    last != null ? last.trainLoss() : null, last != null ? last.valLoss() : null);
        }
        List<String> tail = gateway.logTail(jobId, 50);
        String blocked = cancelBlockReason(summary, requester);
        return new JobDetail(summary, resources, progress,
                tail == null || tail.isEmpty() ? null : tail.stream().map(Redactor::text).toList(), blocked == null, blocked);
    }

    /** Cancels the active job of a run through the Gateway (never via scancel directly). */
    public CancelResponse cancelRun(String runId, CancelRequest request, String requester) {
        List<JobSummary> candidates = new ArrayList<>(rows().stream().filter(r -> runId.equals(r.get("run_id"))).map(JobService::summary).toList());
        if (request.jobId() != null) {
            candidates.removeIf(j -> !j.jobId().equals(request.jobId()));
            if (candidates.isEmpty()) throw ApiProblem.invalidInput("That job does not belong to this run.");
        }
        if (candidates.isEmpty()) throw ApiProblem.notFound("No CompactAI job is recorded for run '" + runId + "'.");
        List<JobSummary> active = candidates.stream().filter(JobSummary::isActive).toList();
        if (active.isEmpty()) throw ApiProblem.conflict("This run has no active job to cancel.");
        if (active.size() > 1 && request.jobId() == null) throw ApiProblem.conflict("This run has several active jobs; specify job_id.");
        JobSummary job = active.getFirst();
        String blocked = cancelBlockReason(job, requester);
        if (blocked != null) {
            if (!gateway.isAvailable()) throw ApiProblem.gatewayUnavailable();
            throw ApiProblem.forbidden(blocked);
        }
        boolean cancelled = gateway.cancel(job.jobId(), requester, request.reason());
        return new CancelResponse(runId, job.jobId(), cancelled,
                cancelled ? "Cancellation requested through the Job Gateway." : "The Job Gateway did not cancel the job.");
    }

    public BudgetStatus budget() {
        return gateway.budget();
    }
}
