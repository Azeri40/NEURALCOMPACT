package com.compactai.gateway;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.web.server.WebFilterChain;

import reactor.core.publisher.Mono;

class EdgeSecurityFilterTest {

    static final String KEY = "k".repeat(48);

    final AtomicReference<ServerHttpRequest> forwarded = new AtomicReference<>();
    final WebFilterChain chain = exchange -> {
        forwarded.set(exchange.getRequest());
        return Mono.empty();
    };

    EdgeSecurityFilter filter() {
        return new EdgeSecurityFilter(KEY, 240, 20, 3);
    }

    HttpStatus run(EdgeSecurityFilter f, MockServerHttpRequest req) {
        forwarded.set(null);
        var exchange = MockServerWebExchange.from(req);
        f.filter(exchange, chain).block();
        return forwarded.get() != null ? HttpStatus.OK : HttpStatus.valueOf(exchange.getResponse().getStatusCode().value());
    }

    static MockServerHttpRequest.BaseBuilder<?> tunnel(MockServerHttpRequest.BaseBuilder<?> b) {
        return b.header("Cf-Ray", "8f00").header("Cf-Connecting-Ip", "203.0.113.9");
    }

    @Test
    void localRequestsPassWithoutKey() {
        assertThat(run(filter(), MockServerHttpRequest.get("http://localhost:8080/api/runs").build())).isEqualTo(HttpStatus.OK);
        assertThat(forwarded.get().getHeaders().containsKey("X-CompactAI-Remote")).isFalse();
    }

    @Test
    void remoteRequestsNeedTheProxyKey() {
        var f = filter();
        assertThat(run(f, tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/api/runs")).build())).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(run(f, tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/api/runs")).header("X-CompactAI-Proxy-Key", "wrong").build()))
                .isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(run(f, tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/api/health")).build())).isEqualTo(HttpStatus.OK);
        assertThat(run(f, tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/api/runs")).header("X-CompactAI-Proxy-Key", KEY).build()))
                .isEqualTo(HttpStatus.OK);
        // the key is never forwarded; the remote marker is set by the gateway itself
        assertThat(forwarded.get().getHeaders().containsKey("X-CompactAI-Proxy-Key")).isFalse();
        assertThat(forwarded.get().getHeaders().getFirst("X-CompactAI-Remote")).isEqualTo("1");
    }

    @Test
    void nonLocalHostCountsAsRemoteEvenWithoutCloudflareHeaders() {
        assertThat(run(filter(), MockServerHttpRequest.get("http://192.168.1.20:8080/api/runs").build())).isEqualTo(HttpStatus.UNAUTHORIZED);
    }

    @Test
    void remoteCallersReachOnlyTheApi() {
        assertThat(run(filter(), tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/actuator/env")).header("X-CompactAI-Proxy-Key", KEY).build()))
                .isEqualTo(HttpStatus.NOT_FOUND);
    }

    @Test
    void jobControlIsNeverPublic() {
        var f = filter();
        assertThat(run(f, tunnel(MockServerHttpRequest.post("https://x.trycloudflare.com/api/runs/r-20261201-120000-aaaaaaa/cancel"))
                .header("X-CompactAI-Proxy-Key", KEY).build())).isEqualTo(HttpStatus.FORBIDDEN);
        assertThat(run(f, tunnel(MockServerHttpRequest.post("https://x.trycloudflare.com/api/experiments/submit"))
                .header("X-CompactAI-Proxy-Key", KEY).build())).isEqualTo(HttpStatus.FORBIDDEN);
    }

    @Test
    void spoofedRemoteMarkerIsRemovedForLocalCallers() {
        run(filter(), MockServerHttpRequest.get("http://127.0.0.1:8080/api/runs").header("X-CompactAI-Remote", "0").build());
        assertThat(forwarded.get().getHeaders().containsKey("X-CompactAI-Remote")).isFalse();
    }

    @Test
    void fiziMessagesAreRateLimitedPerClient() {
        var f = filter();
        String url = "https://x.trycloudflare.com/api/fizi/conversations/abc/messages";
        for (int i = 0; i < 3; i++) {
            assertThat(run(f, tunnel(MockServerHttpRequest.post(url)).header("X-CompactAI-Proxy-Key", KEY).build())).isEqualTo(HttpStatus.OK);
        }
        assertThat(run(f, tunnel(MockServerHttpRequest.post(url)).header("X-CompactAI-Proxy-Key", KEY).build())).isEqualTo(HttpStatus.TOO_MANY_REQUESTS);
        // another visitor is unaffected
        assertThat(run(f, MockServerHttpRequest.post(url).header("Cf-Ray", "1").header("Cf-Connecting-Ip", "198.51.100.7")
                .header("X-CompactAI-Proxy-Key", KEY).build())).isEqualTo(HttpStatus.OK);
    }

    @Test
    void withoutConfiguredKeyRemoteAccessIsDisabled() {
        var f = new EdgeSecurityFilter("", 240, 20, 8);
        assertThat(run(f, tunnel(MockServerHttpRequest.get("https://x.trycloudflare.com/api/runs")).header("X-CompactAI-Proxy-Key", "").build()))
                .isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
    }
}
