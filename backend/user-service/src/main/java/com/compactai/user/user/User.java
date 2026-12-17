package com.compactai.user.user;

import java.time.Instant;

import com.compactai.common.security.AuthenticatedUser;

/** A registered account as stored in the {@code users} table. */
public record User(long id, String email, String displayName, String passwordHash, String affiliation, Instant createdAt) {

    public AuthenticatedUser toIdentity() {
        return new AuthenticatedUser(id, email, displayName);
    }
}
