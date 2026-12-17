package com.compactai.user;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

@SpringBootTest
@AutoConfigureMockMvc
class AuthFlowTest {

    /** Under target/ rather than @TempDir: Windows cannot delete a SQLite file the cached context still holds open. */
    static final Path dataDir = Path.of("target", "test-data", UUID.randomUUID().toString()).toAbsolutePath();

    @DynamicPropertySource
    static void storage(DynamicPropertyRegistry registry) {
        registry.add("compactai.storage.data-dir", () -> dataDir.toString());
    }

    @Autowired
    MockMvc mvc;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    ObjectMapper json;

    @Test
    void registrationIsStoredInSqlAndAppendedToTheLedgerFile() throws Exception {
        register("Ada Lovelace", "Ada@Example.com", "analytical-engine", "AI Academy")
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.token").isNotEmpty())
                .andExpect(jsonPath("$.user.email").value("ada@example.com"))
                .andExpect(jsonPath("$.user.passwordHash").doesNotExist());

        String storedHash = jdbc.sql("SELECT password_hash FROM users WHERE email = 'ada@example.com'")
                .query(String.class).single();
        assertThat(storedHash).startsWith("$2").doesNotContain("analytical-engine");

        List<String> ledger = Files.readAllLines(dataDir.resolve("registrations.csv"));
        assertThat(ledger.getFirst()).isEqualTo("id,registered_at,display_name,email,affiliation");
        assertThat(ledger).anySatisfy(line -> assertThat(line).contains("Ada Lovelace,ada@example.com,AI Academy"));
        assertThat(String.join("\n", ledger)).doesNotContain("analytical-engine");
    }

    @Test
    void duplicateEmailIsRejectedAndNotWrittenTwice() throws Exception {
        register("Grace", "grace@example.com", "cobol-forever", null).andExpect(status().isCreated());
        register("Grace Again", "GRACE@example.com", "cobol-forever", null)
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.message").value("An account with this email already exists"));

        long lines = Files.readAllLines(dataDir.resolve("registrations.csv")).stream()
                .filter(l -> l.contains("grace@example.com")).count();
        assertThat(lines).isEqualTo(1);
    }

    @Test
    void loginReturnsATokenThatIdentifiesTheUser() throws Exception {
        register("Linus", "linus@example.com", "penguins-rule", null).andExpect(status().isCreated());

        String body = mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"linus@example.com\",\"password\":\"penguins-rule\"}"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        String token = json.readTree(body).get("token").asText();

        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.displayName").value("Linus"));

        mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"linus@example.com\",\"password\":\"wrong-password\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void invalidInputReportsFieldErrors() throws Exception {
        register("", "not-an-email", "short", null)
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.fields.email").exists())
                .andExpect(jsonPath("$.fields.password").exists())
                .andExpect(jsonPath("$.fields.displayName").exists());
    }

    private org.springframework.test.web.servlet.ResultActions register(String name, String email, String password,
            String affiliation) throws Exception {
        JsonNode payload = json.createObjectNode()
                .put("displayName", name)
                .put("email", email)
                .put("password", password)
                .put("affiliation", affiliation);
        return mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON).content(payload.toString()));
    }
}
