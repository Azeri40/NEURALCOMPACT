package com.compactai.research.fizi;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import javax.sql.DataSource;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;

import com.compactai.research.web.ApiProblem;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Fizi conversations, persisted in {@code fizi.db} (SQLite) in the local data folder next to
 * users.db. Every query is scoped by owner, so one caller can never read another's history.
 */
public class ConversationStore {

    public record Conversation(String id, String title, OffsetDateTime createdAt, OffsetDateTime updatedAt, int messageCount) {}

    public record Message(String id, String role, String content, Map<String, Object> meta, OffsetDateTime createdAt) {}

    public record Thread(Conversation conversation, List<Message> messages) {}

    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final int maxConversations;

    public ConversationStore(DataSource dataSource, ObjectMapper mapper, int maxConversations) {
        this.jdbc = new JdbcTemplate(dataSource);
        this.mapper = mapper;
        this.maxConversations = maxConversations;
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS fizi_conversations (
                    id TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL)""");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS fizi_messages (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    conversation_id TEXT NOT NULL REFERENCES fizi_conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    meta TEXT,
                    created_at TEXT NOT NULL)""");
        jdbc.execute("CREATE INDEX IF NOT EXISTS ix_fizi_conv_owner ON fizi_conversations(owner, updated_at)");
        jdbc.execute("CREATE INDEX IF NOT EXISTS ix_fizi_msg_conv ON fizi_messages(conversation_id, seq)");
    }

    private static String now() {
        return OffsetDateTime.now(ZoneOffset.UTC).toString();
    }

    private final RowMapper<Conversation> conversationRow = (rs, i) -> new Conversation(rs.getString("id"), rs.getString("title"),
            OffsetDateTime.parse(rs.getString("created_at")), OffsetDateTime.parse(rs.getString("updated_at")), rs.getInt("n"));

    public List<Conversation> list(String owner) {
        return jdbc.query("""
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       (SELECT COUNT(*) FROM fizi_messages m WHERE m.conversation_id = c.id) AS n
                FROM fizi_conversations c WHERE c.owner = ? ORDER BY c.updated_at DESC LIMIT 100""", conversationRow, owner);
    }

    public Conversation create(String owner, String title) {
        Integer count = jdbc.queryForObject("SELECT COUNT(*) FROM fizi_conversations WHERE owner = ?", Integer.class, owner);
        if (count != null && count >= maxConversations) {
            // keep storage bounded: drop the oldest conversation of this owner
            jdbc.update("DELETE FROM fizi_messages WHERE conversation_id IN (SELECT id FROM fizi_conversations WHERE owner = ? ORDER BY updated_at ASC LIMIT 1)", owner);
            jdbc.update("DELETE FROM fizi_conversations WHERE id IN (SELECT id FROM fizi_conversations WHERE owner = ? ORDER BY updated_at ASC LIMIT 1)", owner);
        }
        String id = "conv-" + UUID.randomUUID().toString().replace("-", "");
        String ts = now();
        String clean = title == null || title.isBlank() ? "New conversation" : title.strip();
        jdbc.update("INSERT INTO fizi_conversations (id, owner, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                id, owner, clean.length() > 80 ? clean.substring(0, 80) : clean, ts, ts);
        return get(owner, id).conversation();
    }

    public Thread get(String owner, String id) {
        List<Conversation> found = jdbc.query("""
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       (SELECT COUNT(*) FROM fizi_messages m WHERE m.conversation_id = c.id) AS n
                FROM fizi_conversations c WHERE c.owner = ? AND c.id = ?""", conversationRow, owner, id);
        if (found.isEmpty()) throw ApiProblem.notFound("Conversation not found.");
        List<Message> messages = jdbc.query("SELECT id, role, content, meta, created_at FROM fizi_messages WHERE conversation_id = ? ORDER BY seq",
                (rs, i) -> new Message(rs.getString("id"), rs.getString("role"), rs.getString("content"), meta(rs.getString("meta")),
                        OffsetDateTime.parse(rs.getString("created_at"))), id);
        return new Thread(found.getFirst(), messages);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> meta(String json) {
        if (json == null) return Map.of();
        try {
            return mapper.readValue(json, Map.class);
        } catch (JsonProcessingException e) {
            return Map.of();
        }
    }

    public Message append(String owner, String conversationId, String role, String content, Map<String, Object> meta) {
        get(owner, conversationId); // ownership check
        String id = "msg-" + UUID.randomUUID().toString().replace("-", "");
        String ts = now();
        String metaJson;
        try {
            metaJson = meta == null || meta.isEmpty() ? null : mapper.writeValueAsString(meta);
        } catch (JsonProcessingException e) {
            metaJson = null;
        }
        jdbc.update("INSERT INTO fizi_messages (id, conversation_id, role, content, meta, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                id, conversationId, role, content, metaJson, ts);
        jdbc.update("UPDATE fizi_conversations SET updated_at = ? WHERE id = ?", ts, conversationId);
        return new Message(id, role, content, meta == null ? Map.of() : meta, OffsetDateTime.parse(ts));
    }

    public void rename(String owner, String conversationId, String title) {
        String clean = title.strip();
        jdbc.update("UPDATE fizi_conversations SET title = ? WHERE owner = ? AND id = ?",
                clean.length() > 80 ? clean.substring(0, 80) : clean, owner, conversationId);
    }

    /** Removes the trailing assistant message (used by "retry"); returns true if one was removed. */
    public boolean dropLastAssistant(String owner, String conversationId) {
        Thread thread = get(owner, conversationId);
        if (thread.messages().isEmpty()) return false;
        Message last = thread.messages().getLast();
        if (!"assistant".equals(last.role())) return false;
        jdbc.update("DELETE FROM fizi_messages WHERE id = ?", last.id());
        return true;
    }

    public void delete(String owner, String conversationId) {
        get(owner, conversationId);
        jdbc.update("DELETE FROM fizi_messages WHERE conversation_id = ?", conversationId);
        jdbc.update("DELETE FROM fizi_conversations WHERE owner = ? AND id = ?", owner, conversationId);
    }
}
