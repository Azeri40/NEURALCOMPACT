package com.compactai.user.config;

import java.nio.file.Path;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Where this service keeps its files on the local machine.
 *
 * @param dataDir           directory that holds everything below
 * @param databaseFile      SQLite database with the {@code users} table
 * @param registrationsFile append-only CSV ledger, one line per new registration
 */
@ConfigurationProperties(prefix = "compactai.storage")
public record StorageProperties(Path dataDir, String databaseFile, String registrationsFile) {

    public Path databasePath() {
        return dataDir.resolve(databaseFile);
    }

    public Path registrationsPath() {
        return dataDir.resolve(registrationsFile);
    }
}
