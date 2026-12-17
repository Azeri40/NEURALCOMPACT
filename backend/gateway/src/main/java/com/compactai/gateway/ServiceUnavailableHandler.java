package com.compactai.gateway;

import java.time.Instant;
import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import reactor.core.publisher.Mono;

/**
 * Circuit-breaker fallback: when a downstream service is down or too slow, the client
 * gets the usual JSON error shape instead of a raw connection failure.
 */
@RestController
public class ServiceUnavailableHandler {

    @RequestMapping(path = "/fallback/{service}", produces = MediaType.APPLICATION_JSON_VALUE)
    public Mono<ResponseEntity<Map<String, Object>>> fallback(@PathVariable String service) {
        HttpStatus status = HttpStatus.SERVICE_UNAVAILABLE;
        String message = "The " + service + " is not reachable right now. Please try again shortly.";
        // Both error shapes: {status, message, fields} (account services) and {error: {code, message}} (research API).
        Map<String, Object> body = Map.of(
                "status", status.value(),
                "error", Map.of("code", "service_unavailable", "message", message, "details", Map.of()),
                "message", message,
                "fields", Map.of(),
                "timestamp", Instant.now().toString());
        return Mono.just(ResponseEntity.status(status).body(body));
    }
}
