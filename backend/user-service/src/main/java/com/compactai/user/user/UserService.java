package com.compactai.user.user;

import java.time.Clock;
import java.time.Instant;
import java.util.Locale;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.compactai.common.web.ApiException;
import com.compactai.user.registration.UserRegisteredEvent;

@Service
public class UserService {

    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;
    private final ApplicationEventPublisher events;
    private final Clock clock;

    public UserService(UserRepository users, PasswordEncoder passwordEncoder, ApplicationEventPublisher events, Clock clock) {
        this.users = users;
        this.passwordEncoder = passwordEncoder;
        this.events = events;
        this.clock = clock;
    }

    @Transactional
    public User register(String email, String displayName, String rawPassword, String affiliation) {
        String normalizedEmail = normalizeEmail(email);
        if (users.existsByEmail(normalizedEmail)) {
            throw ApiException.conflict("An account with this email already exists");
        }
        Instant now = clock.instant();
        User user;
        try {
            user = users.insert(normalizedEmail, displayName.strip(), passwordEncoder.encode(rawPassword), blankToNull(affiliation), now);
        } catch (DataIntegrityViolationException e) {
            // Two requests raced past the existence check; the unique index settles it.
            throw ApiException.conflict("An account with this email already exists");
        }
        events.publishEvent(new UserRegisteredEvent(user.id(), user.email(), user.displayName(), user.affiliation(), now));
        return user;
    }

    @Transactional
    public User authenticate(String email, String rawPassword) {
        User user = users.findByEmail(normalizeEmail(email))
                .filter(u -> passwordEncoder.matches(rawPassword, u.passwordHash()))
                .orElseThrow(() -> ApiException.unauthorized("Email or password is incorrect"));
        users.touchLastLogin(user.id(), clock.instant());
        return user;
    }

    public User get(long id) {
        return users.findById(id).orElseThrow(() -> ApiException.notFound("Account no longer exists"));
    }

    public long count() {
        return users.count();
    }

    private static String normalizeEmail(String email) {
        return email.strip().toLowerCase(Locale.ROOT);
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }
}
