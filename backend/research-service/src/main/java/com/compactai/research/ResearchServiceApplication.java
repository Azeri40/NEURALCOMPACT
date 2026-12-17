package com.compactai.research;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * CompactAI research service: the Java replacement of the former Python FastAPI backend
 * ({@code backend/app}). Scientific Python modules stay in Python and are reached through the
 * localhost-only Python bridge.
 */
@SpringBootApplication
public class ResearchServiceApplication {

    public static void main(String[] args) {
        SpringApplication.run(ResearchServiceApplication.class, args);
    }
}
