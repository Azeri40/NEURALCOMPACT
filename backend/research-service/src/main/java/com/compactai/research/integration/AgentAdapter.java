package com.compactai.research.integration;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;
import java.util.regex.Pattern;

import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.ChatRequest;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.ToolTraceItem;
import com.compactai.research.model.RunStatus;
import com.compactai.research.storage.Redactor;
import com.compactai.research.storage.RunStore;
import com.compactai.research.storage.Values;
import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Adapters to Ruslan's LLM agent (PDF §8.5, §13.4, §13.5). Modes:
 * <ul>
 *   <li>{@code direct} – {@code agent.loop.run_agent} in the Python bridge (Python stays Python);</li>
 *   <li>{@code http} – POST to a private agent service ({@code AGENT_BASE_URL});</li>
 *   <li>{@code file} – Variant B file bridge: {@code agent/inbox/<id>.json} → worker → {@code agent/outbox/<id>.json};</li>
 *   <li>{@code dev} – development-only adapter; every reply is labelled as a fixture;</li>
 *   <li>{@code disabled} – default; chat returns "Agent unavailable".</li>
 * </ul>
 * A failing real agent never falls back to a fake successful reply.
 */
public interface AgentAdapter {

    String mode();

    boolean isAvailable();

    Reply ask(String requestId, ChatRequest request);

    /** A finished reply, or null while pending. */
    Reply poll(String requestId);

    default boolean keepsPendingRequests() { return false; }

    default boolean hasRequest(String requestId) { return false; }

    record Reply(String requestId, String sessionId, String status, String answer, List<ToolTraceItem> toolTrace,
                 List<String> runIds, List<String> jobIds, List<Map<String, Object>> sources,
                 List<String> agentUngrounded, String error, boolean developmentFixture) {
        static Reply pending(String requestId, String sessionId) {
            return new Reply(requestId, sessionId, "pending", null, List.of(), List.of(), List.of(), List.of(), null, null, false);
        }
    }

    int MAX_OBSERVATION_CHARS = 20_000;
    int MAX_TRACE_ITEMS = 50;
    int MAX_REPLY_BYTES = 2 * 1024 * 1024;
    Pattern REQUEST_ID = Pattern.compile("^[A-Za-z0-9_\\-]{8,80}$");
    Pattern JOB_ID = Pattern.compile(Dto.JOB_ID_PATTERN);

    // ------------------------------------------------------------------ normalisation
    final class Normalizer {
        private final ObjectMapper mapper;

        public Normalizer(ObjectMapper mapper) {
            this.mapper = mapper;
        }

        static void collectIds(Object value, TreeSet<String> runIds, TreeSet<String> jobIds, int depth) {
            if (depth > 8) return;
            if (value instanceof Map<?, ?> map) {
                for (Map.Entry<?, ?> e : map.entrySet()) {
                    String key = String.valueOf(e.getKey());
                    Object item = e.getValue();
                    List<?> items = item instanceof List<?> l ? l : java.util.Collections.singletonList(item);
                    if (key.equals("run_id") || key.equals("run_ids")) {
                        for (Object r : items) if (r instanceof String s && Dto.isValidRunId(s)) runIds.add(s);
                    } else if (key.equals("job_id") || key.equals("job_ids")) {
                        for (Object j : items) if (j != null && JOB_ID.matcher(String.valueOf(j)).matches()) jobIds.add(String.valueOf(j));
                    } else {
                        collectIds(item, runIds, jobIds, depth + 1);
                    }
                }
            } else if (value instanceof List<?> list) {
                for (Object item : list.subList(0, Math.min(500, list.size()))) collectIds(item, runIds, jobIds, depth + 1);
            }
        }

        /** Keep observations structured but cap their serialised size. */
        Object bounded(Object value) {
            String text;
            try {
                text = mapper.writeValueAsString(value);
            } catch (JsonProcessingException e) {
                String s = String.valueOf(value);
                return Redactor.text(s.length() > MAX_OBSERVATION_CHARS ? s.substring(0, MAX_OBSERVATION_CHARS) : s);
            }
            if (text.length() <= MAX_OBSERVATION_CHARS) return Redactor.obj(value);
            return Map.of("truncated", true, "preview", Redactor.text(text.substring(0, MAX_OBSERVATION_CHARS)));
        }

        @SuppressWarnings("unchecked")
        ToolTraceItem traceItem(int index, Object raw) {
            if (!(raw instanceof Map)) throw ApiProblem.agentBadResponse("The agent returned an unsupported result type.");
            Map<String, Object> item = (Map<String, Object>) raw;
            Object toolRaw = firstTruthy(item, "tool", "name", "tool_name");
            String tool = Values.str(toolRaw == null ? "unknown" : toolRaw, 64);
            Object args = item.containsKey("arguments") ? item.get("arguments") : item.containsKey("args") ? item.get("args") : item.getOrDefault("input", Map.of());
            if (args instanceof String s) {
                try {
                    args = mapper.readValue(s, Object.class);
                } catch (JsonProcessingException e) {
                    args = Map.of("raw", s.length() > 2000 ? s.substring(0, 2000) : s);
                }
            }
            if (!(args instanceof Map)) args = Map.of("value", args == null ? "" : args);
            Object observation = item.containsKey("observation") ? item.get("observation") : item.containsKey("output") ? item.get("output") : item.get("result");
            TreeSet<String> runIds = new TreeSet<>();
            TreeSet<String> jobIds = new TreeSet<>();
            collectIds(observation, runIds, jobIds, 0);
            collectIds(args, runIds, jobIds, 0);
            Object statusRaw = item.get("status");
            String status = (statusRaw != null && !"".equals(statusRaw) ? String.valueOf(statusRaw) : item.get("error") != null ? "error" : "ok").toLowerCase();
            if (!List.of("ok", "error", "rejected").contains(status)) status = "unknown";
            Object started = item.get("started_at") != null ? item.get("started_at") : item.get("timestamp");
            Object summary = firstTruthy(item, "output_summary", "summary");
            String stepText = String.valueOf(item.getOrDefault("step", ""));
            int step = stepText.matches("\\d{1,6}") ? Integer.parseInt(stepText) : index + 1;
            Double duration = item.get("duration_ms") instanceof Number n ? n.doubleValue() : null;
            String error = item.get("error") != null && !"".equals(item.get("error")) ? Values.str(Redactor.text(String.valueOf(item.get("error"))), 1000) : null;
            return new ToolTraceItem(step, tool.replaceAll("[^A-Za-z0-9_]", "_"), Redactor.map((Map<String, Object>) args), status,
                    summary != null ? Values.str(Redactor.text(String.valueOf(summary)), 1000) : null, bounded(observation),
                    List.copyOf(runIds), List.copyOf(jobIds), Values.dateTime(started), duration, error);
        }

        private static Object firstTruthy(Map<String, Object> m, String... keys) {
            for (String k : keys) {
                Object v = m.get(k);
                if (v != null && !"".equals(v)) return v;
            }
            return null;
        }

        /** Validates and normalises an agent result (a JSON object). */
        @SuppressWarnings("unchecked")
        public Reply normalize(Object raw, String requestId, String sessionId) {
            if (!(raw instanceof Map)) throw ApiProblem.agentBadResponse("The agent returned an unsupported result type.");
            Map<String, Object> data = (Map<String, Object>) raw;
            Object answerRaw = data.containsKey("answer") ? data.get("answer") : data.containsKey("final_answer") ? data.get("final_answer") : data.get("text");
            if (answerRaw != null && !(answerRaw instanceof String)) throw ApiProblem.agentBadResponse("The agent's answer is not text.");
            String answer = (String) answerRaw;
            Object traceRaw = data.containsKey("tool_trace") ? data.get("tool_trace") : data.containsKey("trace") ? data.get("trace") : data.getOrDefault("steps", List.of());
            if (!(traceRaw instanceof List<?> traceList)) throw ApiProblem.agentBadResponse("The agent's tool trace is not a list.");
            Object error = data.get("error");
            boolean hasError = error != null && !"".equals(error) && !Boolean.FALSE.equals(error);
            if (answer == null && traceList.isEmpty() && !hasError) throw ApiProblem.agentBadResponse("The agent returned neither an answer nor a tool trace.");
            List<ToolTraceItem> trace = new ArrayList<>();
            for (int i = 0; i < Math.min(traceList.size(), MAX_TRACE_ITEMS); i++) trace.add(traceItem(i, traceList.get(i)));

            TreeSet<String> runIds = new TreeSet<>();
            TreeSet<String> jobIds = new TreeSet<>();
            for (ToolTraceItem t : trace) {
                runIds.addAll(t.runIds());
                jobIds.addAll(t.jobIds());
            }
            Map<String, Object> ids = new LinkedHashMap<>();
            ids.put("run_ids", data.getOrDefault("run_ids", List.of()));
            ids.put("job_ids", data.getOrDefault("job_ids", List.of()));
            collectIds(ids, runIds, jobIds, 0);

            List<Map<String, Object>> sources = new ArrayList<>();
            Object srcRaw = data.containsKey("sources") ? data.get("sources") : data.get("citations");
            if (srcRaw instanceof List<?> srcList) {
                for (Object src : srcList) {
                    if (src instanceof Map<?, ?> m && m.get("run_id") instanceof String rid && Dto.isValidRunId(rid)) {
                        Map<String, Object> ref = new LinkedHashMap<>();
                        ref.put("run_id", rid);
                        ref.put("artifact", m.get("artifact") instanceof String a ? a : null);
                        ref.put("label", m.get("label") instanceof String l ? l : null);
                        sources.add(ref);
                        runIds.add(rid);
                    } else if (src instanceof String s && Dto.isValidRunId(s)) {
                        Map<String, Object> ref = new LinkedHashMap<>();
                        ref.put("run_id", s);
                        sources.add(ref);
                        runIds.add(s);
                    }
                }
            }
            Object ungrounded = data.containsKey("ungrounded_numbers") ? data.get("ungrounded_numbers") : data.get("grounding_issues");
            return new Reply(requestId, sessionId, hasError && answer == null ? "error" : "completed",
                    answer != null && !answer.isEmpty() ? Redactor.text(answer) : null, trace, List.copyOf(runIds), List.copyOf(jobIds),
                    sources, ungrounded instanceof List<?> l ? l.stream().map(String::valueOf).toList() : null,
                    hasError ? Values.str(Redactor.text(String.valueOf(error)), 1000) : null, false);
        }
    }

    static Map<String, Object> payload(String requestId, ChatRequest request) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("request_id", requestId);
        payload.put("question", request.question());
        payload.put("session_id", request.sessionId());
        payload.put("history", request.history().stream().map(m -> Map.of("role", m.role(), "content", m.content())).toList());
        return payload;
    }

    // ------------------------------------------------------------------ adapters
    final class Disabled implements AgentAdapter {
        @Override public String mode() { return "disabled"; }
        @Override public boolean isAvailable() { return false; }
        @Override public Reply ask(String requestId, ChatRequest request) { throw ApiProblem.agentUnavailable(); }
        @Override public Reply poll(String requestId) { throw ApiProblem.agentUnavailable(); }
    }

    /** {@code direct}: Ruslan's {@code agent.loop.run_agent}, called inside the Python bridge. */
    final class Bridged implements AgentAdapter {
        private final PythonBridge bridge;
        private final Normalizer normalizer;

        public Bridged(PythonBridge bridge, Normalizer normalizer) {
            this.bridge = bridge;
            this.normalizer = normalizer;
        }

        @Override public String mode() { return "direct"; }
        @Override public boolean isAvailable() { return bridge.capability("agent"); }

        @Override
        public Reply ask(String requestId, ChatRequest request) {
            if (!isAvailable()) throw ApiProblem.agentUnavailable();
            PythonBridge.Reply reply;
            try {
                reply = bridge.post("/internal/agent/run", payload(requestId, request));
            } catch (PythonBridge.Unreachable e) {
                if (e.timeout) throw ApiProblem.agentTimeout("The agent did not answer in time.");
                throw ApiProblem.agentUnavailable();
            }
            if (reply.status() == 503) throw ApiProblem.agentUnavailable();
            if (reply.status() == 504) throw ApiProblem.agentTimeout("The agent did not answer in time.");
            if (!reply.ok() || !(reply.body().get("result") instanceof Map<?, ?> result)) {
                throw ApiProblem.agentBadResponse("The agent failed while answering.");
            }
            return normalizer.normalize(result, requestId, request.sessionId());
        }

        @Override public Reply poll(String requestId) { return null; }
    }

    /** Private HTTP agent service. Contract: {@code POST {base}/run_agent} → AgentResult JSON. */
    final class Http implements AgentAdapter {
        private final String baseUrl;
        private final Duration timeout;
        private final ObjectMapper mapper;
        private final Normalizer normalizer;
        private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
        private volatile long healthAt;
        private volatile boolean healthy;

        public Http(String baseUrl, Duration timeout, ObjectMapper mapper, Normalizer normalizer) {
            this.baseUrl = baseUrl;
            this.timeout = timeout;
            this.mapper = mapper;
            this.normalizer = normalizer;
        }

        @Override public String mode() { return "http"; }

        @Override
        public boolean isAvailable() {
            long now = System.nanoTime();
            if (healthAt != 0 && now - healthAt < 10_000_000_000L) return healthy;
            boolean ok;
            try {
                ok = client.send(HttpRequest.newBuilder(URI.create(baseUrl + "/health")).timeout(Duration.ofSeconds(2)).GET().build(),
                        HttpResponse.BodyHandlers.discarding()).statusCode() == 200;
            } catch (IOException e) {
                ok = false;
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                ok = false;
            }
            healthy = ok;
            healthAt = now;
            return ok;
        }

        @Override
        public Reply ask(String requestId, ChatRequest request) {
            HttpResponse<byte[]> response;
            try {
                response = client.send(HttpRequest.newBuilder(URI.create(baseUrl + "/run_agent")).timeout(timeout)
                        .header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(payload(requestId, request)))).build(),
                        HttpResponse.BodyHandlers.ofByteArray());
            } catch (HttpTimeoutException e) {
                throw ApiProblem.agentTimeout("The agent did not answer within " + timeout.toSeconds() + " s.");
            } catch (IOException e) {
                throw ApiProblem.agentUnavailable();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw ApiProblem.agentUnavailable();
            }
            int code = response.statusCode();
            if (code >= 500 || code == 404 || code == 503) throw ApiProblem.agentUnavailable();
            if (code != 200) throw ApiProblem.agentBadResponse("The agent service replied with HTTP " + code + ".");
            if (response.body().length > MAX_REPLY_BYTES) throw ApiProblem.agentBadResponse("The agent reply is too large.");
            Object data;
            try {
                data = mapper.readValue(response.body(), Object.class);
            } catch (IOException e) {
                throw ApiProblem.agentBadResponse("The agent reply is not valid JSON.");
            }
            return normalizer.normalize(data, requestId, request.sessionId());
        }

        @Override public Reply poll(String requestId) { return null; }
    }

    /** Variant B: request/response JSON files exchanged with the agent worker job. */
    final class FileBridge implements AgentAdapter {
        static final int SCHEMA_VERSION = 1;
        private final Path inbox;
        private final Path outbox;
        private final Duration wait;
        private final Duration pollInterval;
        private final ObjectMapper mapper;
        private final Normalizer normalizer;

        public FileBridge(Path inbox, Path outbox, Duration wait, Duration pollInterval, ObjectMapper mapper, Normalizer normalizer) {
            this.inbox = inbox;
            this.outbox = outbox;
            this.wait = wait;
            this.pollInterval = pollInterval;
            this.mapper = mapper;
            this.normalizer = normalizer;
        }

        @Override public String mode() { return "file"; }
        @Override public boolean keepsPendingRequests() { return true; }

        @Override
        public boolean isAvailable() {
            return Files.isDirectory(inbox) && Files.isDirectory(outbox) && Files.isWritable(inbox);
        }

        private Path[] paths(String requestId) {
            if (!REQUEST_ID.matcher(requestId).matches()) throw ApiProblem.agentBadResponse("Invalid request id.");
            return new Path[] {inbox.resolve(requestId + ".json"), outbox.resolve(requestId + ".json")};
        }

        /** Readers never see a partial file: temp file + atomic move. */
        void atomicWrite(Path path, Map<String, Object> data) throws IOException {
            Path tmp = path.resolveSibling("." + path.getFileName() + "." + ProcessHandle.current().pid() + "." + Thread.currentThread().threadId() + ".tmp");
            Files.write(tmp, mapper.writeValueAsBytes(data));
            try {
                Files.move(tmp, path, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING);
            }
        }

        @Override
        public Reply ask(String requestId, ChatRequest request) {
            if (!isAvailable()) throw ApiProblem.agentUnavailable();
            Path inboxPath = paths(requestId)[0];
            Reply existing = poll(requestId);
            if (existing != null) return existing; // duplicate request: answer already available
            if (!Files.exists(inboxPath)) { // never rewrite a submitted request
                Map<String, Object> body = new LinkedHashMap<>();
                body.put("schema_version", SCHEMA_VERSION);
                body.putAll(payload(requestId, request));
                body.put("created_at", OffsetDateTime.now(ZoneOffset.UTC).toString());
                try {
                    atomicWrite(inboxPath, body);
                } catch (IOException e) {
                    throw ApiProblem.agentUnavailable();
                }
            }
            long deadline = System.nanoTime() + wait.toNanos();
            while (System.nanoTime() < deadline) { // bounded polling
                Reply reply = poll(requestId);
                if (reply != null) return reply;
                try {
                    Thread.sleep(pollInterval.toMillis());
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
            }
            return Reply.pending(requestId, request.sessionId());
        }

        @Override
        @SuppressWarnings("unchecked")
        public Reply poll(String requestId) {
            Path[] p = paths(requestId);
            if (!Files.isRegularFile(p[1])) {
                if (!Files.exists(p[0]) && !Files.isDirectory(inbox)) throw ApiProblem.agentUnavailable();
                return null;
            }
            Object data;
            try {
                if (Files.size(p[1]) > MAX_REPLY_BYTES) throw ApiProblem.agentBadResponse("The agent reply is too large.");
                data = mapper.readValue(new String(Files.readAllBytes(p[1]), StandardCharsets.UTF_8), Object.class);
            } catch (IOException e) {
                return null; // not fully written yet; the caller keeps polling within its bound
            }
            if (!(data instanceof Map<?, ?> map)) throw ApiProblem.agentBadResponse("The agent reply is not a JSON object.");
            Object rid = map.get("request_id");
            if (rid != null && !requestId.equals(rid)) throw ApiProblem.agentBadResponse("The agent reply does not match the request id.");
            String sessionId = Values.str(map.get("session_id") != null && !"".equals(map.get("session_id")) ? map.get("session_id") : "default", 64);
            return normalizer.normalize(data, requestId, sessionId);
        }

        @Override
        public boolean hasRequest(String requestId) {
            Path[] p = paths(requestId);
            return Files.exists(p[0]) || Files.exists(p[1]);
        }
    }

    /**
     * DEVELOPMENT / TEST FIXTURE adapter, never used outside development mode. It performs real,
     * deterministic read-only lookups (no LLM) and its text never contains a scientific value.
     */
    final class Development implements AgentAdapter {
        private final RunStore store;

        public Development(RunStore store) {
            this.store = store;
        }

        @Override public String mode() { return "dev"; }
        @Override public boolean isAvailable() { return true; }

        @Override
        public Reply ask(String requestId, ChatRequest request) {
            List<RunSummary> runs = store.listRuns();
            List<String> ids = runs.stream().limit(20).map(RunSummary::runId).toList();
            List<ToolTraceItem> trace = new ArrayList<>();
            trace.add(new ToolTraceItem(1, "list_experiments", Map.of("limit", 20), "ok", runs.size() + " run(s) recorded",
                    Map.of("run_ids", ids, "count", runs.size()), ids, List.of(), null, null, null));
            List<String> runIds = List.of();
            String answer;
            OffsetDateTime min = OffsetDateTime.MIN;
            RunSummary latest = runs.stream().filter(r -> r.status() == RunStatus.COMPLETED)
                    .max(Comparator.comparing(r -> r.startedAt() != null ? r.startedAt() : r.createdAt() != null ? r.createdAt() : min)).orElse(null);
            if (latest != null) {
                runIds = List.of(latest.runId());
                trace.add(new ToolTraceItem(2, "get_experiment_results", Map.of("run_id", latest.runId()), "ok",
                        "Result card rendered from run artifacts", Map.of("run_id", latest.runId()), runIds, List.of(), null, null, null));
                answer = "[DEVELOPMENT ADAPTER — not a live agent] Your question was not sent to an LLM. There are " + runs.size()
                        + " recorded run(s); the most recent completed run is " + latest.runId() + ". Its recorded values are shown in the result card below.";
            } else {
                answer = "[DEVELOPMENT ADAPTER — not a live agent] No completed runs are recorded yet.";
            }
            return new Reply(requestId, request.sessionId(), "completed", answer, trace, runIds, List.of(), List.of(), null, null, true);
        }

        @Override public Reply poll(String requestId) { return null; }
    }
}
