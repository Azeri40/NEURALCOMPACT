package com.compactai.score.config;

import javax.sql.DataSource;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.compactai.common.persistence.SqliteDataSourceFactory;

@Configuration
public class DatabaseConfig {

    @Bean(destroyMethod = "close")
    public DataSource dataSource(StorageProperties storage) {
        return SqliteDataSourceFactory.create(storage.databasePath(), "scores-db");
    }
}
