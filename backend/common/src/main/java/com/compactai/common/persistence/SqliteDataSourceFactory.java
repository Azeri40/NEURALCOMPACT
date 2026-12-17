package com.compactai.common.persistence;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;

/**
 * Builds a pooled DataSource backed by a SQLite file on the local disk.
 * The parent directory is created on demand so a fresh machine needs no setup.
 */
public final class SqliteDataSourceFactory {

    private SqliteDataSourceFactory() {
    }

    public static HikariDataSource create(Path databaseFile, String poolName) {
        Path file = databaseFile.toAbsolutePath();
        try {
            Files.createDirectories(file.getParent());
        } catch (IOException e) {
            throw new UncheckedIOException("Cannot create data directory for " + file, e);
        }
        HikariConfig config = new HikariConfig();
        config.setPoolName(poolName);
        config.setJdbcUrl("jdbc:sqlite:" + file);
        // SQLite allows one writer at a time; a small pool plus WAL keeps reads concurrent.
        config.setMaximumPoolSize(4);
        config.addDataSourceProperty("journal_mode", "WAL");
        config.addDataSourceProperty("busy_timeout", "5000");
        config.addDataSourceProperty("foreign_keys", "true");
        return new HikariDataSource(config);
    }
}
