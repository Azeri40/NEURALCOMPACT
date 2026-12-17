package com.compactai.user.registration;

import java.time.Instant;

/** Published inside the registration transaction; handled once it commits. */
public record UserRegisteredEvent(long userId, String email, String displayName, String affiliation, Instant registeredAt) {
}
