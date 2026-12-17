package com.compactai.score.score;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
public class ScoreRepository {

    private static final RowMapper<Score> SCORE = (rs, rowNum) -> new Score(
            rs.getLong("id"),
            rs.getLong("user_id"),
            rs.getString("display_name"),
            rs.getString("game"),
            rs.getInt("points"),
            rs.getDouble("efficiency"),
            Instant.parse(rs.getString("created_at")));

    private static final RowMapper<LeaderboardEntry> ENTRY = (rs, rowNum) -> new LeaderboardEntry(
            rs.getInt("rank"),
            rs.getLong("user_id"),
            rs.getString("display_name"),
            rs.getInt("points"),
            rs.getDouble("efficiency"),
            Instant.parse(rs.getString("created_at")));

    private final JdbcClient jdbc;

    public ScoreRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public Score insert(long userId, String displayName, String game, int points, double efficiency, Instant createdAt) {
        long id = jdbc.sql("""
                INSERT INTO scores (user_id, display_name, game, points, efficiency, created_at)
                VALUES (:userId, :displayName, :game, :points, :efficiency, :createdAt)
                RETURNING id
                """)
                .param("userId", userId)
                .param("displayName", displayName)
                .param("game", game)
                .param("points", points)
                .param("efficiency", efficiency)
                .param("createdAt", createdAt.toString())
                .query(Long.class)
                .single();
        return new Score(id, userId, displayName, game, points, efficiency, createdAt);
    }

    /** Each player's single best round, highest first; earlier rounds win ties. */
    public List<LeaderboardEntry> leaderboard(String game, int limit) {
        return jdbc.sql("""
                WITH best AS (
                    SELECT s.*,
                           ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY points DESC, created_at ASC) AS pick
                    FROM scores s
                    WHERE game = :game
                )
                SELECT RANK() OVER (ORDER BY points DESC) AS rank,
                       user_id, display_name, points, efficiency, created_at
                FROM best
                WHERE pick = 1
                ORDER BY points DESC, created_at ASC
                LIMIT :limit
                """)
                .param("game", game)
                .param("limit", limit)
                .query(ENTRY)
                .list();
    }

    public Optional<Score> personalBest(long userId, String game) {
        return jdbc.sql("""
                SELECT * FROM scores
                WHERE user_id = :userId AND game = :game
                ORDER BY points DESC, created_at ASC
                LIMIT 1
                """)
                .param("userId", userId)
                .param("game", game)
                .query(SCORE)
                .optional();
    }

    /** 1-based position the given points would take among players' best rounds. */
    public int rankOf(String game, int points) {
        Integer better = jdbc.sql("""
                SELECT COUNT(*) FROM (
                    SELECT MAX(points) AS best FROM scores WHERE game = :game GROUP BY user_id
                ) WHERE best > :points
                """)
                .param("game", game)
                .param("points", points)
                .query(Integer.class)
                .single();
        return better + 1;
    }
}
