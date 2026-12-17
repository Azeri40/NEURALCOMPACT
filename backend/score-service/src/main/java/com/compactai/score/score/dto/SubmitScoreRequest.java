package com.compactai.score.score.dto;

import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

public record SubmitScoreRequest(
        @NotNull @Pattern(regexp = "[a-z0-9-]{1,40}", message = "Unknown game") String game,
        @NotNull @Min(0) @Max(1_000_000) Integer points,
        @NotNull @DecimalMin("0.0") @DecimalMax("1.0") Double efficiency) {
}
