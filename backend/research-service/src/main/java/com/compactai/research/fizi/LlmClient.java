package com.compactai.research.fizi;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.BooleanSupplier;

import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.databind.ObjectMapper;

/** A streaming chat model. Implementations never see or log the end user's credentials. */
public interface LlmClient {

    record ToolCall(String id, String name, Map<String, Object> arguments) {}

    /** One assistant turn: the visible text and any tool calls the model requested. */
    record Turn(String content, String reasoning, boolean reasoningClosed, List<ToolCall> toolCalls) {}

    String provider();

    String model();

    /** Null when ready; otherwise a short reason it is not. */
    String unavailableReason();

    /**
     * Streams one assistant turn. {@code listener} receives answer and reasoning text as it arrives;
     * {@code cancelled} is polled between chunks and closes the upstream stream when true.
     */
    Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener,
                BooleanSupplier cancelled);

    /** Generation options: {@code deep} allows a bounded reasoning phase; {@code maxTokens} caps the answer (0 = default). */
    record Options(boolean deep, int maxTokens) {
        public static final Options DEFAULT = new Options(false, 0);
    }

    default Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener,
                        BooleanSupplier cancelled, Options options) {
        return stream(messages, tools, listener, cancelled);
    }

    /** Loads the model and caches the static prompt prefix; a no-op where that does not apply. */
    default void warmUp(List<Map<String, Object>> prefix, List<Map<String, Object>> tools) {
    }

    /** Receives the visible answer and, separately, the model's reasoning text. */
    interface Listener {
        void answer(String text);

        /** Reasoning text. Never shown to users; implementations only use it to report the "thinking" phase. */
        void thinking(String text);

        /** Text already passed to {@link #answer} was not the answer: discard it, the final content follows. */
        default void retract() {}
    }

    /**
     * Splits a model's text stream into reasoning and answer. Handles {@code <think>…</think>} blocks
     * and the bare form some models emit when thinking is "off" (reasoning, then {@code </think>}).
     * Until a marker is seen, text is treated as reasoning; {@link #closed()} tells the caller whether
     * the reasoning ever ended, so an unmarked reply can be promoted to the answer.
     */
    final class ReasoningSplitter {
        private static final String OPEN = "<think>";
        private static final String CLOSE = "</think>";
        private final StringBuilder pending = new StringBuilder();
        private final StringBuilder reasoning = new StringBuilder();
        private final StringBuilder answer = new StringBuilder();
        private boolean closed;
        private final Listener listener;

        public ReasoningSplitter(Listener listener) {
            this.listener = listener;
        }

        public boolean closed() { return closed; }
        public String reasoning() { return reasoning.toString(); }
        public String answer() { return answer.toString(); }

        private void think(String text) {
            if (text.isEmpty()) return;
            reasoning.append(text);
            listener.thinking(text);
        }

        private void say(String text) {
            if (text.isEmpty()) return;
            answer.append(text);
            listener.answer(text);
        }

        public void accept(String chunk) {
            if (closed) {
                say(chunk);
                return;
            }
            pending.append(chunk);
            String buf = pending.toString().replace(OPEN, "");
            int end = buf.indexOf(CLOSE);
            if (end >= 0) {
                think(buf.substring(0, end));
                closed = true;
                pending.setLength(0);
                String rest = buf.substring(end + CLOSE.length()).replaceFirst("^\\s+", "");
                say(rest);
                return;
            }
            int keep = Math.min(CLOSE.length() - 1, buf.length()); // a marker may be split across chunks
            think(buf.substring(0, buf.length() - keep));
            pending.setLength(0);
            pending.append(buf.substring(buf.length() - keep));
        }

        public void finish() {
            String rest = pending.toString().replace(OPEN, "");
            pending.setLength(0);
            if (closed) say(rest);
            else think(rest);
        }
    }

    /** Ollama ({@code /api/chat}, NDJSON streaming). Local and free; no API key. */
    final class Ollama implements LlmClient {
        private final String baseUrl;
        private final String model;
        private final Duration timeout;
        private final ObjectMapper mapper;
        private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).version(HttpClient.Version.HTTP_1_1).build();
        private volatile long checkedAt;
        private volatile String reason;

        public Ollama(String baseUrl, String model, Duration timeout, ObjectMapper mapper) {
            this.baseUrl = baseUrl;
            this.model = model;
            this.timeout = timeout;
            this.mapper = mapper;
        }

        @Override public String provider() { return "ollama"; }
        @Override public String model() { return model; }

        @Override
        @SuppressWarnings("unchecked")
        public String unavailableReason() {
            long now = System.nanoTime();
            if (checkedAt != 0 && now - checkedAt < 15_000_000_000L) return reason;
            String result;
            try {
                HttpResponse<byte[]> r = http.send(HttpRequest.newBuilder(URI.create(baseUrl + "/api/tags")).timeout(Duration.ofSeconds(3)).GET().build(),
                        HttpResponse.BodyHandlers.ofByteArray());
                if (r.statusCode() != 200) {
                    result = "Ollama is not responding.";
                } else {
                    Map<String, Object> body = mapper.readValue(r.body(), Map.class);
                    boolean found = body.get("models") instanceof List<?> models && models.stream()
                            .anyMatch(m -> m instanceof Map<?, ?> mm && (model.equals(mm.get("name")) || model.equals(mm.get("model"))));
                    result = found ? null : "Model '" + model + "' is not installed in Ollama.";
                }
            } catch (IOException e) {
                result = "Ollama is not running on this computer.";
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                result = "Ollama check was interrupted.";
            }
            reason = result;
            checkedAt = now;
            return result;
        }

        @Override
        @SuppressWarnings("unchecked")
        public Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener, BooleanSupplier cancelled) {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("model", model);
            body.put("messages", messages);
            if (tools != null && !tools.isEmpty()) body.put("tools", tools);
            body.put("stream", true);
            body.put("think", false);
            body.put("keep_alive", "30m");
            body.put("options", Map.of("temperature", 0.3, "num_ctx", 16384));
            HttpResponse<InputStream> response;
            try {
                response = http.send(HttpRequest.newBuilder(URI.create(baseUrl + "/api/chat")).timeout(timeout)
                        .header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body))).build(),
                        HttpResponse.BodyHandlers.ofInputStream());
            } catch (IOException e) {
                checkedAt = 0;
                throw ApiProblem.dependencyUnavailable("Fizi's language model (Ollama) is not reachable.");
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw ApiProblem.dependencyUnavailable("Generation was interrupted.");
            }
            List<ToolCall> calls = new ArrayList<>();
            ReasoningSplitter splitter = new ReasoningSplitter(listener);
            try (InputStream in = response.body();
                 BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
                if (response.statusCode() != 200) {
                    throw ApiProblem.dependencyUnavailable("Ollama returned HTTP " + response.statusCode() + ".");
                }
                String line;
                while ((line = reader.readLine()) != null) {
                    if (cancelled.getAsBoolean()) break;
                    if (line.isBlank()) continue;
                    Map<String, Object> chunk = mapper.readValue(line, Map.class);
                    if (chunk.get("error") != null) throw ApiProblem.dependencyUnavailable("Ollama: " + String.valueOf(chunk.get("error")));
                    if (chunk.get("message") instanceof Map<?, ?> msg) {
                        if (msg.get("thinking") instanceof String thought && !thought.isEmpty()) listener.thinking(thought);
                        if (msg.get("content") instanceof String text && !text.isEmpty()) splitter.accept(text);
                        if (msg.get("tool_calls") instanceof List<?> tc) {
                            for (Object c : tc) {
                                if (c instanceof Map<?, ?> cm && cm.get("function") instanceof Map<?, ?> fn && fn.get("name") instanceof String name) {
                                    Object args = fn.get("arguments");
                                    Map<String, Object> argMap = args instanceof Map<?, ?> am ? (Map<String, Object>) am
                                            : args instanceof String s && !s.isBlank() ? mapper.readValue(s, Map.class) : Map.of();
                                    calls.add(new ToolCall("call_" + calls.size(), name, argMap));
                                }
                            }
                        }
                    }
                    if (Boolean.TRUE.equals(chunk.get("done"))) break;
                }
            } catch (IOException e) {
                if (!cancelled.getAsBoolean()) throw ApiProblem.dependencyUnavailable("The connection to Ollama was interrupted.");
            }
            if (!cancelled.getAsBoolean()) splitter.finish();
            return new Turn(splitter.answer(), splitter.reasoning(), splitter.closed(), calls);
        }
    }

    /**
     * Any OpenAI-compatible endpoint ({@code /chat/completions}, SSE). Used only when both
     * {@code COMPACTAI_FIZI_OPENAI_BASE_URL} and {@code COMPACTAI_FIZI_OPENAI_API_KEY} are set, so a
     * paid service is never activated implicitly. The key stays on the server.
     */
    final class OpenAiCompatible implements LlmClient {
        private final String baseUrl;
        private final String apiKey;
        private final String model;
        private final Duration timeout;
        private final ObjectMapper mapper;
        private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();

        public OpenAiCompatible(String baseUrl, String apiKey, String model, Duration timeout, ObjectMapper mapper) {
            this.baseUrl = baseUrl;
            this.apiKey = apiKey;
            this.model = model;
            this.timeout = timeout;
            this.mapper = mapper;
        }

        @Override public String provider() { return "openai"; }
        @Override public String model() { return model; }

        @Override
        public String unavailableReason() {
            if (baseUrl == null || apiKey == null || model == null) {
                return "Set COMPACTAI_FIZI_OPENAI_BASE_URL, COMPACTAI_FIZI_OPENAI_API_KEY and COMPACTAI_FIZI_MODEL on the server.";
            }
            return null;
        }

        @Override
        @SuppressWarnings("unchecked")
        public Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener, BooleanSupplier cancelled) {
            if (unavailableReason() != null) throw ApiProblem.dependencyUnavailable(unavailableReason());
            List<Map<String, Object>> converted = new ArrayList<>();
            for (Map<String, Object> m : messages) {
                Map<String, Object> copy = new LinkedHashMap<>(m);
                if (copy.get("tool_calls") instanceof List<?> tcs) { // Ollama-style → OpenAI-style
                    List<Map<String, Object>> out = new ArrayList<>();
                    int i = 0;
                    for (Object o : tcs) {
                        Map<String, Object> fn = (Map<String, Object>) ((Map<String, Object>) o).get("function");
                        out.add(Map.of("id", "call_" + i++, "type", "function",
                                "function", Map.of("name", fn.get("name"), "arguments", toJson(fn.get("arguments")))));
                    }
                    copy.put("tool_calls", out);
                }
                converted.add(copy);
            }
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("model", model);
            body.put("messages", converted);
            if (tools != null && !tools.isEmpty()) body.put("tools", tools);
            body.put("stream", true);
            body.put("temperature", 0.3);
            HttpResponse<InputStream> response;
            try {
                response = http.send(HttpRequest.newBuilder(URI.create(baseUrl + "/chat/completions")).timeout(timeout)
                        .header("Content-Type", "application/json").header("Authorization", "Bearer " + apiKey)
                        .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body))).build(),
                        HttpResponse.BodyHandlers.ofInputStream());
            } catch (IOException e) {
                throw ApiProblem.dependencyUnavailable("Fizi's language model provider is not reachable.");
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw ApiProblem.dependencyUnavailable("Generation was interrupted.");
            }
            StringBuilder content = new StringBuilder();
            Map<Integer, String[]> partial = new LinkedHashMap<>(); // index -> {name, argsJson}
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(response.body(), StandardCharsets.UTF_8))) {
                if (response.statusCode() != 200) {
                    throw ApiProblem.dependencyUnavailable("The model provider returned HTTP " + response.statusCode() + ".");
                }
                String line;
                while ((line = reader.readLine()) != null) {
                    if (cancelled.getAsBoolean()) break;
                    if (!line.startsWith("data:")) continue;
                    String data = line.substring(5).strip();
                    if (data.equals("[DONE]")) break;
                    Map<String, Object> chunk = mapper.readValue(data, Map.class);
                    if (!(chunk.get("choices") instanceof List<?> choices) || choices.isEmpty()) continue;
                    Map<String, Object> delta = (Map<String, Object>) ((Map<String, Object>) choices.getFirst()).get("delta");
                    if (delta == null) continue;
                    if (delta.get("content") instanceof String text && !text.isEmpty()) {
                        content.append(text);
                        listener.answer(text);
                    }
                    if (delta.get("tool_calls") instanceof List<?> tcs) {
                        for (Object o : tcs) {
                            Map<String, Object> tc = (Map<String, Object>) o;
                            int index = tc.get("index") instanceof Number n ? n.intValue() : 0;
                            String[] slot = partial.computeIfAbsent(index, k -> new String[] {"", ""});
                            if (tc.get("function") instanceof Map<?, ?> fn) {
                                if (fn.get("name") instanceof String n) slot[0] += n;
                                if (fn.get("arguments") instanceof String a) slot[1] += a;
                            }
                        }
                    }
                }
            } catch (IOException e) {
                if (!cancelled.getAsBoolean()) throw ApiProblem.dependencyUnavailable("The connection to the model provider was interrupted.");
            }
            List<ToolCall> calls = new ArrayList<>();
            for (var e : partial.entrySet()) {
                Map<String, Object> args;
                try {
                    args = e.getValue()[1].isBlank() ? Map.of() : mapper.readValue(e.getValue()[1], Map.class);
                } catch (IOException ex) {
                    args = Map.of();
                }
                calls.add(new ToolCall("call_" + e.getKey(), e.getValue()[0], args));
            }
            return new Turn(content.toString(), "", true, calls);
        }

        private String toJson(Object value) {
            try {
                return mapper.writeValueAsString(value);
            } catch (IOException e) {
                return "{}";
            }
        }
    }
}
