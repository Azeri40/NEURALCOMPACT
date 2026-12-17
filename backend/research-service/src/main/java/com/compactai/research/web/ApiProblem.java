package com.compactai.research.web;

import java.util.Map;

/**
 * Domain failure with a stable error code and HTTP status (same codes as the former Python API).
 * Messages are written for end users: never filesystem paths, stack traces, tokens or hostnames.
 */
public class ApiProblem extends RuntimeException {

    private final int status;
    private final String code;
    private final transient Map<String, Object> details;

    public ApiProblem(int status, String code, String message) {
        this(status, code, message, Map.of());
    }

    public ApiProblem(int status, String code, String message, Map<String, Object> details) {
        super(message, null, false, false);
        this.status = status;
        this.code = code;
        this.details = details == null ? Map.of() : details;
    }

    public int status() { return status; }
    public String code() { return code; }
    public Map<String, Object> details() { return details; }

    public static final String AGENT_UNAVAILABLE = "Agent unavailable — live integration is not currently connected.";
    public static final String GATEWAY_UNAVAILABLE = "Job Gateway unavailable — job status and cancellation are not connected.";

    public static ApiProblem invalidInput(String message) { return new ApiProblem(422, "invalid_input", message); }
    public static ApiProblem unsafePath(String message) { return new ApiProblem(400, "unsafe_path", message); }
    public static ApiProblem notFound(String message) { return new ApiProblem(404, "not_found", message); }
    public static ApiProblem runNotFound(String runId) { return new ApiProblem(404, "run_not_found", "Run '" + runId + "' was not found."); }
    public static ApiProblem artifactNotFound(String message) { return new ApiProblem(404, "artifact_not_found", message); }
    public static ApiProblem artifactForbidden(String message) { return new ApiProblem(403, "artifact_forbidden", message); }
    public static ApiProblem artifactTooLarge(String message) { return new ApiProblem(413, "artifact_too_large", message); }
    public static ApiProblem corrupt(String message) { return new ApiProblem(422, "artifact_unreadable", message); }
    public static ApiProblem conflict(String message) { return new ApiProblem(409, "conflict", message); }
    public static ApiProblem unauthorized(String message) { return new ApiProblem(401, "unauthorized", message); }
    public static ApiProblem forbidden(String message) { return new ApiProblem(403, "forbidden", message); }
    public static ApiProblem agentUnavailable() { return new ApiProblem(503, "agent_unavailable", AGENT_UNAVAILABLE); }
    public static ApiProblem agentUnavailable(String message) { return new ApiProblem(503, "agent_unavailable", message); }
    public static ApiProblem agentTimeout(String message) { return new ApiProblem(504, "agent_timeout", message); }
    public static ApiProblem agentBadResponse(String message) { return new ApiProblem(502, "agent_bad_response", message); }
    public static ApiProblem gatewayUnavailable() { return new ApiProblem(503, "gateway_unavailable", GATEWAY_UNAVAILABLE); }
    public static ApiProblem gatewayUnavailable(String message) { return new ApiProblem(503, "gateway_unavailable", message); }
    public static ApiProblem gatewayRejected(String message) { return new ApiProblem(409, "gateway_rejected", message); }
    public static ApiProblem dependencyUnavailable(String message) { return new ApiProblem(503, "dependency_unavailable", message); }
    public static ApiProblem tooManyRequests(String message) { return new ApiProblem(429, "rate_limited", message); }
    public static ApiProblem requestTooLarge() { return new ApiProblem(413, "request_too_large", "Request body is too large."); }

    public boolean isCorruptOrTooLarge() {
        return "artifact_unreadable".equals(code) || "artifact_too_large".equals(code);
    }

    public boolean isNotFound() {
        return status == 404;
    }
}
