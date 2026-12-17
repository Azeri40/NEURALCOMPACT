package com.compactai.score.score;

import java.time.Instant;

/** A player's best round in a game, ranked against everyone else. */
public record LeaderboardEntry(int rank, long userId, String displayName, int points, double efficiency, Instant achievedAt) {
}
