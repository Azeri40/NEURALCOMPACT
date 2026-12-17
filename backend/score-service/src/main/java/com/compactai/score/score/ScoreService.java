package com.compactai.score.score;

import java.time.Clock;
import java.util.List;
import java.util.Optional;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.compactai.common.security.AuthenticatedUser;

@Service
public class ScoreService {

    private final ScoreRepository scores;
    private final Clock clock;

    public ScoreService(ScoreRepository scores, Clock clock) {
        this.scores = scores;
        this.clock = clock;
    }

    /** Records a round and reports whether it beat the player's previous best. */
    @Transactional
    public SubmissionResult submit(AuthenticatedUser player, String game, int points, double efficiency) {
        Optional<Score> previousBest = scores.personalBest(player.id(), game);
        Score saved = scores.insert(player.id(), player.displayName(), game, points, efficiency, clock.instant());
        boolean personalBest = previousBest.map(best -> points > best.points()).orElse(true);
        int bestPoints = personalBest ? points : previousBest.get().points();
        return new SubmissionResult(saved, personalBest, bestPoints, scores.rankOf(game, bestPoints));
    }

    public List<LeaderboardEntry> leaderboard(String game, int limit) {
        return scores.leaderboard(game, limit);
    }

    public Optional<Score> personalBest(AuthenticatedUser player, String game) {
        return scores.personalBest(player.id(), game);
    }

    public record SubmissionResult(Score score, boolean personalBest, int bestPoints, int rank) {
    }
}
