package com.compactai.research.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import com.compactai.research.model.Dto.GroundingReport;
import com.compactai.research.model.Dto.MetricValue;
import com.compactai.research.model.Dto.ResultCard;

/**
 * Number grounding (PDF §13.4): every number in an answer is checked against the tool observations
 * of the request, the deterministic result cards and the user's question. Any unmatched number
 * marks the answer {@code contains_unverified_numbers}, and the UI labels the prose accordingly.
 */
public final class Grounding {

    static final Pattern NUMBER = Pattern.compile("(?<![\\w.])[-+−]?(?:\\d+(?:[.,]\\d+)?|\\.\\d+)(?:[eE][-+−]?\\d+)?(?!\\w)");
    static final Pattern RUN_ID_LIKE = Pattern.compile("[A-Za-z0-9_][A-Za-z0-9_.\\-]*-\\d{8}-\\d{4,6}-[0-9a-f]{7,40}");
    static final double REL_TOLERANCE = 0.005; // display rounding (0.5 %)
    static final double SCALED_TOLERANCE = 0.0005; // unit-rescaled matches (0.05 %)
    static final double[] SCALES = {1.0, 100.0, 0.01, 1000.0, 0.001}; // fraction↔%, V↔mV, s↔ms

    private Grounding() {}

    static Double parseNumber(String text) {
        try {
            double v = Double.parseDouble(text.replace('−', '-').replace(',', '.'));
            return Double.isFinite(v) ? v : null;
        } catch (NumberFormatException e) {
            return null;
        }
    }

    /** "2.36 \\times 10^{-5}", "1.48×10⁻⁶" and similar typeset forms, rewritten as 2.36e-5 before extraction. */
    static final Pattern TYPESET = Pattern.compile(
            "([-+−]?\\d+(?:\\.\\d+)?)\\s*(?:\\\\times|\\\\cdot|×|·)\\s*10\\s*(?:\\^\\s*\\{?\\s*([-+−]?\\d+)\\s*\\}?|([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))");
    private static final String SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹";

    static String untypeset(String text) {
        Matcher m = TYPESET.matcher(text);
        StringBuilder out = new StringBuilder();
        while (m.find()) {
            String exp = m.group(2);
            if (exp == null) {
                StringBuilder e = new StringBuilder();
                for (char c : m.group(3).toCharArray()) e.append(c == '⁻' ? '-' : c == '⁺' ? '+' : (char) ('0' + SUPERSCRIPTS.indexOf(c)));
                exp = e.toString();
            }
            m.appendReplacement(out, Matcher.quoteReplacement(m.group(1) + "e" + exp.replace('−', '-')));
        }
        m.appendTail(out);
        return out.toString();
    }

    /** Numbers in free text, excluding digits that are part of run identifiers. */
    public static List<String> extractNumbers(String text) {
        String stripped = RUN_ID_LIKE.matcher(untypeset(text)).replaceAll(" ");
        List<String> out = new ArrayList<>();
        Matcher m = NUMBER.matcher(stripped);
        while (m.find()) out.add(m.group());
        return out;
    }

    /** All numeric values (and list lengths) inside observations, including numbers in strings. */
    public static void collect(Object value, List<Double> out, int depth) {
        if (depth > 10 || out.size() > 50_000 || value == null || value instanceof Boolean) return;
        if (value instanceof Number n) {
            double d = n.doubleValue();
            if (Double.isFinite(d)) out.add(d);
        } else if (value instanceof String s) {
            for (String token : extractNumbers(s.length() > 5000 ? s.substring(0, 5000) : s)) {
                Double d = parseNumber(token);
                if (d != null) out.add(d);
            }
        } else if (value instanceof Map<?, ?> map) {
            for (Object item : map.values()) collect(item, out, depth + 1);
        } else if (value instanceof List<?> list) {
            out.add((double) list.size());
            for (Object item : list.subList(0, Math.min(list.size(), 2000))) collect(item, out, depth + 1);
        }
    }

    /** True if {@code number} is a recorded value, allowing for display rounding. */
    public static boolean isGrounded(double number, List<Double> evidence) {
        for (double observed : evidence) {
            if (number == observed || Math.abs(number - observed) <= Math.max(1e-15, REL_TOLERANCE * Math.abs(observed))) return true;
            if (observed != 0 && number != 0 && sameWhenRounded(number, observed)) return true;
            for (int i = 1; i < SCALES.length; i++) {
                double target = observed * SCALES[i];
                if (Math.abs(number - target) <= Math.max(1e-15, SCALED_TOLERANCE * Math.abs(target))) return true;
            }
        }
        return false;
    }

    static boolean sameWhenRounded(double shown, double recorded) {
        String text = new BigDecimal(shown).round(new java.math.MathContext(15)).stripTrailingZeros().toPlainString();
        if (String.valueOf(shown).contains("E") || !text.contains(".")) return false;
        int decimals = text.length() - text.indexOf('.') - 1;
        return BigDecimal.valueOf(recorded).setScale(decimals, RoundingMode.HALF_EVEN).doubleValue() == shown;
    }

    public static GroundingReport ground(String answer, String question, List<Object> observations, List<ResultCard> cards) {
        if (answer == null || answer.isEmpty()) return GroundingReport.empty();
        List<Double> evidence = new ArrayList<>();
        for (Object o : observations) collect(o, evidence, 0);
        for (ResultCard card : cards) {
            for (MetricValue m : card.metrics()) {
                for (Double v : new Double[] {m.value(), m.referenceValue(), m.absError(), m.relError()}) if (v != null) evidence.add(v);
            }
        }
        collect(question, evidence, 0);
        List<String> grounded = new ArrayList<>();
        List<String> ungrounded = new ArrayList<>();
        List<String> tokens = extractNumbers(answer);
        for (String token : tokens) {
            Double n = parseNumber(token);
            if (n != null && isGrounded(n, evidence)) grounded.add(token);
            else ungrounded.add(token);
        }
        return new GroundingReport(tokens.size(), grounded, ungrounded, null);
    }
}
