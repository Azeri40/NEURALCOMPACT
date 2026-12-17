package com.compactai.user.registration;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.List;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionalEventListener;

import com.compactai.user.config.StorageProperties;

/**
 * Appends every new registration to a CSV file on the local disk.
 * Runs only after the database transaction commits, so the file never lists
 * an account that was rolled back. Passwords are never written here.
 */
@Component
public class RegistrationLedger {

    private static final Logger log = LoggerFactory.getLogger(RegistrationLedger.class);
    private static final List<String> HEADER = List.of("id", "registered_at", "display_name", "email", "affiliation");

    private final Path file;

    public RegistrationLedger(StorageProperties storage) {
        this.file = storage.registrationsPath().toAbsolutePath();
    }

    @TransactionalEventListener
    public void onUserRegistered(UserRegisteredEvent event) {
        String line = toCsvLine(Stream.of(
                Long.toString(event.userId()),
                event.registeredAt().toString(),
                event.displayName(),
                event.email(),
                event.affiliation() == null ? "" : event.affiliation()));
        try {
            append(line);
            log.info("Registration #{} written to {}", event.userId(), file);
        } catch (IOException e) {
            // The account is already saved in SQL; a ledger failure must not break sign-up.
            log.error("Could not write registration #{} to {}", event.userId(), file, e);
        }
    }

    public Path file() {
        return file;
    }

    private synchronized void append(String line) throws IOException {
        Files.createDirectories(file.getParent());
        if (Files.notExists(file)) {
            Files.writeString(file, toCsvLine(HEADER.stream()) + System.lineSeparator(), StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE_NEW);
        }
        Files.writeString(file, line + System.lineSeparator(), StandardCharsets.UTF_8, StandardOpenOption.APPEND);
    }

    private static String toCsvLine(Stream<String> values) {
        return values.map(RegistrationLedger::escape).collect(Collectors.joining(","));
    }

    /** RFC 4180 quoting, plus a guard against spreadsheet formula injection. */
    static String escape(String value) {
        String safe = !value.isEmpty() && "=+-@".indexOf(value.charAt(0)) >= 0 ? "'" + value : value;
        if (safe.contains(",") || safe.contains("\"") || safe.contains("\n") || safe.contains("\r")) {
            return '"' + safe.replace("\"", "\"\"") + '"';
        }
        return safe;
    }
}
