package com.compactai.research.config;

import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Set;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Deployment settings. They bind from the same environment variables the former Python
 * backend used ({@code COMPACTAI_MODE}, {@code COMPACTAI_TEAM_DIR}, {@code COMPACTAI_AGENT_MODE}, ...),
 * so an existing {@code .env} keeps working. Nothing secret has a default value.
 */
@ConfigurationProperties(prefix = "compactai")
public record ResearchProperties(
        String mode,
        Path teamDir,
        Path runsDir,
        Path deviceTemplatesDir,
        Path jobsDbPath,
        Path dataDir,
        String localUser,
        String apiToken,
        List<String> allowedOrigins,
        Agent agent,
        Gateway gateway,
        Bridge bridge,
        Limits limits,
        Fizi fizi) {

    private static final Set<String> MODES = Set.of("local", "development", "live");
    private static final Set<String> AGENT_MODES = Set.of("disabled", "direct", "http", "file", "dev");

    public ResearchProperties {
        mode = blank(mode) ? "local" : mode.trim().toLowerCase();
        if (!MODES.contains(mode)) {
            throw new IllegalArgumentException("COMPACTAI_MODE must be one of " + MODES);
        }
        teamDir = teamDir == null ? Path.of(System.getProperty("user.dir")) : teamDir;
        runsDir = runsDir == null ? teamDir.resolve("runs") : runsDir;
        deviceTemplatesDir = deviceTemplatesDir == null ? teamDir.resolve("device_templates") : deviceTemplatesDir;
        jobsDbPath = jobsDbPath == null ? teamDir.resolve("slurm").resolve("jobs.db") : jobsDbPath;
        dataDir = dataDir == null ? Path.of(System.getProperty("user.home"), "CompactAI", "data") : dataDir;
        localUser = blank(localUser) ? "ah" : localUser.trim().toLowerCase();
        if (!localUser.matches("^[a-z]{2,8}$")) {
            throw new IllegalArgumentException("COMPACTAI_LOCAL_USER must be 2-8 lowercase letters");
        }
        apiToken = blank(apiToken) ? null : apiToken;
        allowedOrigins = allowedOrigins == null || allowedOrigins.isEmpty()
                ? List.of("http://localhost:3000", "http://127.0.0.1:3000")
                : allowedOrigins.stream().map(String::trim).filter(s -> !s.isEmpty()).toList();
        if (allowedOrigins.contains("*")) {
            throw new IllegalArgumentException("ALLOWED_ORIGINS must list explicit origins; '*' is not allowed");
        }
        agent = agent == null ? new Agent(null, null, null, null, null, null) : agent;
        agent = agent.withDefaults(teamDir);
        if (!AGENT_MODES.contains(agent.mode())) {
            throw new IllegalArgumentException("COMPACTAI_AGENT_MODE must be one of " + AGENT_MODES);
        }
        if ("dev".equals(agent.mode()) && !"development".equals(mode)) {
            throw new IllegalArgumentException("AGENT_MODE=dev is only permitted when COMPACTAI_MODE=development");
        }
        if ("http".equals(agent.mode()) && blank(agent.baseUrl())) {
            throw new IllegalArgumentException("AGENT_MODE=http requires COMPACTAI_AGENT_BASE_URL");
        }
        gateway = gateway == null ? new Gateway(null) : gateway;
        bridge = bridge == null ? new Bridge(null, null, null) : bridge;
        limits = limits == null ? new Limits(0, 0, 0, 0, null) : limits;
        fizi = fizi == null ? new Fizi(null, null, null, null, null, null, null, 0, 0, 0, null, 0, null, 0, 0, null, 0) : fizi;
    }

    public boolean development() {
        return "development".equals(mode);
    }

    static boolean blank(String value) {
        return value == null || value.isBlank();
    }

    public record Agent(String mode, String baseUrl, Path inboxDir, Path outboxDir, Duration timeout, Duration pollInterval) {
        Agent withDefaults(Path teamDir) {
            return new Agent(
                    blank(mode) ? "disabled" : mode.trim().toLowerCase(),
                    blank(baseUrl) ? null : baseUrl.replaceAll("/+$", ""),
                    inboxDir == null ? teamDir.resolve("agent").resolve("inbox") : inboxDir,
                    outboxDir == null ? teamDir.resolve("agent").resolve("outbox") : outboxDir,
                    timeout == null ? Duration.ofSeconds(120) : timeout,
                    pollInterval == null ? Duration.ofSeconds(1) : pollInterval);
        }
    }

    /** {@code disabled} or {@code direct} (Ruslan's {@code slurm.gateway}, reached through the Python bridge). */
    public record Gateway(String mode) {
        public Gateway {
            mode = blank(mode) ? "disabled" : mode.trim().toLowerCase();
            if (!Set.of("disabled", "direct").contains(mode)) {
                throw new IllegalArgumentException("COMPACTAI_GATEWAY_MODE must be disabled or direct");
            }
        }
    }

    /** Localhost-only Python service that hosts the teammates' scientific modules. */
    public record Bridge(String url, String token, Duration timeout) {
        public Bridge {
            url = blank(url) ? "http://127.0.0.1:8001" : url.replaceAll("/+$", "");
            token = blank(token) ? null : token;
            timeout = timeout == null ? Duration.ofSeconds(130) : timeout;
        }
    }

    public record Limits(int maxRequestBytes, int maxJsonBytes, int maxJsonlBytes, int maxCsvRows, Duration runCacheTtl) {
        public Limits {
            maxRequestBytes = maxRequestBytes <= 0 ? 64 * 1024 : maxRequestBytes;
            maxJsonBytes = maxJsonBytes <= 0 ? 8 * 1024 * 1024 : maxJsonBytes;
            maxJsonlBytes = maxJsonlBytes <= 0 ? 16 * 1024 * 1024 : maxJsonlBytes;
            maxCsvRows = maxCsvRows <= 0 ? 200_000 : maxCsvRows;
            runCacheTtl = runCacheTtl == null ? Duration.ofSeconds(2) : runCacheTtl;
        }
    }

    /**
     * Fizi assistant. {@code provider}: {@code none} (default), {@code ollama} (local, free),
     * {@code openai} (any OpenAI-compatible endpoint; needs an API key) or {@code agent}
     * (Ruslan's CompactAI agent through the configured agent adapter).
     */
    public record Fizi(
            String provider,
            String ollamaUrl,
            String model,
            String openaiBaseUrl,
            String openaiApiKey,
            Duration timeout,
            Duration firstTokenTimeout,
            int maxConcurrent,
            int messagesPerWindow,
            int maxConversations,
            Duration rateWindow,
            int numCtx,
            String keepAlive,
            int maxTokens,
            int thinkingBudget,
            String promptFormat,
            int contextChars) {
        public Fizi {
            provider = blank(provider) ? "none" : provider.trim().toLowerCase();
            if (!Set.of("none", "ollama", "openai", "agent").contains(provider)) {
                throw new IllegalArgumentException("COMPACTAI_FIZI_PROVIDER must be none, ollama, openai or agent");
            }
            ollamaUrl = blank(ollamaUrl) ? "http://127.0.0.1:11434" : ollamaUrl.replaceAll("/+$", "");
            model = blank(model) ? ("ollama".equals(provider) ? "qwen3:30b" : null) : model.trim();
            openaiBaseUrl = blank(openaiBaseUrl) ? null : openaiBaseUrl.replaceAll("/+$", "");
            openaiApiKey = blank(openaiApiKey) ? null : openaiApiKey;
            timeout = timeout == null ? Duration.ofMinutes(5) : timeout;
            firstTokenTimeout = firstTokenTimeout == null ? Duration.ofMinutes(3) : firstTokenTimeout;
            maxConcurrent = maxConcurrent <= 0 ? 2 : maxConcurrent;
            messagesPerWindow = messagesPerWindow <= 0 ? 20 : messagesPerWindow;
            maxConversations = maxConversations <= 0 ? 200 : maxConversations;
            rateWindow = rateWindow == null ? Duration.ofMinutes(5) : rateWindow;
            // One fixed context size: Ollama reloads the model (~30 s) whenever num_ctx changes.
            numCtx = numCtx <= 0 ? 8192 : Math.max(2048, Math.min(32768, numCtx));
            keepAlive = blank(keepAlive) ? "2h" : keepAlive.trim();
            if (!keepAlive.matches("^(-1|\\d{1,4}[smh]?)$")) throw new IllegalArgumentException("COMPACTAI_FIZI_KEEP_ALIVE must look like 30m, 2h or -1");
            maxTokens = maxTokens <= 0 ? 900 : Math.min(4096, maxTokens);
            thinkingBudget = thinkingBudget < 0 ? 0 : thinkingBudget == 0 ? 700 : Math.min(4096, thinkingBudget);
            promptFormat = blank(promptFormat) ? (model != null && model.toLowerCase().startsWith("qwen") ? "chatml" : "native") : promptFormat.trim().toLowerCase();
            if (!Set.of("chatml", "native").contains(promptFormat)) throw new IllegalArgumentException("COMPACTAI_FIZI_PROMPT_FORMAT must be chatml or native");
            contextChars = contextChars <= 0 ? 2400 : Math.min(12000, contextChars);
        }

        @Override
        public String toString() { // never print the key
            return "Fizi[provider=" + provider + ", model=" + model + "]";
        }
    }

    @Override
    public String toString() {
        return "ResearchProperties[mode=" + mode + ", agent=" + agent.mode() + ", gateway=" + gateway.mode() + ", fizi=" + fizi + "]";
    }
}
