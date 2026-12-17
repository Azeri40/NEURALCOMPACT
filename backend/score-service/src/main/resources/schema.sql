CREATE TABLE IF NOT EXISTS scores (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    display_name TEXT    NOT NULL,
    game         TEXT    NOT NULL,
    points       INTEGER NOT NULL CHECK (points >= 0),
    efficiency   REAL    NOT NULL CHECK (efficiency BETWEEN 0 AND 1),
    created_at   TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scores_game_points ON scores (game, points DESC);
CREATE INDEX IF NOT EXISTS idx_scores_user_game ON scores (user_id, game);
