package com.compactai.research.service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.compactai.research.integration.AgentAdapter;
import com.compactai.research.model.Dto;
import com.compactai.research.model.Dto.BenchmarkResponse;
import com.compactai.research.model.Dto.ChatRequest;
import com.compactai.research.model.Dto.ChatResponse;
import com.compactai.research.model.Dto.GroundingReport;
import com.compactai.research.model.Dto.MetricValue;
import com.compactai.research.model.Dto.ResultCard;
import com.compactai.research.model.Dto.RunSummary;
import com.compactai.research.model.Dto.SourceRef;
import com.compactai.research.model.Dto.ToolTraceItem;
import com.compactai.research.web.ApiProblem;

/**
 * Agent chat (the {@code POST /chat} contract): agent call, deterministic result cards rendered from
 * artifacts (never parsed from LLM prose) and number grounding of the answer text.
 */
public class ChatService {

    static final int MAX_RESULT_CARDS = 5;

    private final AgentAdapter agent;
    private final MetricsService metrics;

    public ChatService(AgentAdapter agent, MetricsService metrics) {
        this.agent = agent;
        this.metrics = metrics;
    }

    public AgentAdapter agent() {
        return agent;
    }

    static String newRequestId(ChatRequest request) {
        return request.clientRequestId() != null ? "req-" + request.clientRequestId() : "req-" + UUID.randomUUID().toString().replace("-", "");
    }

    public ResultCard resultCard(String runId) {
        RunSummary summary;
        try {
            summary = metrics.store().getRun(runId);
        } catch (RuntimeException e) {
            return null; // unknown/invalid run referenced by the agent: no card
        }
        BenchmarkResponse bench = metrics.benchmark(runId);
        String physics = metrics.physics(runId).overallStatus();
        List<MetricValue> values = new ArrayList<>();
        bench.accuracy().stream().filter(m -> "available".equals(m.status())).forEach(values::add);
        bench.figuresOfMerit().stream().filter(m -> "available".equals(m.status())).forEach(values::add);
        return new ResultCard(runId, (summary.template() != null ? summary.template() : "?") + " · " + (summary.model() != null ? summary.model() : "?"),
                summary.status(), summary.isFixture(), values.subList(0, Math.min(16, values.size())), physics);
    }

    ChatResponse respond(AgentAdapter.Reply reply, String question) {
        List<String> runIds = reply.runIds().stream().filter(Dto::isValidRunId).toList();
        List<ResultCard> cards = runIds.stream().limit(MAX_RESULT_CARDS).map(this::resultCard).filter(java.util.Objects::nonNull).toList();
        List<Object> observations = new ArrayList<>();
        for (ToolTraceItem item : reply.toolTrace()) observations.add(item.observation());
        for (ToolTraceItem item : reply.toolTrace()) observations.add(item.outputSummary());
        GroundingReport grounding = Grounding.ground(reply.answer(), question, observations, cards).withAgentCheck(reply.agentUngrounded());
        String trust;
        if (reply.answer() == null) trust = "no_answer";
        else if (!grounding.ungrounded().isEmpty() || reply.agentUngrounded() != null && !reply.agentUngrounded().isEmpty()) trust = "contains_unverified_numbers";
        else if (grounding.numbersInAnswer() == 0) trust = "no_numbers";
        else trust = "grounded";
        List<SourceRef> sources = new ArrayList<>();
        for (Map<String, Object> s : reply.sources()) {
            sources.add(new SourceRef((String) s.get("run_id"), (String) s.get("artifact"), (String) s.get("label")));
        }
        if (sources.isEmpty()) runIds.forEach(r -> sources.add(new SourceRef(r, null, null)));
        return new ChatResponse(reply.requestId(), reply.sessionId(), reply.status(), reply.answer(), trust, reply.toolTrace(),
                runIds, reply.jobIds(), sources, cards, grounding, agent.mode(), reply.developmentFixture(), reply.error(),
                OffsetDateTime.now(ZoneOffset.UTC));
    }

    public ChatResponse chat(ChatRequest request) {
        String requestId = newRequestId(request);
        return respond(agent.ask(requestId, request), request.question());
    }

    public ChatResponse poll(String requestId) {
        AgentAdapter.Reply reply = agent.poll(requestId);
        if (reply == null) {
            if (!agent.keepsPendingRequests()) {
                if ("disabled".equals(agent.mode())) throw ApiProblem.agentUnavailable();
                throw ApiProblem.notFound("This agent mode does not keep pending requests.");
            }
            if (!agent.hasRequest(requestId)) throw ApiProblem.notFound("Unknown chat request id.");
            return new ChatResponse(requestId, "unknown", "pending", null, "no_answer", List.of(), List.of(), List.of(), List.of(),
                    List.of(), GroundingReport.empty(), agent.mode(), false, null, OffsetDateTime.now(ZoneOffset.UTC));
        }
        return respond(reply, "");
    }
}
