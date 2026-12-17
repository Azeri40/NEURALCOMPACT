package com.compactai.research.fizi;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

import com.compactai.research.knowledge.KnowledgeStore;
import com.fasterxml.jackson.databind.ObjectMapper;

/** Prompt rendering, tool-call parsing and the deep-reasoning switch used for the local Qwen model. */
class ChatMlOllamaTest {

    final ChatMlOllama llm = new ChatMlOllama("http://127.0.0.1:9", "qwen3:30b", Duration.ofSeconds(1), 8192, "2h", 900, 700, new ObjectMapper());

    @Test
    void rendersChatMlLikeTheModelTemplate() {
        String p = llm.render(List.of(
                Map.of("role", "system", "content", "You are Fizi."),
                Map.of("role", "user", "content", "Hi"),
                Map.of("role", "assistant", "content", "Hello."),
                Map.of("role", "user", "content", "List runs"),
                Map.of("role", "assistant", "content", "", "tool_calls", List.of(Map.of("function", Map.of("name", "list_experiments", "arguments", Map.of())))),
                Map.of("role", "tool", "content", "{\"total\":0}")),
                List.of(Map.of("type", "function", "function", Map.of("name", "list_experiments"))));
        assertThat(p).startsWith("<|im_start|>system\nYou are Fizi.\n\n# Tools");
        assertThat(p).contains("<tools>\n{").contains("\"type\":\"function\"").contains("\"name\":\"list_experiments\"");
        // Earlier answers carry no reasoning block; this turn's tool round keeps the closed block it was generated with.
        assertThat(p).contains("<|im_start|>assistant\nHello.<|im_end|>\n");
        assertThat(p).contains("<|im_start|>assistant\n" + ChatMlOllama.CLOSED_THINK + "<tool_call>\n{\"name\":\"list_experiments\",\"arguments\":{}}\n</tool_call><|im_end|>");
        assertThat(p).endsWith("<|im_start|>user\n<tool_response>\n{\"total\":0}\n</tool_response><|im_end|>\n");
    }

    @Test
    void parsesToolCalls() {
        List<LlmClient.ToolCall> calls = llm.parseToolCalls("""
                <tool_call>
                {"name": "query_dataset", "arguments": {"dataset_id": "gaa_fet_tcad_data", "filters": {"Vgs": 0.5}}}
                </tool_call>
                <tool_call>{"name": "describe_dataset", "arguments": "{\\"dataset_id\\": \\"tft_iv_data\\"}"}</tool_call>
                <tool_call>{not json}</tool_call>""");
        assertThat(calls).extracting(LlmClient.ToolCall::name).containsExactly("query_dataset", "describe_dataset");
        assertThat(calls.get(1).arguments()).containsEntry("dataset_id", "tft_iv_data");
    }

    @Test
    void holdsBackOnlyPossibleToolCallStarts() {
        assertThat(ChatMlOllama.partialPrefix("The answer <tool")).isEqualTo(5);
        assertThat(ChatMlOllama.partialPrefix("a < b")).isZero();
        assertThat(ChatMlOllama.partialPrefix("x <")).isEqualTo(1);
    }

    @Test
    void deepReasoningOnlyForComplexQuestions() {
        assertThat(FiziService.wantsDeep("What does DIBL stand for?")).isFalse();
        assertThat(FiziService.wantsDeep("Derive the subthreshold swing of a GAA FET")).isTrue();
        assertThat(FiziService.wantsDeep("Compare the PiGRU and PiRNN transfer results")).isTrue();
        assertThat(FiziService.wantsDeep("/deep what is Vth?")).isTrue();
        assertThat(FiziService.wantsDeep("/quick derive it")).isFalse();
        assertThat(FiziService.stripCommand("/deep what is Vth?")).isEqualTo("what is Vth?");
    }

    @Test
    void questionsCarryNumberedSources() {
        String q = FiziService.withContext("What R² was reached?", List.of(
                new KnowledgeStore.Hit(1, "PiRNN_final.ipynb", "rram", "recorded_result", "PiRNN", "5. Transfer", "cell 12 output", "R²: 0.9702", 1)));
        assertThat(q).startsWith("<materials>\n[S1] PiRNN_final.ipynb · cell 12 output · 5. Transfer (recorded result)\nR²: 0.9702");
        assertThat(q).endsWith("</materials>\n\nWhat R² was reached?");
        assertThat(FiziService.withContext("Hi", List.of())).isEqualTo("Hi");
    }


    @Test
    void acceptsToolCallsWrittenAsJsonBlocksForKnownToolsOnly() {
        String text = """
                I need to query the dataset:
                ```json
                {
                  "name": "query_dataset",
                  "arguments": {"dataset_id": "gaa_fet_tcad_data", "filters": {"Vgs": 0.5, "Vds": 0.5}, "columns": ["Ids"]}
                }
                ```
                {"name": "rm_rf", "arguments": {}}""";
        List<LlmClient.ToolCall> calls = llm.parseBareToolCalls(text, java.util.Set.of("query_dataset"));
        assertThat(calls).extracting(LlmClient.ToolCall::name).containsExactly("query_dataset");
        assertThat(calls.getFirst().arguments()).containsEntry("dataset_id", "gaa_fet_tcad_data");
    }

    @Test
    void smallTalkSkipsRetrievalAndCitationsMustExist() {
        assertThat(FiziService.isSmallTalk("Hi!")).isTrue();
        assertThat(FiziService.isSmallTalk("I hate you.")).isTrue();
        assertThat(FiziService.isSmallTalk("Tell me a joke.")).isTrue();
        assertThat(FiziService.isSmallTalk("Explain DIBL.")).isFalse();
        assertThat(FiziService.isSmallTalk("Show me the available experimental results.")).isFalse();
        assertThat(FiziService.keepKnownCitations("FinFET is listed [S1].", 0)).isEqualTo("FinFET is listed.");
        assertThat(FiziService.keepKnownCitations("R² 0.97 [S1], see [S3].", 2)).isEqualTo("R² 0.97 [S1], see.");
    }
}
