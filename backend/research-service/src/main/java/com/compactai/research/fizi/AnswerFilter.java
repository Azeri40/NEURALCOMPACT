package com.compactai.research.fizi;

import java.util.Locale;
import java.util.function.Consumer;
import java.util.regex.Pattern;

/**
 * Separates the user-facing answer from reasoning in a raw token stream of a Qwen3 "Thinking" model.
 *
 * <p>The model is prompted with its reasoning block already closed, but these weights sometimes reason again
 * in plain text ("The user says … I will respond …"), with or without a closing {@code </think>}. This filter
 * holds back the first sentence, classifies it, and only ever passes text it judged to be the answer to the
 * consumer. Reasoning is collected (never shown) so the caller can regenerate an answer from it. Tags split
 * across chunks ("&lt;/thi" + "nk&gt;") and the start of a tool call are held back until they are complete.
 */
final class AnswerFilter {

    static final String TOOL_OPEN = "<tool_call>";
    private static final String THINK_OPEN = "<think>";
    private static final String THINK_CLOSE = "</think>";
    /** Reasoning longer than this is cut off: the caller regenerates an answer from what was collected. */
    static final int LEAK_LIMIT = 1800;

    /** Openings of private reasoning (not of an answer addressed to the user). */
    static final Pattern REASONING_OPENING = Pattern.compile(
            "^\\W*(the user|user (is|wants|asks|asked|said|says|wrote|just)|okay\\b|ok[,.]|hmm|alright|all right|let me|let's|let us"
                    + "|we need|we should|we have to|i need to|i should|i must|i will (respond|answer|reply|need|keep|say)"
                    + "|i'll (respond|answer|reply|need|keep|say|go with)|first,|so,|so the|wait\\b|the question|since the user"
                    + "|as an ai|as fizi,? i|my (response|answer|task|reply) (should|will|is)|looking at|given (that|the)"
                    + "|this (is|seems|looks like) (a |an )?(simple|casual|greeting|straightforward|friendly|rude|negative|general|non)"
                    + "|now,? (i|let)|the (task|request|message|query|prompt) )",
            Pattern.CASE_INSENSITIVE);
    /** Phrases that never appear in an answer addressed to the user. */
    static final Pattern REASONING_ANYWHERE = Pattern.compile(
            "\\b(the user|user's|user is|user wants|user asked|user says|my instructions|system prompt|i should respond|i will respond"
                    + "|i'll respond|respond to (the|this) user|not related to my (job|role|task))\\b",
            Pattern.CASE_INSENSITIVE);

    static boolean looksLikeReasoning(String text) {
        String t = text.strip();
        if (t.isEmpty()) return false;
        return REASONING_OPENING.matcher(t).find() || REASONING_ANYWHERE.matcher(t).find();
    }

    private enum State { PROBE, ANSWER, LEAKED, TOOL }

    private final Consumer<String> answer;
    private final Runnable retract;
    private State state = State.PROBE;
    private final StringBuilder probe = new StringBuilder();
    private final StringBuilder held = new StringBuilder();
    private final StringBuilder emitted = new StringBuilder();
    private final StringBuilder leaked = new StringBuilder();
    private final StringBuilder tool = new StringBuilder();
    private boolean retracted;

    AnswerFilter(Consumer<String> answer, Runnable retract) {
        this.answer = answer;
        this.retract = retract;
    }

    /** True once enough reasoning has piled up that generation should stop and be redone. */
    boolean shouldStop() {
        return state == State.LEAKED && leaked.length() > LEAK_LIMIT;
    }

    void accept(String chunk) {
        if (chunk == null || chunk.isEmpty()) return;
        switch (state) {
            case TOOL -> tool.append(chunk);
            case LEAKED -> {
                leaked.append(chunk);
                int close = leaked.indexOf(THINK_CLOSE);
                if (close >= 0) {
                    String after = leaked.substring(close + THINK_CLOSE.length());
                    leaked.setLength(close);
                    state = State.PROBE;
                    probe.setLength(0);
                    accept(after);
                }
            }
            case PROBE -> {
                probe.append(chunk);
                String p = probe.toString();
                int close = p.indexOf(THINK_CLOSE);
                if (close >= 0) {
                    // Everything before a closing tag is reasoning, whatever it looks like.
                    leaked.append(p.substring(0, close).replace(THINK_OPEN, ""));
                    probe.setLength(0);
                    accept(p.substring(close + THINK_CLOSE.length()));
                    return;
                }
                if (!decided(p)) return;
                classify();
            }
            case ANSWER -> answerText(chunk);
        }
    }

    /** Enough text to judge: a finished first sentence or line, a tool call, or 160 characters. */
    private static final Pattern SENTENCE_END = Pattern.compile("[.!?:]\\s");

    private static boolean decided(String p) {
        String t = p.stripLeading();
        if (t.startsWith(TOOL_OPEN) || t.length() >= 160) return true;
        if (TOOL_OPEN.startsWith(t) || THINK_CLOSE.startsWith(t) || THINK_OPEN.startsWith(t)) return false;
        if (t.length() < 12) return false;
        return t.indexOf('\n') > 0 || SENTENCE_END.matcher(t).find();
    }

    private void classify() {
        String p = probe.toString();
        probe.setLength(0);
        String t = p.stripLeading();
        if (!t.startsWith(TOOL_OPEN) && looksLikeReasoning(t)) {
            state = State.LEAKED;
            leaked.append(t.replace(THINK_OPEN, ""));
            int close = leaked.indexOf(THINK_CLOSE);
            if (close >= 0) {
                String after = leaked.substring(close + THINK_CLOSE.length());
                leaked.setLength(close);
                state = State.PROBE;
                accept(after);
            }
            return;
        }
        state = State.ANSWER;
        answerText(p);
    }

    private void answerText(String text) {
        held.append(text);
        String h = held.toString();
        int at = h.indexOf(TOOL_OPEN);
        if (at >= 0) {
            push(h.substring(0, at));
            tool.append(h.substring(at));
            held.setLength(0);
            state = State.TOOL;
            return;
        }
        int close = h.indexOf(THINK_CLOSE);
        if (close >= 0) {
            // What streamed so far was reasoning after all: take it back.
            leaked.append(emitted).append(h, 0, close);
            if (!emitted.isEmpty()) retract.run();
            emitted.setLength(0);
            retracted = true;
            held.setLength(0);
            state = State.PROBE;
            accept(h.substring(close + THINK_CLOSE.length()));
            return;
        }
        int keep = heldSuffix(h);
        push(h.substring(0, h.length() - keep).replace(THINK_OPEN, ""));
        held.delete(0, h.length() - keep);
    }

    private void push(String text) {
        if (text.isEmpty()) return;
        if (emitted.isEmpty()) text = text.replaceFirst("^\\s+", "");
        if (text.isEmpty()) return;
        emitted.append(text);
        answer.accept(text);
    }

    /** Longest suffix that could still become {@code <tool_call>}, {@code <think>} or {@code </think>}. */
    static int heldSuffix(String s) {
        int best = 0;
        for (String tag : new String[] {TOOL_OPEN, THINK_OPEN, THINK_CLOSE}) {
            for (int n = Math.min(tag.length() - 1, s.length()); n > best; n--) {
                if (tag.startsWith(s.substring(s.length() - n))) {
                    best = n;
                    break;
                }
            }
        }
        return best;
    }

    /** End of the stream. */
    void finish() {
        if (state == State.PROBE && !probe.isEmpty()) {
            String t = probe.toString().strip();
            probe.setLength(0);
            if (looksLikeReasoning(t)) {
                state = State.LEAKED;
                leaked.append(t);
            } else {
                state = State.ANSWER;
                answerText(t);
            }
        }
        if (state == State.ANSWER && !held.isEmpty()) {
            push(held.toString().replace(THINK_OPEN, "").replace(THINK_CLOSE, ""));
            held.setLength(0);
        }
    }

    /** The streamed answer, or what replaces it when text had to be taken back. */
    String answer() {
        return emitted.toString().strip();
    }

    /** The answer contains reasoning, or there is no answer but there was reasoning: regenerate. */
    boolean needsAnswer() {
        String a = answer();
        if (state == State.TOOL) return false;
        return a.isEmpty() && !leaked.isEmpty() || !a.isEmpty() && REASONING_ANYWHERE.matcher(a).find();
    }

    boolean retracted() {
        return retracted;
    }

    String reasoning() {
        String a = answer();
        String r = leaked.toString().strip();
        if (!a.isEmpty() && REASONING_ANYWHERE.matcher(a).find()) r = (r + "\n" + a).strip();
        return r;
    }

    String toolText() {
        return tool.toString();
    }

    String state() {
        return state.name().toLowerCase(Locale.ROOT);
    }
}
