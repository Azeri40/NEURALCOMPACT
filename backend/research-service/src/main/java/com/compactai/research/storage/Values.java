package com.compactai.research.storage;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeParseException;
import java.util.Date;
import java.util.Map;

/** Conversions that never invent a value: anything non-finite, non-numeric or absent becomes {@code null}. */
public final class Values {

    private Values() {}

    public static Double finiteOrNull(Object value) {
        if (value == null || value instanceof Boolean) return null;
        double number;
        if (value instanceof Number n) {
            number = n.doubleValue();
        } else if (value instanceof String s) {
            String t = s.strip();
            if (t.isEmpty()) return null;
            try {
                number = Double.parseDouble(t);
            } catch (NumberFormatException e) {
                return null;
            }
        } else {
            return null;
        }
        return Double.isFinite(number) ? number : null;
    }

    /** An integral JSON number that is not a boolean (Python: {@code isinstance(x, int) and not bool}). */
    public static Long integral(Object value) {
        if (value instanceof Integer || value instanceof Long || value instanceof Short || value instanceof java.math.BigInteger) {
            return ((Number) value).longValue();
        }
        return null;
    }

    public static Integer smallInt(Object value) {
        Long l = integral(value);
        return l == null || l > Integer.MAX_VALUE || l < Integer.MIN_VALUE ? null : l.intValue();
    }

    public static String str(Object value) {
        return str(value, 200);
    }

    public static String str(Object value, int max) {
        if (value == null || value instanceof Map || value instanceof Iterable) return null;
        String text = String.valueOf(value).strip();
        if (text.isEmpty()) return null;
        return text.length() > max ? text.substring(0, max) : text;
    }

    /** First non-null, non-empty value among {@code keys}. */
    public static Object first(Map<String, Object> map, String... keys) {
        for (String key : keys) {
            Object v = map.get(key);
            if (v != null && !"".equals(v)) return v;
        }
        return null;
    }

    /** ISO-8601 strings, UNIX timestamps or YAML dates; {@code null} when absent or invalid. */
    public static OffsetDateTime dateTime(Object value) {
        if (value == null || value instanceof Boolean) return null;
        try {
            if (value instanceof Number n) {
                return Instant.ofEpochMilli(Math.round(n.doubleValue() * 1000)).atOffset(ZoneOffset.UTC);
            }
            if (value instanceof Date d) return d.toInstant().atOffset(ZoneOffset.UTC);
            if (value instanceof String s && !s.isBlank()) {
                String text = s.strip().replace("Z", "+00:00");
                try {
                    return OffsetDateTime.parse(text);
                } catch (DateTimeParseException e) {
                    try {
                        return LocalDateTime.parse(text).atOffset(ZoneOffset.UTC);
                    } catch (DateTimeParseException e2) {
                        return LocalDate.parse(text).atStartOfDay().atOffset(ZoneOffset.UTC);
                    }
                }
            }
        } catch (DateTimeParseException | ArithmeticException e) {
            return null;
        }
        return null;
    }
}
