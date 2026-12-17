package com.compactai.research.storage;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

class RedactorTest {

    @Test
    void redactsSecretsInText() {
        String log = """
                GET http://10.0.0.5:8888/lab?token=abcdef0123456789
                Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature
                PrivateKey = kPq3examplewireguardkey0000000000000=
                COMPACTAI_API_TOKEN=super-secret-value
                openai sk-proj-ABCDEFGHIJKLMNOPQRSTUV
                github ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345
                """;
        String out = Redactor.text(log);
        assertThat(out).doesNotContain("abcdef0123456789", "eyJhbGciOiJIUzI1NiJ9", "kPq3example", "super-secret-value",
                "sk-proj-ABCDEFGHIJKLMNOPQRSTUV", "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345");
        assertThat(out).contains(Redactor.REDACTED);
    }

    @Test
    void keepsOrdinaryScientificText() {
        String text = "Vth = 0.302 V, SS = 66.9 mV/dec, epoch 300, token count unchanged";
        assertThat(Redactor.text(text)).isEqualTo(text);
    }

    @Test
    void redactsSecretKeysInNestedObjects() {
        Map<String, Object> cfg = Map.of("model", Map.of("api_key", "k-123", "lr", 0.001),
                "tokens", List.of(Map.of("password", "hunter2")));
        String out = String.valueOf(Redactor.obj(cfg));
        assertThat(out).doesNotContain("k-123", "hunter2").contains("0.001");
    }
}
