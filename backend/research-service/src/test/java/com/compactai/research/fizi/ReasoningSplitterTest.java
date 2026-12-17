package com.compactai.research.fizi;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class ReasoningSplitterTest {

    static final class Capture implements LlmClient.Listener {
        final StringBuilder answer = new StringBuilder();
        final StringBuilder thinking = new StringBuilder();
        @Override public void answer(String text) { answer.append(text); }
        @Override public void thinking(String text) { thinking.append(text); }
    }

    @Test
    void separatesReasoningFromAnswerAcrossSplitMarkers() {
        Capture c = new Capture();
        var s = new LlmClient.ReasoningSplitter(c);
        for (String chunk : new String[] {"<thi", "nk>Let me rec", "all DIBL.</th", "ink>\n\nDIBL is ", "drain-induced barrier lowering."}) {
            s.accept(chunk);
        }
        s.finish();
        assertThat(c.thinking.toString()).isEqualTo("Let me recall DIBL.");
        assertThat(c.answer.toString()).isEqualTo("DIBL is drain-induced barrier lowering.");
        assertThat(s.closed()).isTrue();
    }

    @Test
    void bareClosingMarkerEndsReasoning() {
        Capture c = new Capture();
        var s = new LlmClient.ReasoningSplitter(c);
        s.accept("thinking without an opening tag</think>Answer.");
        s.finish();
        assertThat(c.thinking.toString()).isEqualTo("thinking without an opening tag");
        assertThat(c.answer.toString()).isEqualTo("Answer.");
    }

    @Test
    void unmarkedReplyStaysReasoningUntilPromoted() {
        Capture c = new Capture();
        var s = new LlmClient.ReasoningSplitter(c);
        s.accept("Plain reply with no markers.");
        s.finish();
        assertThat(s.closed()).isFalse();
        assertThat(s.reasoning()).isEqualTo("Plain reply with no markers.");
        assertThat(c.answer).isEmpty();
    }
}
