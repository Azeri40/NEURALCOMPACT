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
import java.util.Set;
import java.util.HashSet;
import java.util.Map;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Qwen (ChatML) through Ollama's raw {@code /api/generate}. CompactAI renders the prompt itself so it
 * controls reasoning: the installed Qwen3-Thinking model always reasons under Ollama's own template
 * (hundreds of tokens before any answer). Here an ordinary question gets an empty, closed
 * {@code <think>} block and the model answers at once; a complex one gets a bounded reasoning phase
 * that is closed after {@code thinkingBudget} tokens. The prompt is rendered deterministically, so
 * the system prompt and earlier turns stay a cached prefix in llama.cpp between requests.
 */
public final class ChatMlOllama implements LlmClient {

    private static final Logger log = LoggerFactory.getLogger("compactai.fizi.llm");
    private static final String TOOL_OPEN = "<tool_call>";
    private static final Pattern TOOL_CALL = Pattern.compile("<tool_call>\\s*(\\{.*?\\})\\s*</tool_call>", Pattern.DOTALL);
    static final String CLOSED_THINK = "<think>\n\n</think>\n\n";

    private final String baseUrl;
    private final String model;
    private final Duration timeout;
    private final int numCtx;
    private final String keepAlive;
    private final int maxTokens;
    private final int thinkingBudget;
    private final ObjectMapper mapper;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).version(HttpClient.Version.HTTP_1_1).build();
    private final LlmClient.Ollama probe; // availability check (/api/tags)

    public ChatMlOllama(String baseUrl, String model, Duration timeout, int numCtx, String keepAlive, int maxTokens, int thinkingBudget,
                        ObjectMapper mapper) {
        this.baseUrl = baseUrl;
        this.model = model;
        this.timeout = timeout;
        this.numCtx = numCtx;
        this.keepAlive = keepAlive;
        this.maxTokens = maxTokens;
        this.thinkingBudget = thinkingBudget;
        this.mapper = mapper;
        this.probe = new LlmClient.Ollama(baseUrl, model, timeout, mapper);
    }

    @Override public String provider() { return "ollama"; }
    @Override public String model() { return model; }
    @Override public String unavailableReason() { return probe.unavailableReason(); }

    @Override
    public Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener, BooleanSupplier cancelled) {
        return stream(messages, tools, listener, cancelled, Options.DEFAULT);
    }

    @Override
    public Turn stream(List<Map<String, Object>> messages, List<Map<String, Object>> tools, Listener listener, BooleanSupplier cancelled,
                       Options options) {
        String base = render(messages, tools) + "<|im_start|>assistant\n";
        String prompt;
        StringBuilder reasoning = new StringBuilder();
        if (options.deep() && thinkingBudget > 0) {
            // Budgeted reasoning, kept server-side; the answer is then written after a closed block.
            generate(base + "<think>\n", List.of("</think>", "<|im_end|>", "<|im_start|>"), thinkingBudget, 0.6, cancelled, text -> {
                reasoning.append(text);
                listener.thinking(text);
            });
            if (cancelled.getAsBoolean()) return new Turn("", reasoning.toString(), true, List.of());
            prompt = base + "<think>\n" + reasoning.toString().strip() + "\n</think>\n\n";
        } else {
            prompt = base + CLOSED_THINK;
        }
        int limit = options.maxTokens() > 0 ? options.maxTokens() : maxTokens;
        double temperature = options.deep() ? 0.5 : 0.4;

        AnswerFilter first = attempt(prompt, limit, temperature, listener, cancelled);
        AnswerFilter last = first;
        if (first.needsAnswer() && !cancelled.getAsBoolean()) {
            // The model reasoned in plain text. Hand that reasoning back as a proper (closed) reasoning block
            // and let it write only the answer. What it reasoned is never shown.
            if (!first.answer().isEmpty()) listener.retract();
            String leaked = first.reasoning();
            listener.thinking(leaked);
            reasoning.append(leaked);
            log.info("fizi reasoning leaked into the answer ({} chars); regenerating the answer", leaked.length());
            String retry = base + "<think>\n" + (reasoning.toString().strip()) + "\n</think>\n\n";
            last = attempt(retry, limit, temperature, listener, cancelled);
            if (last.needsAnswer()) {
                listener.retract();
                log.warn("fizi answer still contained reasoning after regeneration; withheld");
                return new Turn("", reasoning.append(last.reasoning()).toString(), true, List.of());
            }
        }
        List<ToolCall> calls = parseToolCalls(last.toolText());
        if (calls.isEmpty() && !tools.isEmpty()) calls = parseBareToolCalls(last.answer(), toolNames(tools));
        return new Turn(last.answer(), reasoning.toString(), true, calls);
    }

    private AnswerFilter attempt(String prompt, int limit, double temperature, Listener listener, BooleanSupplier cancelled) {
        AnswerFilter filter = new AnswerFilter(listener::answer, listener::retract);
        generate(prompt, List.of("<|im_end|>", "<|im_start|>", "<tool_response>"), limit, temperature,
                () -> cancelled.getAsBoolean() || filter.shouldStop(), filter::accept);
        filter.finish();
        return filter;
    }

    /** Length of the longest suffix of {@code s} that is a proper prefix of {@code <tool_call>}. */
    static int partialPrefix(String s) {
        for (int n = Math.min(TOOL_OPEN.length() - 1, s.length()); n > 0; n--) {
            if (TOOL_OPEN.startsWith(s.substring(s.length() - n))) return n;
        }
        return 0;
    }

    @SuppressWarnings("unchecked")
    List<ToolCall> parseToolCalls(String text) {
        List<ToolCall> calls = new ArrayList<>();
        Matcher m = TOOL_CALL.matcher(text);
        while (m.find()) {
            try {
                Map<String, Object> call = mapper.readValue(m.group(1), Map.class);
                if (call.get("name") instanceof String name && !name.isBlank()) {
                    Object args = call.get("arguments");
                    Map<String, Object> argMap = args instanceof Map<?, ?> am ? (Map<String, Object>) am
                            : args instanceof String s && !s.isBlank() ? mapper.readValue(s, Map.class) : Map.of();
                    calls.add(new ToolCall("call_" + calls.size(), name, argMap));
                }
            } catch (IOException e) {
                log.debug("unparseable tool call skipped");
            }
        }
        return calls;
    }

    private static final Pattern BARE_CALL = Pattern.compile("(?s)\\{\\s*\"name\"\\s*:\\s*\"([a-z_]{1,40})\"\\s*,\\s*\"arguments\"\\s*:.*?\\}\\s*\\}");

    @SuppressWarnings("unchecked")
    static Set<String> toolNames(List<Map<String, Object>> tools) {
        Set<String> names = new HashSet<>();
        for (Map<String, Object> t : tools)
            if (t.get("function") instanceof Map<?, ?> f && f.get("name") instanceof String n) names.add(n);
        return names;
    }

    /** The model sometimes writes a call as a JSON block in the answer instead of a tool_call tag; only known tools count. */
    @SuppressWarnings("unchecked")
    List<ToolCall> parseBareToolCalls(String text, Set<String> known) {
        List<ToolCall> calls = new ArrayList<>();
        Matcher m = BARE_CALL.matcher(text);
        while (m.find()) {
            if (!known.contains(m.group(1))) continue;
            try {
                Map<String, Object> call = mapper.readValue(m.group(), Map.class);
                Object args = call.get("arguments");
                Map<String, Object> argMap = args instanceof Map<?, ?> am ? (Map<String, Object>) am
                        : args instanceof String s && !s.isBlank() ? mapper.readValue(s, Map.class) : Map.of();
                calls.add(new ToolCall("call_" + calls.size(), m.group(1), argMap));
            } catch (IOException e) {
                log.debug("unparseable bare tool call skipped");
            }
        }
        return calls;
    }

    // ------------------------------------------------------------------------------------------
    // prompt rendering (mirrors the model's ChatML template)

    @SuppressWarnings("unchecked")
    String render(List<Map<String, Object>> messages, List<Map<String, Object>> tools) {
        StringBuilder p = new StringBuilder();
        int lastUser = -1;
        for (int i = 0; i < messages.size(); i++) if ("user".equals(messages.get(i).get("role"))) lastUser = i;
        for (int i = 0; i < messages.size(); i++) {
            Map<String, Object> m = messages.get(i);
            String role = String.valueOf(m.get("role"));
            String content = m.get("content") == null ? "" : String.valueOf(m.get("content"));
            switch (role) {
                case "system" -> {
                    p.append("<|im_start|>system\n").append(content);
                    if (tools != null && !tools.isEmpty()) {
                        p.append("\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n")
                                .append("You are provided with function signatures within <tools></tools> XML tags:\n<tools>");
                        for (Map<String, Object> t : tools) p.append('\n').append(json(t));
                        p.append("\n</tools>\n\nFor each function call, return a json object with function name and arguments within ")
                                .append("<tool_call></tool_call> XML tags:\n<tool_call>\n{\"name\": <function-name>, \"arguments\": <args-json-object>}\n</tool_call>");
                    }
                    p.append("<|im_end|>\n");
                }
                case "user" -> p.append("<|im_start|>user\n").append(content).append("<|im_end|>\n");
                case "assistant" -> {
                    p.append("<|im_start|>assistant\n");
                    if (i > lastUser) p.append(CLOSED_THINK); // this turn's tool rounds: exactly as generated
                    p.append(content.strip());
                    if (m.get("tool_calls") instanceof List<?> calls) {
                        for (Object c : calls) {
                            Map<String, Object> fn = (Map<String, Object>) ((Map<String, Object>) c).get("function");
                            Map<String, Object> call = new LinkedHashMap<>();
                            call.put("name", fn.get("name"));
                            call.put("arguments", fn.get("arguments"));
                            p.append(content.isBlank() ? "" : "\n").append("<tool_call>\n").append(json(call)).append("\n</tool_call>");
                        }
                    }
                    p.append("<|im_end|>\n");
                }
                case "tool" -> p.append("<|im_start|>user\n<tool_response>\n").append(content).append("\n</tool_response><|im_end|>\n");
                default -> { }
            }
        }
        return p.toString();
    }

    private String json(Object o) {
        try {
            return mapper.writeValueAsString(o);
        } catch (IOException e) {
            return "{}";
        }
    }

    // ------------------------------------------------------------------------------------------
    // transport

    @SuppressWarnings("unchecked")
    private void generate(String prompt, List<String> stop, int numPredict, double temperature, BooleanSupplier cancelled,
                          Consumer<String> onText) {
        Map<String, Object> opts = new LinkedHashMap<>();
        opts.put("num_ctx", numCtx);
        opts.put("num_predict", numPredict);
        opts.put("temperature", temperature);
        opts.put("top_p", 0.9);
        opts.put("top_k", 20);
        opts.put("repeat_penalty", 1.05);
        opts.put("stop", stop);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        body.put("prompt", prompt);
        body.put("raw", true);
        body.put("stream", true);
        body.put("keep_alive", keepAliveValue());
        body.put("options", opts);
        HttpResponse<InputStream> response;
        try {
            response = http.send(HttpRequest.newBuilder(URI.create(baseUrl + "/api/generate")).timeout(timeout)
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body))).build(),
                    HttpResponse.BodyHandlers.ofInputStream());
        } catch (IOException e) {
            throw ApiProblem.dependencyUnavailable("Fizi's language model (Ollama) is not reachable.");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw ApiProblem.dependencyUnavailable("Generation was interrupted.");
        }
        try (InputStream in = response.body();
             BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
            if (response.statusCode() != 200) throw ApiProblem.dependencyUnavailable("Ollama returned HTTP " + response.statusCode() + ".");
            String line;
            while ((line = reader.readLine()) != null) {
                if (cancelled.getAsBoolean()) break; // closing the stream makes Ollama stop generating
                if (line.isBlank()) continue;
                Map<String, Object> chunk = mapper.readValue(line, Map.class);
                if (chunk.get("error") != null) throw ApiProblem.dependencyUnavailable("Ollama: " + chunk.get("error"));
                if (chunk.get("response") instanceof String text && !text.isEmpty()) onText.accept(text);
                if (Boolean.TRUE.equals(chunk.get("done"))) {
                    if (log.isInfoEnabled()) {
                        log.info("fizi generation prompt_tokens={} prompt_ms={} gen_tokens={} gen_ms={} load_ms={}",
                                chunk.get("prompt_eval_count"), ms(chunk.get("prompt_eval_duration")), chunk.get("eval_count"),
                                ms(chunk.get("eval_duration")), ms(chunk.get("load_duration")));
                    }
                    break;
                }
            }
        } catch (IOException e) {
            if (!cancelled.getAsBoolean()) throw ApiProblem.dependencyUnavailable("The connection to Ollama was interrupted.");
        }
    }

    private Object keepAliveValue() {
        return "-1".equals(keepAlive) ? -1 : keepAlive;
    }

    private static long ms(Object nanos) {
        return nanos instanceof Number n ? n.longValue() / 1_000_000 : -1;
    }

    /**
     * Loads the model with the configured context and evaluates the static system prompt once, so the
     * first real question starts from a warm, cached prefix.
     */
    @Override
    public void warmUp(List<Map<String, Object>> prefix, List<Map<String, Object>> tools) {
        try {
            String prompt = render(prefix, tools) + "<|im_start|>user\nReady?<|im_end|>\n<|im_start|>assistant\n" + CLOSED_THINK;
            long t = System.nanoTime();
            generate(prompt, List.of("<|im_end|>"), 1, 0.0, () -> false, s -> { });
            log.info("fizi model warm in {} ms", (System.nanoTime() - t) / 1_000_000);
        } catch (RuntimeException e) {
            log.info("fizi warm-up skipped: {}", e.getMessage());
        }
    }
}
