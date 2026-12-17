package com.compactai.user.auth.dto;

public record AuthResponse(String token, long expiresIn, UserResponse user) {
}
