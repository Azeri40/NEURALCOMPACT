package com.compactai.research.service;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

class GroundingTest {

    @Test
    void typesetScientificNumbersMatchToolValues() {
        List<Object> obs = List.of(Map.of("rows", List.of(Map.of("Ids", "2.3618e-05"))), "Max = 1.48e-06 decades");
        var report = Grounding.ground("Ids is $2.3618 \\times 10^{-5}$ A; error 1.48×10⁻⁶ dec.", "", obs, List.of());
        assertThat(report.ungrounded()).isEmpty();
    }

    @Test
    void inventedNumbersStayUngrounded() {
        var report = Grounding.ground("MAE = 0.87 μA", "", List.of("R²: 0.9702"), List.of());
        assertThat(report.ungrounded()).containsExactly("0.87");
    }
}
