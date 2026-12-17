package com.compactai.research.fizi;

import java.io.IOException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Semaphore;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.compactai.research.config.ResearchProperties;
import com.compactai.research.integration.AgentAdapter;
import com.compactai.research.knowledge.KnowledgeStore;
import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.ChatMessage;
import com.compactai.research.model.Dto.ChatRequest;
import com.compactai.research.model.Dto.GroundingReport;
import com.compactai.research.model.Dto.ToolTraceItem;
import com.compactai.research.service.Grounding;
import com.compactai.research.web.ApiProblem;

/**
 * Fizi, the CompactAI research assistant. Streams answers from the configured model, lets the model
 * call read-only research tools, persists the conversation and grounds every number in the answer
 * against what the tools actually returned. Responses are never hardcoded: without a configured
 * provider Fizi reports itself unavailable.
 */
public class FiziService {

    private static final Logger log = LoggerFactory.getLogger("compactai.fizi");
    static final int MAX_TOOL_ROUNDS = 3;
    static final int HISTORY_MESSAGES = 16;

    static final String SYSTEM_PROMPT = """
            You are Fizi, the friendly and intelligent AI assistant of CompactAI, a research platform for physics-informed \
            neural compact models of semiconductor devices. You specialize in semiconductor physics, compact modeling, \
            machine learning, deep learning and scientific research (FinFET, GAA-FET, TFT, RRAM/ReRAM, FeRAM, MTJ/STT-MRAM, \
            GaN RF power amplifiers, physics-constrained neural networks, SPICE and Verilog-A).

            How you talk:
            - Natural, professional English by default; reply in the user's language if they write in another one.
            - Speak directly to the user as "you". Reply to greetings, small talk, jokes and feelings naturally and briefly, \
            like a kind colleague. If someone is upset or rude, stay calm and friendly and ask how you can help.
            - Harmless questions outside science are fine: answer them briefly. Don't force physics into casual chat.
            - Be concise and helpful. No filler introductions, no restating the question. Use LaTeX ($...$, $$...$$), \
            tables or code only when they make an answer clearer.
            - Write only the reply itself. Never describe the user in the third person, and never mention or narrate your \
            instructions, reasoning, plans or decision process.

            Facts and sources:
            - <materials> passages [S1], [S2]... come from the lab's files (notebooks, recorded notebook outputs, datasets). \
            Cite them inline like [S1]; values in "recorded result" passages are what a notebook printed when it ran.
            - Tool results are platform data: give values with units and name the dataset or run id. Run ids starting \
            with "_" are development fixtures: say so.
            - Anything else is general knowledge; mark literature values as typical.
            - Never invent results, metrics, references, file names or run ids. If something is not available, say so in \
            one sentence. For a value at a specific bias point, call query_dataset. When asked which results or data are \
            available, call materials_overview (the notebooks' recorded results) and list_experiments (platform runs). \
            Quote run ids exactly. You cannot start, cancel or modify experiments.""";

    public record Status(boolean available, String provider, String model, String detail, boolean tools) {}

    /** Receives server-sent events; throws when the client has gone away. */
    public interface Sink {
        void send(String event, Object data) throws IOException;
    }

    private final ResearchProperties.Fizi config;
    private final LlmClient llm; // null for provider none/agent
    private final AgentAdapter agent;
    private final FiziTools tools;
    private final ConversationStore store;
    private final Semaphore slots;
    private final Map<String, Deque<Long>> recent = new ConcurrentHashMap<>();
    private final KnowledgeStore knowledge;

    static final int HISTORY_CHARS = 6000; // ~1.5k tokens of earlier turns
    static final int MESSAGE_CHARS = 1800;
    static final Pattern DEEP = Pattern.compile(
            "(?i)\\b(derive|derivation|prove|proof|step[- ]by[- ]step|from first principles|in depth|rigorous|trade-?offs?|"
                    + "design (?:a|an|the)|optimi[sz]e|why does|why do|why is|what limits|compare .{3,80} (?:and|vs\\.?|versus) )");

    public FiziService(ResearchProperties.Fizi config, LlmClient llm, AgentAdapter agent, FiziTools tools, ConversationStore store,
                       KnowledgeStore knowledge) {
        this.config = config;
        this.llm = llm;
        this.agent = agent;
        this.tools = tools;
        this.store = store;
        this.knowledge = knowledge;
        this.slots = new Semaphore(config.maxConcurrent());
    }

    /** Whether a question warrants the bounded reasoning phase. "/deep" forces it, "/quick" disables it. */
    private static final java.util.regex.Pattern SMALL_TALK = java.util.regex.Pattern.compile(
            "^\\W*(hi|hello|hey|yo|hiya|good (morning|afternoon|evening|night)|thanks?|thank you|thx|ok(ay)?|cool|nice|great|bye|goodbye"
                    + "|see you|how are you|how's it going|what's up|who are you|what is your name|what's your name|tell me a joke|"
                    + "joke|i (hate|love|like|don't like) you|you('re| are) (stupid|dumb|great|awesome|useless|smart|cute)|lol|haha|sorry"
                    + "|good (job|bot)|well done|i'?m (sad|tired|bored|happy|fine|good|ok))\\b",
            java.util.regex.Pattern.CASE_INSENSITIVE);
    private static final java.util.regex.Pattern DOMAIN = java.util.regex.Pattern.compile(
            "(?i)\\b(fet|finfet|gaa|tft|rram|reram|feram|mtj|mram|gan|transistor|device|devices|dataset|data|result|results|experiment"
                    + "|run|runs|model|models|voltage|current|vth|dibl|ss|ion|ioff|spice|verilog|physics|semiconductor|neural|training"
                    + "|loss|rmse|r2|r²|notebook|material|materials|curve|i-v|c-v|hysteresis|switching|polarization|figure|benchmark)\\b");

    /** A greeting, thanks, feeling or joke request with no scientific content. */
    static boolean isSmallTalk(String question) {
        String q = question.strip();
        if (q.length() > 120 || DOMAIN.matcher(q).find()) return false;
        return SMALL_TALK.matcher(q).find() || KnowledgeStore.terms(q).size() <= 1;
    }

    static boolean wantsDeep(String question) {
        String q = question.strip();
        if (q.startsWith("/quick")) return false;
        if (q.startsWith("/deep")) return true;
        return q.length() > 280 || DEEP.matcher(q).find();
    }

    static String stripCommand(String question) {
        return question.strip().replaceFirst("^/(deep|quick)\\b\\s*", "");
    }

    /** Loads the model and caches the static prompt prefix (system prompt, dataset catalog, tools). */
    public void warmUp() {
        if (llm == null || llm.unavailableReason() != null) return;
        llm.warmUp(List.of(Map.of("role", "system", "content", systemPrompt())), tools.definitions());
    }

    /** System prompt plus the materials dataset catalog; deterministic, so it stays a cached prefix. */
    @SuppressWarnings("unchecked")
    String systemPrompt() {
        StringBuilder sb = new StringBuilder(SYSTEM_PROMPT);
        try {
            List<Map<String, Object>> lib = knowledge.library();
            if (!lib.isEmpty()) {
                sb.append("\n\nDevice library (Device Library page):");
                for (Map<String, Object> d : lib) {
                    List<Object> files = (List<Object>) d.get("files");
                    sb.append("\n- ").append(d.get("name")).append(" (").append(d.get("kind")).append(")");
                    if (files.isEmpty()) sb.append(": no materials yet");
                }
                sb.append("\n\nMaterials datasets (id: device, title):");
                for (Map<String, Object> d : lib) {
                    for (Object o : (List<Object>) d.get("datasets")) {
                        Map<String, Object> ds = (Map<String, Object>) o;
                        sb.append("\n- ").append(ds.get("id")).append(": ").append(d.get("name")).append(", ").append(ds.get("title"));
                    }
                }
            }
        } catch (RuntimeException e) {
            log.debug("dataset catalog unavailable");
        }
        return sb.toString();
    }

    public ConversationStore store() {
        return store;
    }

    public Status status() {
        return switch (config.provider()) {
            case "ollama", "openai" -> {
                String reason = llm.unavailableReason();
                yield new Status(reason == null, llm.provider(), llm.model(), reason, true);
            }
            case "agent" -> {
                boolean ok = !"disabled".equals(agent.mode()) && agent.isAvailable();
                yield new Status(ok, "agent", agent.mode(), ok ? null : ApiProblem.AGENT_UNAVAILABLE, true);
            }
            default -> new Status(false, "none", null,
                    "No language model is configured. Set COMPACTAI_FIZI_PROVIDER (ollama, openai or agent) on the server.", false);
        };
    }

    /** Sliding-window limit per owner; throws 429 when exceeded. */
    public void checkRate(String owner) {
        long now = System.currentTimeMillis();
        long window = config.rateWindow().toMillis();
        Deque<Long> q = recent.computeIfAbsent(owner, k -> new ArrayDeque<>());
        synchronized (q) {
            while (!q.isEmpty() && now - q.peekFirst() > window) q.pollFirst();
            if (q.size() >= config.messagesPerWindow()) {
                throw ApiProblem.tooManyRequests("Fizi needs a short break — too many messages. Try again in a few minutes.");
            }
            q.addLast(now);
        }
        if (recent.size() > 10_000) recent.entrySet().removeIf(e -> e.getValue().isEmpty());
    }

    /**
     * Answers {@code content} in a conversation, streaming events to {@code sink}:
     * {@code meta}, {@code status}, {@code tool}, {@code delta}, {@code promote}, {@code done} or {@code error}.
     * Model reasoning is never sent: {@code status} only says that the model is thinking.
     */
    public void converse(String owner, String conversationId, String content, boolean regenerate, Sink sink) {
        AtomicBoolean cancelled = new AtomicBoolean(false);
        Status status = status();
        if (!status.available()) throw ApiProblem.dependencyUnavailable(status.detail());

        ConversationStore.Thread thread = store.get(owner, conversationId);
        String question;
        if (regenerate) {
            store.dropLastAssistant(owner, conversationId);
            thread = store.get(owner, conversationId);
            if (thread.messages().isEmpty() || !"user".equals(thread.messages().getLast().role())) {
                throw ApiProblem.conflict("There is no question to retry.");
            }
            question = thread.messages().getLast().content();
        } else {
            question = content;
            store.append(owner, conversationId, "user", content, Map.of());
            if (thread.messages().isEmpty()) store.rename(owner, conversationId, titleFrom(content));
            thread = store.get(owner, conversationId);
        }
        if (!slots.tryAcquire()) throw ApiProblem.tooManyRequests("Fizi is answering other questions right now. Try again in a moment.");

        StringBuilder answer = new StringBuilder();
        List<Map<String, Object>> toolEvents = new ArrayList<>();
        List<Object> observations = new ArrayList<>();
        Set<String> runIds = new LinkedHashSet<>();
        String error = null;
        boolean deep = wantsDeep(question);
        String asked = stripCommand(question);
        List<KnowledgeStore.Hit> hits = List.of();
        if (!"agent".equals(config.provider())) {
            String previous = null;
            List<ConversationStore.Message> ms = thread.messages();
            for (int i = ms.size() - 2; i >= 0; i--) if ("user".equals(ms.get(i).role())) { previous = ms.get(i).content(); break; }
            // Greetings and small talk go straight to the model: no retrieval, a short prompt, a fast reply.
            if (!isSmallTalk(asked)) hits = knowledge.search(asked, previous, 4, config.contextChars());
            for (KnowledgeStore.Hit h : hits) observations.add(h.text());
        }
        List<Map<String, Object>> sources = new ArrayList<>();
        for (int i = 0; i < hits.size(); i++) {
            KnowledgeStore.Hit h = hits.get(i);
            Map<String, Object> src = new LinkedHashMap<>();
            src.put("ref", "S" + (i + 1));
            src.put("path", h.path());
            src.put("title", h.title());
            src.put("section", h.section());
            src.put("locator", h.locator());
            src.put("kind", h.kind());
            src.put("device", h.device());
            sources.add(src);
        }
        try {
            Map<String, Object> metaEvent = new LinkedHashMap<>();
            metaEvent.put("conversation_id", conversationId);
            metaEvent.put("provider", status.provider());
            metaEvent.put("model", status.model());
            metaEvent.put("deep", deep);
            metaEvent.put("sources", sources);
            emit(sink, cancelled, "meta", metaEvent);
            emit(sink, cancelled, "status", Map.of("phase", "thinking"));
            if ("agent".equals(config.provider())) {
                runAgent(thread, question, sink, cancelled, answer, toolEvents, observations, runIds);
            } else {
                runModel(thread, withContext(asked, hits), deep, sink, cancelled, answer, toolEvents, observations, runIds);
            }
        } catch (ApiProblem e) {
            error = e.getMessage();
            emit(sink, cancelled, "error", Map.of("code", e.code(), "message", e.getMessage()));
        } catch (RuntimeException e) {
            log.warn("fizi generation failed type={}", e.getClass().getSimpleName());
            error = "Fizi could not finish this answer.";
            emit(sink, cancelled, "error", Map.of("code", "internal_error", "message", error));
        } finally {
            slots.release();
        }

        String text = answer.toString().strip();
        String cleaned = keepKnownCitations(text, sources.size());
        if (!cleaned.equals(text)) {
            // A citation must point at a passage the model was given; others are removed, not shown.
            text = cleaned;
            emit(sink, cancelled, "promote", Map.of("text", text));
        }
        if (text.isEmpty() && error == null && !cancelled.get()) {
            error = "Fizi returned an empty answer. Please retry.";
            emit(sink, cancelled, "error", Map.of("code", "empty_answer", "message", error));
        }
        GroundingReport grounding = Grounding.ground(text, question, observations, List.of());
        String trust = text.isEmpty() ? "no_answer" : !grounding.ungrounded().isEmpty() ? "contains_unverified_numbers"
                : grounding.numbersInAnswer() == 0 ? "no_numbers" : "grounded";
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("provider", status.provider());
        meta.put("model", status.model());
        meta.put("tools", toolEvents);
        meta.put("run_ids", List.copyOf(runIds));
        meta.put("sources", sources);
        meta.put("deep", deep);
        meta.put("answer_trust", trust);
        meta.put("grounding", Map.of("numbers_in_answer", grounding.numbersInAnswer(), "ungrounded", grounding.ungrounded()));
        if (cancelled.get()) meta.put("stopped", true);
        if (error != null) meta.put("error", error);
        if (!text.isEmpty() || error != null) {
            ConversationStore.Message saved = store.append(owner, conversationId, "assistant", text, meta);
            Map<String, Object> done = new LinkedHashMap<>(meta);
            done.put("message_id", saved.id());
            done.put("content", text);
            emit(sink, cancelled, "done", done);
        }
    }

    private static final java.util.regex.Pattern CITATION = java.util.regex.Pattern.compile("\\s?\\[S(\\d{1,2})(?:\\s*[,–-]\\s*S?(\\d{1,2}))?\\]");

    /** Removes [S#] references to passages that were not part of this answer's context. */
    static String keepKnownCitations(String text, int sources) {
        java.util.regex.Matcher m = CITATION.matcher(text);
        StringBuilder out = new StringBuilder();
        while (m.find()) {
            int a = Integer.parseInt(m.group(1));
            int b = m.group(2) == null ? a : Integer.parseInt(m.group(2));
            boolean known = a >= 1 && b <= sources && a <= b;
            m.appendReplacement(out, known ? java.util.regex.Matcher.quoteReplacement(m.group()) : "");
        }
        m.appendTail(out);
        return out.toString();
    }

    private static String titleFrom(String content) {
        String t = content.strip().replaceAll("\\s+", " ");
        return t.length() > 60 ? t.substring(0, 57) + "…" : t;
    }

    private static void emit(Sink sink, AtomicBoolean cancelled, String event, Object data) {
        if (cancelled.get()) return;
        try {
            sink.send(event, data);
        } catch (IOException | RuntimeException e) {
            cancelled.set(true); // the browser stopped listening ("Stop" or navigation)
        }
    }

    /** The question with its retrieved passages, as the model sees it (the stored message stays the plain question). */
    static String withContext(String question, List<KnowledgeStore.Hit> hits) {
        if (hits.isEmpty()) return question;
        StringBuilder sb = new StringBuilder("<materials>\n");
        for (int i = 0; i < hits.size(); i++) {
            KnowledgeStore.Hit h = hits.get(i);
            String kind = switch (h.kind()) {
                case "recorded_result" -> "recorded result";
                case "notebook_text" -> "notebook text";
                default -> h.kind();
            };
            sb.append("[S").append(i + 1).append("] ").append(h.path());
            if (h.locator() != null && !h.locator().isBlank()) sb.append(" · ").append(h.locator());
            if (h.section() != null && !h.section().isBlank()) sb.append(" · ").append(h.section());
            sb.append(" (").append(kind).append(")\n").append(h.text().strip()).append("\n\n");
        }
        return sb.append("</materials>\n\n").append(question).toString();
    }

    /**
     * System prompt, then as many recent turns as fit {@link #HISTORY_CHARS}, then the current question
     * with its passages. Earlier turns are rendered identically every time, so they stay cached.
     */
    private List<Map<String, Object>> history(ConversationStore.Thread thread, String current) {
        List<ConversationStore.Message> all = thread.messages();
        List<Map<String, Object>> turns = new ArrayList<>();
        int used = 0;
        for (int i = all.size() - 2; i >= 0 && turns.size() < HISTORY_MESSAGES; i--) { // the last message is the current question
            ConversationStore.Message m = all.get(i);
            if (m.content() == null || m.content().isBlank()) continue;
            String text = stripCommand(m.content());
            if (text.length() > MESSAGE_CHARS) text = text.substring(0, MESSAGE_CHARS) + " …";
            if (used + text.length() > HISTORY_CHARS) break;
            used += text.length();
            turns.addFirst(Map.of("role", m.role(), "content", text));
        }
        while (!turns.isEmpty() && !"user".equals(turns.getFirst().get("role"))) turns.removeFirst();
        List<Map<String, Object>> messages = new ArrayList<>();
        messages.add(Map.of("role", "system", "content", systemPrompt()));
        messages.addAll(turns);
        messages.add(Map.of("role", "user", "content", current));
        return messages;
    }

    private void runModel(ConversationStore.Thread thread, String current, boolean deep, Sink sink, AtomicBoolean cancelled,
                          StringBuilder answer, List<Map<String, Object>> toolEvents, List<Object> observations, Set<String> runIds) {
        List<Map<String, Object>> messages = history(thread, current);
        List<Map<String, Object>> definitions = tools.definitions();
        for (int round = 0; round <= MAX_TOOL_ROUNDS && !cancelled.get(); round++) {
            boolean lastRound = round == MAX_TOOL_ROUNDS;
            AtomicBoolean writing = new AtomicBoolean(false);
            int roundStart = answer.length();
            LlmClient.Turn turn = llm.stream(messages, lastRound ? List.of() : definitions, new LlmClient.Listener() {
                @Override
                public void answer(String text) {
                    if (writing.compareAndSet(false, true)) emit(sink, cancelled, "status", Map.of("phase", "writing"));
                    answer.append(text);
                    emit(sink, cancelled, "delta", Map.of("text", text));
                }

                @Override
                public void thinking(String text) {
                    // Reasoning stays on the server: the client only learns that the model is thinking.
                    if (writing.compareAndSet(true, false)) emit(sink, cancelled, "status", Map.of("phase", "thinking"));
                }

                @Override
                public void retract() {
                    answer.setLength(roundStart);
                    emit(sink, cancelled, "promote", Map.of("text", answer.toString()));
                }
            }, cancelled::get, new LlmClient.Options(deep && round == 0, deep ? config.maxTokens() + 500 : 0));
            if (turn.toolCalls().isEmpty() && !cancelled.get() && !answer.substring(roundStart).strip().equals(turn.content().strip())) {
                // The client streamed text the model later marked as reasoning: replace it with the cleaned answer.
                answer.setLength(roundStart);
                answer.append(turn.content());
                emit(sink, cancelled, "promote", Map.of("text", answer.toString()));
            }
            if (turn.toolCalls().isEmpty() || cancelled.get()) return;
            if (answer.length() > roundStart) {
                // Narration before a tool call ("I need to query…") is not part of the answer.
                answer.setLength(roundStart);
                emit(sink, cancelled, "promote", Map.of("text", answer.toString()));
            }

            Map<String, Object> assistant = new LinkedHashMap<>();
            assistant.put("role", "assistant");
            assistant.put("content", turn.content());
            assistant.put("tool_calls", turn.toolCalls().stream()
                    .map(c -> Map.of("function", Map.of("name", c.name(), "arguments", c.arguments()))).toList());
            messages.add(assistant);
            for (LlmClient.ToolCall call : turn.toolCalls()) {
                Map<String, Object> event = new LinkedHashMap<>();
                event.put("id", call.id());
                event.put("name", call.name());
                event.put("arguments", call.arguments());
                event.put("status", "running");
                emit(sink, cancelled, "status", Map.of("phase", "tool", "tool", call.name()));
                emit(sink, cancelled, "tool", event);
                long started = System.nanoTime();
                FiziTools.Result result = tools.execute(call.name(), call.arguments());
                event.put("status", result.ok() ? "ok" : "error");
                event.put("summary", result.summary());
                event.put("run_ids", result.runIds());
                event.put("duration_ms", Math.round((System.nanoTime() - started) / 1e5) / 10.0);
                emit(sink, cancelled, "tool", event);
                toolEvents.add(event);
                observations.add(result.observation());
                runIds.addAll(result.runIds().stream().filter(Dto::isValidRunId).toList());
                Map<String, Object> toolMessage = new LinkedHashMap<>();
                toolMessage.put("role", "tool");
                toolMessage.put("tool_name", call.name());
                toolMessage.put("tool_call_id", call.id());
                String obsJson = toJson(result.observation());
                toolMessage.put("content", obsJson.length() > 6000 ? obsJson.substring(0, 6000) + "…(truncated)" : obsJson);
                messages.add(toolMessage);
            }
            if (answer.length() > 0) answer.append("\n\n");
        }
    }

    private void runAgent(ConversationStore.Thread thread, String question, Sink sink, AtomicBoolean cancelled, StringBuilder answer,
                          List<Map<String, Object>> toolEvents, List<Object> observations, Set<String> runIds) {
        List<ChatMessage> history = new ArrayList<>();
        List<ConversationStore.Message> all = thread.messages();
        for (ConversationStore.Message m : all.subList(Math.max(0, all.size() - 21), Math.max(0, all.size() - 1))) {
            if (m.content() != null && !m.content().isBlank()) {
                history.add(new ChatMessage(m.role(), m.content().length() > 8000 ? m.content().substring(0, 8000) : m.content()));
            }
        }
        ChatRequest request = new ChatRequest(question.length() > 4000 ? question.substring(0, 4000) : question,
                thread.conversation().id().substring(0, Math.min(64, thread.conversation().id().length())),
                history.subList(Math.max(0, history.size() - 20), history.size()), null);
        AgentAdapter.Reply reply = agent.ask("req-" + java.util.UUID.randomUUID().toString().replace("-", ""), request);
        for (ToolTraceItem item : reply.toolTrace()) {
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("id", "step_" + item.step());
            event.put("name", item.tool());
            event.put("arguments", item.arguments());
            event.put("status", item.status());
            event.put("summary", item.outputSummary());
            event.put("run_ids", item.runIds());
            emit(sink, cancelled, "tool", event);
            toolEvents.add(event);
            observations.add(item.observation());
            observations.add(item.outputSummary());
            runIds.addAll(item.runIds());
        }
        runIds.addAll(reply.runIds());
        if ("pending".equals(reply.status())) throw ApiProblem.agentTimeout("The agent is still working on this question.");
        if (reply.answer() == null) throw ApiProblem.agentBadResponse(reply.error() != null ? reply.error() : "The agent returned no answer.");
        emit(sink, cancelled, "status", Map.of("phase", "writing"));
        answer.append(reply.answer());
        emit(sink, cancelled, "delta", Map.of("text", reply.answer()));
    }

    private static String toJson(Object value) {
        try {
            return new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(value);
        } catch (IOException e) {
            return "{}";
        }
    }
}
