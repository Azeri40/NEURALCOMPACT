package com.compactai.gateway;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;

import reactor.core.publisher.Mono;

/**
 * Edge protection for requests that arrive through the Cloudflare Tunnel (the public site).
 *
 * <ul>
 *   <li>A request is <b>remote</b> when Cloudflare forwarded it ({@code Cf-*} headers) or its Host is
 *       not this computer. Remote requests must carry the Vercel proxy key
 *       ({@code X-CompactAI-Proxy-Key}); without {@code COMPACTAI_PROXY_KEY} configured, remote access is off.</li>
 *   <li>Remote callers reach only {@code /api/**}: actuator, docs and everything else stay local.</li>
 *   <li>GPU job submission and cancellation are never reachable remotely.</li>
 *   <li>Per-client rate limits (sliding window) for every request, sign-in and Fizi messages.</li>
 *   <li>{@code X-CompactAI-Remote} is always overwritten here, so services behind the gateway can trust it.</li>
 * </ul>
 * CORS is configured separately and is not treated as authentication.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class EdgeSecurityFilter implements WebFilter {

    private static final Logger log = LoggerFactory.getLogger("compactai.edge");
    static final String REMOTE_HEADER = "X-CompactAI-Remote";
    static final String KEY_HEADER = "X-CompactAI-Proxy-Key";
    static final String CLIENT_IP_HEADER = "X-CompactAI-Client-IP";
    private static final Set<String> LOCAL_HOSTS = Set.of("localhost", "127.0.0.1", "[::1]", "::1");
    private static final Pattern JOB_CONTROL = Pattern.compile("^/api/(runs/[^/]+/cancel|experiments/submit|knowledge/reindex)/?$");
    private static final Pattern FIZI_MESSAGE = Pattern.compile("^/api/fizi/conversations/[^/]+/messages/?$");
    private static final Pattern IP = Pattern.compile("^[0-9A-Fa-f:.]{2,45}$");

    private final byte[] proxyKey;
    private final int perMinute;
    private final int authPerMinute;
    private final int fiziPerMinute;
    private final Map<String, Deque<Long>> windows = new ConcurrentHashMap<>();

    public EdgeSecurityFilter(@Value("${compactai.edge.proxy-key:}") String proxyKey,
                              @Value("${compactai.edge.requests-per-minute:240}") int perMinute,
                              @Value("${compactai.edge.auth-per-minute:20}") int authPerMinute,
                              @Value("${compactai.edge.fizi-per-minute:8}") int fiziPerMinute) {
        this.proxyKey = proxyKey == null || proxyKey.length() < 32 ? null : proxyKey.getBytes(StandardCharsets.UTF_8);
        if (proxyKey != null && !proxyKey.isEmpty() && this.proxyKey == null) {
            log.warn("COMPACTAI_PROXY_KEY is shorter than 32 characters and was ignored; remote access is disabled.");
        }
        this.perMinute = perMinute;
        this.authPerMinute = authPerMinute;
        this.fiziPerMinute = fiziPerMinute;
    }

    static boolean isRemote(ServerHttpRequest request) {
        HttpHeaders h = request.getHeaders();
        if (h.containsKey("Cf-Connecting-Ip") || h.containsKey("Cf-Ray") || h.containsKey("Cdn-Loop")) return true;
        String host = request.getURI().getHost();
        return host == null || !LOCAL_HOSTS.contains(host.toLowerCase(Locale.ROOT));
    }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
        ServerHttpRequest request = exchange.getRequest();
        String path = request.getPath().value();
        boolean remote = isRemote(request);
        String client = clientKey(request, remote);

        if (remote) {
            if (!path.startsWith("/api/")) return deny(exchange, HttpStatus.NOT_FOUND, "not_found", "Resource not found.");
            boolean health = path.equals("/api/health");
            if (!health) {
                if (proxyKey == null) {
                    return deny(exchange, HttpStatus.SERVICE_UNAVAILABLE, "remote_disabled", "Public access to this backend is not configured.");
                }
                String key = request.getHeaders().getFirst(KEY_HEADER);
                if (key == null || !MessageDigest.isEqual(proxyKey, key.getBytes(StandardCharsets.UTF_8))) {
                    return deny(exchange, HttpStatus.UNAUTHORIZED, "unauthorized", "This API is only reachable through the CompactAI site.");
                }
            }
            if (JOB_CONTROL.matcher(path).matches()) {
                return deny(exchange, HttpStatus.FORBIDDEN, "forbidden", "GPU job control is available only on the lab computer.");
            }
        }
        if (!allow("all|" + client, perMinute)) return tooMany(exchange);
        if (HttpMethod.POST.equals(request.getMethod())) {
            if (path.startsWith("/api/auth/") && !allow("auth|" + client, authPerMinute)) return tooMany(exchange);
            if (FIZI_MESSAGE.matcher(path).matches() && !allow("fizi|" + client, fiziPerMinute)) return tooMany(exchange);
        }

        ServerHttpRequest mutated = request.mutate().headers(h -> {
            h.remove(REMOTE_HEADER);
            h.remove(KEY_HEADER); // never forwarded to services
            if (remote) h.set(REMOTE_HEADER, "1");
        }).build();
        return chain.filter(exchange.mutate().request(mutated).build());
    }

    private String clientKey(ServerHttpRequest request, boolean remote) {
        if (remote) {
            // Set by our Vercel function (trusted only together with the proxy key) or by Cloudflare.
            String forwarded = request.getHeaders().getFirst(CLIENT_IP_HEADER);
            if (forwarded == null) forwarded = request.getHeaders().getFirst("Cf-Connecting-Ip");
            if (forwarded != null && IP.matcher(forwarded.strip()).matches()) return "r:" + forwarded.strip();
            return "r:unknown";
        }
        var addr = request.getRemoteAddress();
        return "l:" + (addr == null || addr.getAddress() == null ? "local" : addr.getAddress().getHostAddress());
    }

    boolean allow(String key, int limit) {
        long now = System.currentTimeMillis();
        Deque<Long> q = windows.computeIfAbsent(key, k -> new ArrayDeque<>());
        synchronized (q) {
            while (!q.isEmpty() && now - q.peekFirst() > 60_000) q.pollFirst();
            if (q.size() >= limit) return false;
            q.addLast(now);
        }
        if (windows.size() > 50_000) windows.entrySet().removeIf(e -> e.getValue().isEmpty());
        return true;
    }

    private Mono<Void> tooMany(ServerWebExchange exchange) {
        exchange.getResponse().getHeaders().set("Retry-After", "60");
        return deny(exchange, HttpStatus.TOO_MANY_REQUESTS, "rate_limited", "Too many requests. Please wait a minute.");
    }

    private static Mono<Void> deny(ServerWebExchange exchange, HttpStatus status, String code, String message) {
        ServerHttpResponse response = exchange.getResponse();
        response.setStatusCode(status);
        response.getHeaders().setContentType(MediaType.APPLICATION_JSON);
        response.getHeaders().set("Cache-Control", "no-store");
        String body = "{\"error\":{\"code\":\"" + code + "\",\"message\":\"" + message + "\",\"request_id\":null,\"details\":{}},"
                + "\"status\":" + status.value() + ",\"message\":\"" + message + "\",\"timestamp\":\"" + Instant.now() + "\"}";
        DataBuffer buffer = response.bufferFactory().wrap(body.getBytes(StandardCharsets.UTF_8));
        return response.writeWith(Mono.just(buffer));
    }
}
