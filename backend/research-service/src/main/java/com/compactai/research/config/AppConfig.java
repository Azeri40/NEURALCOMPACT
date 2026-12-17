package com.compactai.research.config;

import java.time.Clock;
import java.time.Duration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.compactai.common.security.JwtProperties;
import com.compactai.common.security.JwtService;
import com.compactai.research.integration.AgentAdapter;
import com.compactai.research.integration.GatewayAdapter;
import com.compactai.research.integration.JobsDbReader;
import com.compactai.research.integration.PythonBridge;
import com.compactai.research.service.ChatService;
import com.compactai.research.service.ComparisonService;
import com.compactai.research.service.JobService;
import com.compactai.research.service.MetricsService;
import com.compactai.research.service.ReplayService;
import com.compactai.research.service.RunService;
import com.compactai.research.service.TemplateService;
import com.compactai.research.storage.RunStore;
import com.fasterxml.jackson.databind.ObjectMapper;

import io.swagger.v3.core.jackson.ModelResolver;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;

/** Explicit wiring (no hidden globals), equivalent to the former Python {@code build_container}. */
@Configuration
@EnableConfigurationProperties({ResearchProperties.class, JwtProperties.class})
public class AppConfig {

    private static final Logger log = LoggerFactory.getLogger("compactai.config");

    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    JwtService jwtService(JwtProperties properties, Clock clock) {
        return new JwtService(properties, clock);
    }

    @Bean
    RunStore runStore(ResearchProperties p) {
        log.info("research-service settings: {} runs_dir_exists={}", p, java.nio.file.Files.isDirectory(p.runsDir()));
        var l = p.limits();
        return new RunStore(p.runsDir(), l.maxJsonBytes(), l.maxJsonlBytes(), l.maxCsvRows(), l.runCacheTtl().toMillis());
    }

    @Bean
    PythonBridge pythonBridge(ResearchProperties p, ObjectMapper mapper) {
        return new PythonBridge(p.bridge(), mapper);
    }

    @Bean
    GatewayAdapter gatewayAdapter(ResearchProperties p, PythonBridge bridge) {
        return "direct".equals(p.gateway().mode()) ? new GatewayAdapter.Bridged(bridge) : new GatewayAdapter.Disabled();
    }

    @Bean
    RunService runService(RunStore store) {
        return new RunService(store);
    }

    @Bean
    MetricsService metricsService(RunStore store) {
        return new MetricsService(store);
    }

    @Bean
    JobService jobService(ResearchProperties p, GatewayAdapter gateway, RunService runs) {
        JobService jobs = new JobService(new JobsDbReader(p.jobsDbPath()), gateway, runs);
        runs.setJobStatusLookup(jobs::latestJobForRun);
        return jobs;
    }

    @Bean
    TemplateService templateService(ResearchProperties p) {
        return new TemplateService(p.deviceTemplatesDir());
    }

    @Bean
    AgentAdapter agentAdapter(ResearchProperties p, RunStore store, PythonBridge bridge, ObjectMapper mapper) {
        var a = p.agent();
        var normalizer = new AgentAdapter.Normalizer(mapper);
        return switch (a.mode()) {
            case "direct" -> new AgentAdapter.Bridged(bridge, normalizer);
            case "http" -> new AgentAdapter.Http(a.baseUrl(), a.timeout(), mapper, normalizer);
            case "file" -> new AgentAdapter.FileBridge(a.inboxDir(), a.outboxDir(),
                    a.timeout().compareTo(Duration.ofSeconds(25)) < 0 ? a.timeout() : Duration.ofSeconds(25), a.pollInterval(), mapper, normalizer);
            case "dev" -> new AgentAdapter.Development(store);
            default -> new AgentAdapter.Disabled();
        };
    }

    @Bean
    ChatService chatService(AgentAdapter agent, MetricsService metrics) {
        return new ChatService(agent, metrics);
    }

    @Bean
    ComparisonService comparisonService(MetricsService metrics) {
        return new ComparisonService(metrics);
    }

    @Bean
    ReplayService replayService(RunService runs, MetricsService metrics, ObjectMapper mapper) {
        return new ReplayService(runs, metrics, mapper);
    }

    @Bean
    OpenAPI openApi() {
        return new OpenAPI().info(new Info().title("CompactAI Research API").version(Version.VALUE).description(
                "Results Storage, experiment dashboard data, agent chat, the Fizi assistant and job status for CompactAI "
                        + "(Team 17). Every scientific value is read from run artifacts and carries provenance."));
    }

    /** Documents schemas with the API's own naming (snake_case), not the Java field names. */
    @Bean
    ModelResolver modelResolver(ObjectMapper mapper) {
        return new ModelResolver(mapper);
    }
}
