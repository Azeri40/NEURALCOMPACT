package com.compactai.common.security;

import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Token settings shared by every service. All services must use the same secret
 * so that a token issued by the user-service is accepted everywhere.
 */
@ConfigurationProperties(prefix = "compactai.jwt")
public record JwtProperties(String secret, Duration ttl, String issuer) {

    public JwtProperties {
        if (secret == null || secret.length() < 32) {
            throw new IllegalArgumentException("compactai.jwt.secret must be at least 32 characters");
        }
        ttl = ttl == null ? Duration.ofDays(7) : ttl;
        issuer = issuer == null ? "compactai" : issuer;
    }
}
