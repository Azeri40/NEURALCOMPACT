package com.compactai.user.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record RegisterRequest(
        @NotBlank(message = "Tell us your name")
        @Size(max = 60, message = "Keep it under 60 characters")
        String displayName,

        @NotBlank(message = "Email is required")
        @Email(message = "That does not look like an email")
        @Size(max = 254, message = "Email is too long")
        String email,

        @NotBlank(message = "Password is required")
        @Size(min = 8, max = 72, message = "Use 8 to 72 characters")
        String password,

        @Size(max = 120, message = "Keep it under 120 characters")
        String affiliation) {
}
