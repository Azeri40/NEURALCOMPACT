package com.compactai.research.model;

import java.util.Locale;
import java.util.Map;
import java.util.Set;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

/** Run and job states (identical vocabulary). */
public enum RunStatus {
    PENDING, QUEUED, RUNNING, COMPLETED, FAILED, CANCELLED, TIMEOUT, OUT_OF_MEMORY, UNKNOWN;

    public static final Set<RunStatus> ACTIVE = Set.of(PENDING, QUEUED, RUNNING);
    public static final Set<RunStatus> TERMINAL = Set.of(COMPLETED, FAILED, CANCELLED, TIMEOUT, OUT_OF_MEMORY);

    private static final Map<String, RunStatus> SYNONYMS = Map.ofEntries(
            Map.entry("done", COMPLETED), Map.entry("complete", COMPLETED), Map.entry("success", COMPLETED),
            Map.entry("succeeded", COMPLETED), Map.entry("finished", COMPLETED), Map.entry("error", FAILED),
            Map.entry("crashed", FAILED), Map.entry("canceled", CANCELLED), Map.entry("oom", OUT_OF_MEMORY),
            Map.entry("node_fail", FAILED), Map.entry("pd", QUEUED), Map.entry("r", RUNNING),
            Map.entry("submitted", PENDING));

    @JsonValue
    public String value() {
        return name().toLowerCase(Locale.ROOT);
    }

    /** Strict parse of an API value (query parameters); {@code null} when unknown. */
    @JsonCreator
    public static RunStatus fromValue(String value) {
        if (value == null) return null;
        for (RunStatus s : values()) {
            if (s.value().equals(value)) return s;
        }
        throw new IllegalArgumentException("unknown status");
    }

    /** Map a recorded status string (meta.json, Slurm) to a state, or {@code null}. */
    public static RunStatus normalize(Object raw) {
        if (!(raw instanceof String text) || text.isBlank()) return null;
        String s = text.strip().toLowerCase(Locale.ROOT).replace(' ', '_');
        s = s.split("\\+", 2)[0]; // e.g. Slurm "CANCELLED+"
        if (s.startsWith("cancelled_by")) return CANCELLED;
        for (RunStatus status : values()) {
            if (status.value().equals(s)) return status;
        }
        return SYNONYMS.get(s);
    }
}
