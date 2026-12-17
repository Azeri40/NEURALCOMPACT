package com.compactai.score.score;

import java.time.Instant;

/**
 * One finished game round.
 *
 * @param efficiency share of spawned electrons that reached the drain, 0..1
 */
public record Score(long id, long userId, String displayName, String game, int points, double efficiency, Instant createdAt) {
}
