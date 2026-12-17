package com.compactai.score;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.file.Path;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

import com.compactai.common.security.AuthenticatedUser;
import com.compactai.common.security.JwtService;

@SpringBootTest
@AutoConfigureMockMvc
class LeaderboardTest {

    static final Path dataDir = Path.of("target", "test-data", UUID.randomUUID().toString()).toAbsolutePath();

    @DynamicPropertySource
    static void storage(DynamicPropertyRegistry registry) {
        registry.add("compactai.storage.data-dir", () -> dataDir.toString());
    }

    @Autowired
    MockMvc mvc;

    @Autowired
    JwtService jwt;

    @Test
    void leaderboardKeepsEachPlayersBestRound() throws Exception {
        String ada = token(1, "Ada");
        String grace = token(2, "Grace");

        submit(ada, 420).andExpect(status().isCreated()).andExpect(jsonPath("$.personalBest").value(true));
        submit(ada, 300).andExpect(jsonPath("$.personalBest").value(false)).andExpect(jsonPath("$.bestPoints").value(420));
        submit(grace, 900).andExpect(jsonPath("$.rank").value(1));

        mvc.perform(get("/api/scores/gate-keeper/leaderboard"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(2))
                .andExpect(jsonPath("$[0].displayName").value("Grace"))
                .andExpect(jsonPath("$[1].displayName").value("Ada"))
                .andExpect(jsonPath("$[1].points").value(420))
                .andExpect(jsonPath("$[1].rank").value(2));

        mvc.perform(get("/api/scores/gate-keeper/me").header("Authorization", "Bearer " + ada))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.points").value(420));
    }

    @Test
    void submittingRequiresAValidToken() throws Exception {
        mvc.perform(post("/api/scores").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"game\":\"gate-keeper\",\"points\":10,\"efficiency\":0.5}"))
                .andExpect(status().isUnauthorized());
        submit("not-a-token", 10).andExpect(status().isUnauthorized());
    }

    @Test
    void rejectsImpossibleScores() throws Exception {
        mvc.perform(post("/api/scores").header("Authorization", "Bearer " + token(3, "Eve"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"game\":\"gate-keeper\",\"points\":-5,\"efficiency\":3}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.fields.points").exists())
                .andExpect(jsonPath("$.fields.efficiency").exists());
    }

    private String token(long id, String name) {
        return jwt.issue(new AuthenticatedUser(id, name.toLowerCase() + "@example.com", name));
    }

    private ResultActions submit(String token, int points) throws Exception {
        return mvc.perform(post("/api/scores").header("Authorization", "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"game\":\"gate-keeper\",\"points\":" + points + ",\"efficiency\":0.6}"));
    }
}
