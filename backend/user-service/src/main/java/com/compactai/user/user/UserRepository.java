package com.compactai.user.user;

import java.time.Instant;
import java.util.Optional;

import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Plain-SQL access to the {@code users} table. */
@Repository
public class UserRepository {

    private static final RowMapper<User> ROW_MAPPER = (rs, rowNum) -> new User(
            rs.getLong("id"),
            rs.getString("email"),
            rs.getString("display_name"),
            rs.getString("password_hash"),
            rs.getString("affiliation"),
            Instant.parse(rs.getString("created_at")));

    private final JdbcClient jdbc;

    public UserRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public User insert(String email, String displayName, String passwordHash, String affiliation, Instant createdAt) {
        long id = jdbc.sql("""
                INSERT INTO users (email, display_name, password_hash, affiliation, created_at)
                VALUES (:email, :displayName, :passwordHash, :affiliation, :createdAt)
                RETURNING id
                """)
                .param("email", email)
                .param("displayName", displayName)
                .param("passwordHash", passwordHash)
                .param("affiliation", affiliation)
                .param("createdAt", createdAt.toString())
                .query(Long.class)
                .single();
        return new User(id, email, displayName, passwordHash, affiliation, createdAt);
    }

    public Optional<User> findByEmail(String email) {
        return jdbc.sql("SELECT * FROM users WHERE email = :email")
                .param("email", email)
                .query(ROW_MAPPER)
                .optional();
    }

    public Optional<User> findById(long id) {
        return jdbc.sql("SELECT * FROM users WHERE id = :id")
                .param("id", id)
                .query(ROW_MAPPER)
                .optional();
    }

    public boolean existsByEmail(String email) {
        return jdbc.sql("SELECT COUNT(*) FROM users WHERE email = :email")
                .param("email", email)
                .query(Long.class)
                .single() > 0;
    }

    public long count() {
        return jdbc.sql("SELECT COUNT(*) FROM users").query(Long.class).single();
    }

    public void touchLastLogin(long id, Instant at) {
        jdbc.sql("UPDATE users SET last_login_at = :at WHERE id = :id")
                .param("at", at.toString())
                .param("id", id)
                .update();
    }
}
