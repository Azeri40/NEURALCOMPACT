package com.compactai.research.storage;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/** Masks tokens, keys and secret URLs in free text and JSON-like data (logs, tool traces, configs). */
public final class Redactor {

    public static final String REDACTED = "[REDACTED]";
    private static final Pattern SECRET_KEY_NAMES = Pattern.compile(
            "(token|secret|password|passwd|api[_-]?key|private[_-]?key|authorization|credential)", Pattern.CASE_INSENSITIVE);

    private record Rule(Pattern pattern, String replacement) {}

    private static final List<Rule> RULES = List.of(
            new Rule(Pattern.compile("([?&](?:token|access_token|api_key|key)=)[^&\\s\"']+", Pattern.CASE_INSENSITIVE), "$1" + REDACTED),
            new Rule(Pattern.compile("(Authorization:\\s*(?:Bearer|token)\\s+)\\S+", Pattern.CASE_INSENSITIVE), "$1" + REDACTED),
            new Rule(Pattern.compile("\\b(?:Bearer|token)\\s+[A-Za-z0-9._\\-]{16,}", Pattern.CASE_INSENSITIVE), REDACTED),
            new Rule(Pattern.compile("(PrivateKey\\s*=\\s*)\\S+", Pattern.CASE_INSENSITIVE), "$1" + REDACTED),
            new Rule(Pattern.compile("-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", Pattern.DOTALL), REDACTED),
            new Rule(Pattern.compile("\\bsk-[A-Za-z0-9_\\-]{16,}\\b"), REDACTED),
            new Rule(Pattern.compile("\\bgh[pousr]_[A-Za-z0-9]{20,}\\b"), REDACTED),
            new Rule(Pattern.compile("\\b(?:\\d{1,3}\\.){3}\\d{1,3}(?::\\d+)?/\\S*\\?token=\\S+"), REDACTED),
            new Rule(Pattern.compile("((?:COMPACTAI_)?[A-Z_]*(?:TOKEN|SECRET|API_KEY|PASSWORD)\\s*[=:]\\s*)\\S+"), "$1" + REDACTED),
            new Rule(Pattern.compile("\\b((?:access_|api_|auth_|jupyter_)?(?:token|secret|password|passwd|api_key)\\s*[=:]\\s*)(?!\\[REDACTED\\])[^\\s&\"',;]+",
                    Pattern.CASE_INSENSITIVE), "$1" + REDACTED));

    private Redactor() {}

    public static String text(String text) {
        if (text == null) return null;
        String out = text;
        for (Rule rule : RULES) {
            out = rule.pattern().matcher(out).replaceAll(rule.replacement()); // only $ and \ are special here
        }
        return out;
    }

    @SuppressWarnings("unchecked")
    public static Object obj(Object value) {
        return obj(value, 0);
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> map(Map<String, Object> value) {
        return (Map<String, Object>) obj(value, 0);
    }

    private static Object obj(Object value, int depth) {
        if (depth > 12) return "[TRUNCATED]";
        if (value instanceof Map<?, ?> map) {
            Map<String, Object> out = new LinkedHashMap<>();
            for (Map.Entry<?, ?> e : map.entrySet()) {
                String key = String.valueOf(e.getKey());
                Object item = e.getValue();
                if (SECRET_KEY_NAMES.matcher(key).find() && !(item instanceof Map) && !(item instanceof List)) {
                    out.put(key, REDACTED);
                } else {
                    out.put(key, obj(item, depth + 1));
                }
            }
            return out;
        }
        if (value instanceof List<?> list) {
            List<Object> out = new ArrayList<>();
            for (int i = 0; i < Math.min(list.size(), 1000); i++) out.add(obj(list.get(i), depth + 1));
            return out;
        }
        if (value instanceof String s) return text(s);
        return value;
    }
}
