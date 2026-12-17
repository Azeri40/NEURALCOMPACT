package com.compactai.research.fizi;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;

/** Reasoning never reaches the user, however the model splits it into chunks. */
class AnswerFilterTest {

    final List<String> shown = new ArrayList<>();
    int retracts;

    AnswerFilter feed(String... chunks) {
        AnswerFilter f = new AnswerFilter(shown::add, () -> retracts++);
        for (String c : chunks) f.accept(c);
        f.finish();
        return f;
    }

    String shown() {
        return String.join("", shown);
    }

    @Test
    void plainAnswersStreamUnchanged() {
        AnswerFilter f = feed("DIBL stands for ", "drain-induced barrier lowering. ", "It shifts Vth.");
        assertThat(shown()).isEqualTo("DIBL stands for drain-induced barrier lowering. It shifts Vth.");
        assertThat(f.needsAnswer()).isFalse();
    }

    @Test
    void shortRepliesAreShownAtTheEnd() {
        feed("Hi", "!");
        assertThat(shown()).isEqualTo("Hi!");
    }

    @Test
    void unmarkedReasoningIsWithheldAndFlagged() {
        AnswerFilter f = feed("The user says ", "\"I hate you\". As it is not related to my job, ", "I will not answer to the user.");
        assertThat(shown()).isEmpty();
        assertThat(f.needsAnswer()).isTrue();
        assertThat(f.reasoning()).contains("not related to my job");
    }

    @Test
    void reasoningBeforeASplitClosingTagIsDropped() {
        AnswerFilter f = feed("Okay, the user greets me. I should reply warmly.</th", "ink>\n\nHello! ", "How can I help?");
        assertThat(shown()).isEqualTo("Hello! How can I help?");
        assertThat(f.needsAnswer()).isFalse();
        assertThat(shown()).doesNotContain("think").doesNotContain("user");
    }

    @Test
    void answerThatTurnsOutToBeReasoningIsTakenBack() {
        AnswerFilter f = feed("Sure thing. I think a short reply works", " best here.\n</think>\n\nSure! Here is one.");
        assertThat(retracts).isEqualTo(1);
        assertThat(f.answer()).isEqualTo("Sure! Here is one.");
    }

    @Test
    void thirdPersonTalkAboutTheUserForcesARegeneration() {
        AnswerFilter f = feed("Sorry to hear that. ", "Since the user is upset, I will respond kindly.");
        assertThat(f.needsAnswer()).isTrue();
    }

    @Test
    void toolCallsAreNotShown() {
        AnswerFilter f = feed("<tool", "_call>\n{\"name\": \"list_experiments\", \"arguments\": {}}\n</tool_call>");
        assertThat(shown()).isEmpty();
        assertThat(f.toolText()).startsWith("<tool_call>");
        assertThat(f.needsAnswer()).isFalse();
    }

    @Test
    void longReasoningAsksToStop() {
        AnswerFilter f = new AnswerFilter(shown::add, () -> retracts++);
        f.accept("Let me think about this carefully. ");
        for (int i = 0; i < 100; i++) f.accept("More private analysis of the question here. ");
        assertThat(f.shouldStop()).isTrue();
        assertThat(shown).isEmpty();
    }

    @Test
    void heldSuffixCoversAllTags() {
        assertThat(AnswerFilter.heldSuffix("text </thi")).isEqualTo(5);
        assertThat(AnswerFilter.heldSuffix("text <tool_c")).isEqualTo(7);
        assertThat(AnswerFilter.heldSuffix("a < b")).isZero();
    }
}
