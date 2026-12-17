package com.compactai.research.knowledge;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.compactai.research.web.ApiProblem;

/**
 * Exact row lookups in a materials CSV, for Fizi's {@code query_dataset} tool: equality filters with
 * a relative tolerance for numbers, a column projection and a row limit. Values are returned as
 * written in the file; nothing is interpolated or estimated.
 */
public final class DatasetQuery {

    static final int MAX_ROWS = 40;
    static final long MAX_BYTES = 64L * 1024 * 1024;

    private DatasetQuery() {}

    public static Map<String, Object> run(Path csv, Map<String, Object> filters, List<String> columns, int limit) {
        limit = Math.max(1, Math.min(MAX_ROWS, limit));
        if (!csv.getFileName().toString().toLowerCase(java.util.Locale.ROOT).endsWith(".csv")) {
            throw ApiProblem.invalidInput("Only CSV datasets can be queried row by row; use describe_dataset for this one.");
        }
        try {
            if (Files.size(csv) > MAX_BYTES) throw ApiProblem.artifactTooLarge("Dataset too large to query.");
        } catch (IOException e) {
            throw ApiProblem.notFound("Dataset file not readable.");
        }
        try (BufferedReader r = Files.newBufferedReader(csv, StandardCharsets.UTF_8)) {
            String headerLine = r.readLine();
            if (headerLine == null) throw ApiProblem.corrupt("Empty dataset.");
            if (headerLine.startsWith("﻿")) headerLine = headerLine.substring(1);
            List<String> header = List.of(headerLine.split(",", -1)).stream().map(String::strip).toList();
            Map<Integer, String> want = new LinkedHashMap<>();
            for (var e : filters.entrySet()) {
                int i = header.indexOf(e.getKey());
                if (i < 0) throw ApiProblem.invalidInput("Unknown column '" + e.getKey() + "'. Columns: " + String.join(", ", header));
                want.put(i, String.valueOf(e.getValue()).strip());
            }
            List<Integer> proj = new ArrayList<>();
            for (String c : columns == null || columns.isEmpty() ? header : columns) {
                int i = header.indexOf(c);
                if (i < 0) throw ApiProblem.invalidInput("Unknown column '" + c + "'. Columns: " + String.join(", ", header));
                proj.add(i);
            }
            List<Map<String, String>> rows = new ArrayList<>();
            int matched = 0;
            String line;
            while ((line = r.readLine()) != null) {
                String[] cells = line.split(",", -1);
                if (cells.length != header.size()) continue;
                boolean ok = true;
                for (var w : want.entrySet()) {
                    if (!same(cells[w.getKey()].strip(), w.getValue())) {
                        ok = false;
                        break;
                    }
                }
                if (!ok) continue;
                matched++;
                if (rows.size() < limit) {
                    Map<String, String> row = new LinkedHashMap<>();
                    for (int i : proj) row.put(header.get(i), cells[i].strip());
                    rows.add(row);
                }
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("columns", proj.stream().map(header::get).toList());
            out.put("matched_rows", matched);
            out.put("returned_rows", rows.size());
            out.put("rows", rows);
            return out;
        } catch (IOException e) {
            throw ApiProblem.notFound("Dataset file not readable.");
        }
    }

    static boolean same(String cell, String want) {
        if (cell.equals(want)) return true;
        try {
            double a = Double.parseDouble(cell);
            double b = Double.parseDouble(want);
            return a == b || Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b));
        } catch (NumberFormatException e) {
            return false;
        }
    }
}
