package com.compactai.research.integration;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.compactai.research.config.ResearchProperties;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * Client for the localhost-only Python bridge ({@code backend/python_bridge}), which hosts the
 * teammates' Python modules: Ruslan's {@code agent.loop}, {@code slurm.gateway},
 * {@code tools.registry} and the shared ExperimentConfig schema. Scientific code stays in Python;
 * this class only exchanges validated JSON with it.
 */
public class PythonBridge {

    private static final Logger log = LoggerFactory.getLogger("compactai.bridge");
    private static final int MAX_REPLY_BYTES = 4 * 1024 * 1024;

    /** Result of a bridge call: HTTP status plus parsed JSON body (or null). */
    public record Reply(int status, Map<String, Object> body) {
        public boolean ok() { return status == 200 && body != null; }
    }

    public static class Unreachable extends Exception {
        public final boolean timeout;
        Unreachable(String message, boolean timeout) {
            super(message, null, false, false);
            this.timeout = timeout;
        }
    }

    private final String baseUrl;
    private final String token;
    private final Duration timeout;
    private final ObjectMapper mapper;
    private final HttpClient http;
    private volatile long healthAt;
    private volatile Map<String, Object> health;

    public PythonBridge(ResearchProperties.Bridge config, ObjectMapper mapper) {
        this.baseUrl = config.url();
        this.token = config.token();
        this.timeout = config.timeout();
        this.mapper = mapper;
        this.http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).version(HttpClient.Version.HTTP_1_1).build();
    }

    /** Bridge capabilities ({@code agent}, {@code gateway}, {@code shared_experiment_config}...), cached 10 s; null when down. */
    public Map<String, Object> health() {
        long now = System.nanoTime();
        if (healthAt != 0 && now - healthAt < 10_000_000_000L) return health;
        Map<String, Object> result;
        try {
            Reply reply = call("GET", "/internal/health", null, Duration.ofSeconds(2));
            result = reply.ok() ? reply.body() : null;
        } catch (Unreachable e) {
            result = null;
        }
        health = result;
        healthAt = now;
        return result;
    }

    public boolean capability(String name) {
        Map<String, Object> h = health();
        return h != null && Boolean.TRUE.equals(h.get(name));
    }

    public Reply get(String path) throws Unreachable {
        return call("GET", path, null, timeout);
    }

    public Reply post(String path, Object body) throws Unreachable {
        return call("POST", path, body, timeout);
    }

    @SuppressWarnings("unchecked")
    Reply call(String method, String path, Object body, Duration requestTimeout) throws Unreachable {
        try {
            HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(baseUrl + path)).timeout(requestTimeout)
                    .header("Accept", "application/json");
            if (token != null) builder.header("X-Bridge-Token", token);
            if (body != null) {
                builder.header("Content-Type", "application/json")
                        .method(method, HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body)));
            } else {
                builder.method(method, HttpRequest.BodyPublishers.noBody());
            }
            HttpResponse<byte[]> response = http.send(builder.build(), HttpResponse.BodyHandlers.ofByteArray());
            byte[] bytes = response.body();
            if (bytes.length > MAX_REPLY_BYTES) return new Reply(502, null);
            Map<String, Object> parsed = null;
            if (bytes.length > 0) {
                try {
                    Object value = mapper.readValue(bytes, Object.class);
                    if (value instanceof Map) parsed = (Map<String, Object>) value;
                } catch (IOException e) {
                    parsed = null;
                }
            }
            return new Reply(response.statusCode(), parsed);
        } catch (HttpTimeoutException e) {
            throw new Unreachable("timeout", true);
        } catch (IOException e) {
            log.debug("bridge unreachable: {}", e.getClass().getSimpleName());
            throw new Unreachable("unreachable", false);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new Unreachable("interrupted", false);
        }
    }
}
