package com.compactai.common.security;

/** Identity carried inside a verified access token. */
public record AuthenticatedUser(long id, String email, String displayName) {
}
