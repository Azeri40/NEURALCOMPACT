package com.compactai.research.web;

import static org.assertj.core.api.Assumptions.assumeThat;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.greaterThan;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.startsWith;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

/**
 * Contract tests against the development fixtures in {@code .compactai_dev} (created by
 * {@code tests/fixtures/dev_runs.py}; the launcher creates them on first start). They pin the
 * response shapes the frontend and the former Python API share.
 */
@SpringBootTest
@AutoConfigureMockMvc
class ApiContractTest {

    static final Path TEAM_DIR = Path.of("..", "..", ".compactai_dev").toAbsolutePath().normalize();
    static final String RUN = "_fixture-finfet_n-pcnn_hard-20261201-120000-aaaaaaa";
    static final String ACTIVE_RUN = "_fixture-finfet_n-pcnn_hard-20261214-101500-ccccccc";

    @Autowired MockMvc mvc;

    @BeforeAll
    static void fixturesPresent() {
        assumeThat(Files.isDirectory(TEAM_DIR.resolve("runs").resolve(RUN)))
                .as("development fixtures missing - run: python -c \"from tests.fixtures.dev_runs import make_dev_environment; make_dev_environment('.compactai_dev')\"")
                .isTrue();
    }

    @DynamicPropertySource
    static void props(DynamicPropertyRegistry r) {
        r.add("compactai.mode", () -> "development");
        r.add("compactai.team-dir", TEAM_DIR::toString);
        r.add("compactai.data-dir", () -> Path.of("target", "test-data").toAbsolutePath().toString());
        r.add("compactai.agent.mode", () -> "disabled");
        r.add("compactai.bridge.url", () -> "http://127.0.0.1:9");
        r.add("compactai.fizi.provider", () -> "none");
    }

    @Test
    void healthAndReady() throws Exception {
        mvc.perform(get("/health")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("ok"));
        mvc.perform(get("/ready")).andExpect(status().isOk()).andExpect(jsonPath("$.components.runs_storage.status").value("ok"));
    }

    @Test
    void everyResponseCarriesARequestId() throws Exception {
        mvc.perform(get("/health")).andExpect(header().exists("X-Request-ID"));
        mvc.perform(get("/health").header("X-Request-ID", "abc123abc123")).andExpect(header().string("X-Request-ID", "abc123abc123"));
    }

    @Test
    void listsRunsWithPagination() throws Exception {
        mvc.perform(get("/runs").param("limit", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items.length()").value(2))
                .andExpect(jsonPath("$.total").value(greaterThan(2)))
                .andExpect(jsonPath("$.items[*].run_id", everyItem(startsWith("_fixture-"))));
        mvc.perform(get("/runs").param("status", "completed"))
                .andExpect(jsonPath("$.items[*].status", everyItem(org.hamcrest.Matchers.is("completed"))));
    }

    @Test
    void runDetailAndArtifacts() throws Exception {
        mvc.perform(get("/runs/" + RUN)).andExpect(status().isOk()).andExpect(jsonPath("$.run_id").value(RUN))
                .andExpect(jsonPath("$.template").value("finfet_n"));
        mvc.perform(get("/runs/" + RUN + "/metrics")).andExpect(status().isOk());
        mvc.perform(get("/runs/" + RUN + "/config")).andExpect(status().isOk());
        mvc.perform(get("/runs/" + RUN + "/loss")).andExpect(status().isOk());
        mvc.perform(get("/runs/" + RUN + "/physics")).andExpect(status().isOk());
        mvc.perform(get("/runs/" + RUN + "/benchmark")).andExpect(status().isOk());
        mvc.perform(get("/runs/" + RUN + "/replay")).andExpect(status().isOk()).andExpect(jsonPath("$.events.length()").value(greaterThan(0)));
        mvc.perform(get("/runs/" + RUN + "/artifacts")).andExpect(status().isOk())
                .andExpect(jsonPath("$.artifacts[*].path", hasItem("metrics.jsonl")));
    }

    @Test
    void unknownRunIs404AndMalformedIdIs400() throws Exception {
        mvc.perform(get("/runs/_fixture-finfet_n-mlp-20990101-000000-0000000")).andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").exists());
        mvc.perform(get("/runs/bad id")).andExpect(status().isUnprocessableEntity()); // FastAPI-compatible validation status
    }

    @Test
    void artifactDownloadsAreConfinedToTheRun() throws Exception {
        mvc.perform(get("/runs/" + RUN + "/artifacts/metrics.jsonl")).andExpect(status().isOk());
        for (String evil : new String[] {"/runs/" + RUN + "/artifacts/..%2F..%2Fdevice_templates%2Ffinfet_n%2Ftemplate.yaml",
                "/runs/" + RUN + "/artifacts/.env", "/runs/" + RUN + "/artifacts/C:%5CWindows%5Cwin.ini"}) {
            mvc.perform(get(evil)).andExpect(status().is4xxClientError());
        }
    }

    @Test
    void templates() throws Exception {
        mvc.perform(get("/templates")).andExpect(status().isOk()).andExpect(jsonPath("$[*].template_id", hasItem("finfet_n")));
        mvc.perform(get("/templates/finfet_n")).andExpect(status().isOk()).andExpect(jsonPath("$.template_id").value("finfet_n"));
        mvc.perform(get("/templates/nope_xx")).andExpect(status().isNotFound());
    }

    @Test
    void compareRequiresTwoRuns() throws Exception {
        mvc.perform(post("/runs/compare").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"run_ids\":[\"" + RUN + "\",\"_fixture-finfet_n-mlp-20261202-090000-bbbbbbb\"]}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.rows.length()").value(greaterThan(0)));
        mvc.perform(post("/runs/compare").contentType(MediaType.APPLICATION_JSON).content("{\"run_ids\":[\"" + RUN + "\"]}"))
                .andExpect(status().is4xxClientError());
    }

    @Test
    void unknownJsonFieldsAreRejected() throws Exception {
        mvc.perform(post("/runs/compare").contentType(MediaType.APPLICATION_JSON).content("{\"run_ids\":[],\"shell\":\"rm -rf /\"}"))
                .andExpect(status().is4xxClientError());
    }

    @Test
    void jobControlIsRefusedForRemoteCallers() throws Exception {
        mvc.perform(post("/runs/" + ACTIVE_RUN + "/cancel").header("X-CompactAI-Remote", "1").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reason\":\"stop it\"}"))
                .andExpect(status().isForbidden());
        mvc.perform(post("/experiments/submit").header("X-CompactAI-Remote", "1").contentType(MediaType.APPLICATION_JSON)
                        .content(submitBody()))
                .andExpect(status().isForbidden());
    }

    static String submitBody() {
        return "{\"normalized_config\":{},\"validation_token\":\"val-0123456789abcdef\",\"confirm_gpu_submission\":true}";
    }

    @Test
    void chatWithoutAgentIsUnavailableNotFabricated() throws Exception {
        mvc.perform(post("/chat").contentType(MediaType.APPLICATION_JSON).content("{\"question\":\"What is the Vth of the latest run?\"}"))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.error.code").value("agent_unavailable"));
    }

    @Test
    void fiziReportsUnavailableProviderAndKeepsConversations() throws Exception {
        mvc.perform(get("/fizi/status")).andExpect(status().isOk()).andExpect(jsonPath("$.available").value(false))
                .andExpect(content().string(not(containsString("api_key"))));
        String client = "test-client-contract-01";
        String body = mvc.perform(post("/fizi/conversations").header("X-Fizi-Client", client).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().is2xxSuccessful()).andReturn().getResponse().getContentAsString();
        String id = com.jayway.jsonpath.JsonPath.read(body, "$.id");
        mvc.perform(get("/fizi/conversations").header("X-Fizi-Client", client)).andExpect(jsonPath("$[*].id", hasItem(id)));
        mvc.perform(get("/fizi/conversations/" + id).header("X-Fizi-Client", "someone-else-000001")).andExpect(status().isNotFound());
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete("/fizi/conversations/" + id).header("X-Fizi-Client", client))
                .andExpect(status().is2xxSuccessful());
    }

    @Test
    void openApiIsPublished() throws Exception {
        mvc.perform(get("/openapi.json")).andExpect(status().isOk()).andExpect(jsonPath("$.paths['/runs/{runId}']").exists());
    }
}
