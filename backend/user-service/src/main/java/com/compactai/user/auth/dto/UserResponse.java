package com.compactai.user.auth.dto;

import java.time.Instant;

import com.compactai.user.user.User;

/** Public view of an account; never includes the password hash. */
public record UserResponse(long id, String email, String displayName, String affiliation, Instant createdAt) {

    public static UserResponse from(User user) {
        return new UserResponse(user.id(), user.email(), user.displayName(), user.affiliation(), user.createdAt());
    }
}
