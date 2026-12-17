package com.compactai.research.integration;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.compactai.research.model.Dto.BudgetStatus;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;

/**
 * Ruslan's Job Gateway ({@code slurm/gateway.py}). This service never runs {@code sbatch},
 * {@code scancel} or {@code squeue} itself; mutations are delegated to the approved Gateway, which
 * applies its own allowlist, budget and ownership checks.
 */
public interface GatewayAdapter {

    String mode();

    boolean isAvailable();

    boolean cancel(String jobId, String requester, String reason);

    BudgetStatus budget();

    List<String> logTail(String jobId, int lines);

    Map<String, Object> submit(Map<String, Object> normalizedConfig, String validationToken, String requester);

    /** Ruslan's {@code validate_experiment_config} result, or null when not available. */
    Map<String, Object> validate(Map<String, Object> config);

    /** Used when no approved Gateway is configured: every mutation is refused. */
    final class Disabled implements GatewayAdapter {
        @Override public String mode() { return "disabled"; }
        @Override public boolean isAvailable() { return false; }
        @Override public boolean cancel(String jobId, String requester, String reason) { throw ApiProblem.gatewayUnavailable(); }
        @Override public BudgetStatus budget() {
            return BudgetStatus.unavailable(null, "GPU budget is reported only by the Job Gateway, which is not connected.");
        }
        @Override public List<String> logTail(String jobId, int lines) { return null; }
        @Override public Map<String, Object> submit(Map<String, Object> c, String t, String r) { throw ApiProblem.gatewayUnavailable(); }
        @Override public Map<String, Object> validate(Map<String, Object> config) { return null; }
    }

    /** {@code GATEWAY_MODE=direct}: the in-process Python gateway, reached through the bridge. */
    final class Bridged implements GatewayAdapter {
        private final PythonBridge bridge;

        public Bridged(PythonBridge bridge) {
            this.bridge = bridge;
        }

        @Override public String mode() { return "direct"; }

        @Override public boolean isAvailable() { return bridge.capability("gateway"); }

        private Map<String, Object> mutate(String path, Map<String, Object> body) {
            if (!isAvailable()) throw ApiProblem.gatewayUnavailable();
            PythonBridge.Reply reply;
            try {
                reply = bridge.post(path, body);
            } catch (PythonBridge.Unreachable e) {
                throw ApiProblem.gatewayUnavailable();
            }
            if (reply.status() == 409 || reply.status() == 403) {
                Object msg = reply.body() == null ? null : reply.body().get("message");
                throw ApiProblem.gatewayRejected(msg instanceof String s ? Values.str(s, 500) : "The Job Gateway refused the operation.");
            }
            if (!reply.ok()) throw ApiProblem.gatewayUnavailable();
            return reply.body();
        }

        @Override
        public boolean cancel(String jobId, String requester, String reason) {
            Map<String, Object> body = mutate("/internal/gateway/cancel", Map.of("job_id", jobId, "requester", requester, "reason", reason));
            Object cancelled = body.get("cancelled");
            return !(cancelled instanceof Boolean b) || b;
        }

        @Override
        public BudgetStatus budget() {
            if (!isAvailable()) return new Disabled().budget();
            try {
                PythonBridge.Reply reply = bridge.get("/internal/gateway/budget");
                if (!reply.ok()) return BudgetStatus.unavailable("slurm.gateway", "Budget query failed.");
                Map<String, Object> b = reply.body();
                return new BudgetStatus(Boolean.TRUE.equals(b.get("available")), Values.finiteOrNull(b.get("remaining_minutes")),
                        Values.finiteOrNull(b.get("used_minutes")), Values.smallInt(b.get("open_jobs")),
                        Values.smallInt(b.get("max_open_jobs")), Values.str(b.get("source")), Values.str(b.get("message"), 500));
            } catch (PythonBridge.Unreachable e) {
                return BudgetStatus.unavailable("slurm.gateway", "Job Gateway bridge is not reachable.");
            }
        }

        @Override
        public List<String> logTail(String jobId, int lines) {
            if (!isAvailable()) return null;
            try {
                PythonBridge.Reply reply = bridge.get("/internal/gateway/log-tail/" + jobId + "?n_lines=" + Math.min(lines, 50));
                if (!reply.ok() || !(reply.body().get("lines") instanceof List<?> raw)) return null;
                return raw.stream().limit(50).map(l -> Values.str(l, 500)).filter(java.util.Objects::nonNull).toList();
            } catch (PythonBridge.Unreachable e) {
                return null;
            }
        }

        @Override
        @SuppressWarnings("unchecked")
        public Map<String, Object> submit(Map<String, Object> normalizedConfig, String validationToken, String requester) {
            Map<String, Object> body = new HashMap<>();
            body.put("normalized_config", normalizedConfig);
            body.put("validation_token", validationToken);
            body.put("requester", requester);
            Map<String, Object> record = mutate("/internal/gateway/submit", body);
            if (record.get("record") instanceof Map<?, ?> inner) record = (Map<String, Object>) inner;
            if (!record.containsKey("job_id")) throw ApiProblem.gatewayRejected("The Job Gateway returned no job id.");
            return record;
        }

        @Override
        @SuppressWarnings("unchecked")
        public Map<String, Object> validate(Map<String, Object> config) {
            try {
                PythonBridge.Reply reply = bridge.post("/internal/gateway/validate", Map.of("config", config));
                if (!reply.ok() || !(reply.body().get("result") instanceof Map<?, ?> result)) return null;
                return (Map<String, Object>) result;
            } catch (PythonBridge.Unreachable e) {
                return null;
            }
        }
    }
}
