package com.compactai.score.config;

import java.nio.file.Path;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Location of this service's own SQLite database (database-per-service). */
@ConfigurationProperties(prefix = "compactai.storage")
public record StorageProperties(Path dataDir, String databaseFile) {

    public Path databasePath() {
        return dataDir.resolve(databaseFile);
    }
}
