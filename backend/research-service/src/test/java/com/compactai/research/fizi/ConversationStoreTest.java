package com.compactai.research.fizi;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.file.Path;
import java.util.Map;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.compactai.common.persistence.SqliteDataSourceFactory;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.zaxxer.hikari.HikariDataSource;

class ConversationStoreTest {

    @TempDir Path dir;
    HikariDataSource ds;
    ConversationStore store;

    @BeforeEach
    void setUp() {
        ds = SqliteDataSourceFactory.create(dir.resolve("fizi.db"), "fizi-test");
        store = new ConversationStore(ds, new ObjectMapper(), 3);
    }

    @AfterEach
    void tearDown() {
        ds.close();
    }

    @Test
    void persistsMessagesInOrderWithMeta() {
        var conv = store.create("client:a", "DIBL");
        store.append("client:a", conv.id(), "user", "What is DIBL?", Map.of());
        store.append("client:a", conv.id(), "assistant", "Drain-induced barrier lowering.", Map.of("answer_trust", "no_numbers"));
        var thread = store.get("client:a", conv.id());
        assertThat(thread.messages()).extracting(ConversationStore.Message::role).containsExactly("user", "assistant");
        assertThat(thread.messages().get(1).meta()).containsEntry("answer_trust", "no_numbers");
        assertThat(store.list("client:a")).hasSize(1).first().satisfies(c -> assertThat(c.messageCount()).isEqualTo(2));
    }

    @Test
    void ownersCannotSeeEachOthersConversations() {
        var conv = store.create("client:a", "private");
        assertThat(store.list("client:b")).isEmpty();
        assertThatThrownBy(() -> store.get("client:b", conv.id())).isInstanceOf(RuntimeException.class);
        assertThatThrownBy(() -> store.append("client:b", conv.id(), "user", "hi", Map.of())).isInstanceOf(RuntimeException.class);
    }

    @Test
    void retryDropsOnlyTheLastAssistantMessage() {
        var conv = store.create("client:a", "t");
        store.append("client:a", conv.id(), "user", "q", Map.of());
        store.append("client:a", conv.id(), "assistant", "a", Map.of());
        assertThat(store.dropLastAssistant("client:a", conv.id())).isTrue();
        assertThat(store.get("client:a", conv.id()).messages()).extracting(ConversationStore.Message::role).containsExactly("user");
    }

    @Test
    void survivesReopeningTheDatabase() {
        var conv = store.create("client:a", "kept");
        store.append("client:a", conv.id(), "user", "persist me", Map.of());
        ds.close();
        ds = SqliteDataSourceFactory.create(dir.resolve("fizi.db"), "fizi-test-2");
        store = new ConversationStore(ds, new ObjectMapper(), 3);
        assertThat(store.get("client:a", conv.id()).messages()).extracting(ConversationStore.Message::content).containsExactly("persist me");
    }
}
