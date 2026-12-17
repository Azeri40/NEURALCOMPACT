package com.compactai.research.storage;

import java.util.ArrayList;
import java.util.List;

import com.compactai.research.web.ApiProblem;

/** Minimal RFC 4180 reader (quoted fields, doubled quotes, CRLF/LF). Bounded by record count. */
final class Csv {

    private Csv() {}

    static List<List<String>> parse(String text, int maxRecords) {
        List<List<String>> records = new ArrayList<>();
        List<String> record = new ArrayList<>();
        StringBuilder field = new StringBuilder();
        boolean quoted = false;
        boolean fieldStarted = false;
        int i = 0;
        int n = text.length();
        while (i < n) {
            char c = text.charAt(i);
            if (quoted) {
                if (c == '"') {
                    if (i + 1 < n && text.charAt(i + 1) == '"') {
                        field.append('"');
                        i += 2;
                        continue;
                    }
                    quoted = false;
                } else {
                    field.append(c);
                }
                i++;
                continue;
            }
            if (c == '"' && field.isEmpty() && !fieldStarted) {
                quoted = true;
                fieldStarted = true;
            } else if (c == ',') {
                record.add(field.toString());
                field.setLength(0);
                fieldStarted = false;
            } else if (c == '\n' || c == '\r') {
                record.add(field.toString());
                field.setLength(0);
                fieldStarted = false;
                if (!(record.size() == 1 && record.getFirst().isEmpty())) records.add(record);
                else records.add(List.of());
                record = new ArrayList<>();
                if (c == '\r' && i + 1 < n && text.charAt(i + 1) == '\n') i++;
                if (records.size() >= maxRecords) return trimEmpty(records);
            } else {
                field.append(c);
                fieldStarted = true;
            }
            i++;
        }
        if (quoted) throw ApiProblem.corrupt("CSV artifact has an unterminated quoted field.");
        if (fieldStarted || !field.isEmpty() || !record.isEmpty()) {
            record.add(field.toString());
            records.add(record);
        }
        return trimEmpty(records);
    }

    private static List<List<String>> trimEmpty(List<List<String>> records) {
        // Drop leading blank lines so the first record is the header (as Python's csv module does).
        int start = 0;
        while (start < records.size() && records.get(start).isEmpty()) start++;
        return start == 0 ? records : records.subList(start, records.size());
    }
}
