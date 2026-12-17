package com.compactai.research.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import com.compactai.research.web.ApiProblem;

class PathSecurityTest {

    @ParameterizedTest
    @ValueSource(strings = {"../secrets.txt", "a/../../b", "/etc/passwd", "C:\\Windows\\win.ini", "c:/x", "a\\..\\b",
            ".env", "logs/.hidden", "a//b", "./a", "con", "nul.txt", "a/b.", "a/b ", "%2e%2e/x", "~/x", "a\u0000b"})
    void rejectsUnsafePaths(String raw) {
        assertThatThrownBy(() -> PathSecurity.validateRelativePath(raw))
                .isInstanceOf(ApiProblem.class)
                .satisfies(e -> assertThat(((ApiProblem) e).status()).isEqualTo(400));
    }

    @Test
    void rejectsOverlongAndDeepPaths() {
        assertThatThrownBy(() -> PathSecurity.validateRelativePath("a/".repeat(7) + "b")).isInstanceOf(ApiProblem.class);
        assertThatThrownBy(() -> PathSecurity.validateRelativePath("x".repeat(513))).isInstanceOf(ApiProblem.class);
        assertThatThrownBy(() -> PathSecurity.validateRelativePath("")).isInstanceOf(ApiProblem.class);
        assertThatThrownBy(() -> PathSecurity.validateRelativePath(null)).isInstanceOf(ApiProblem.class);
    }

    @Test
    void acceptsNormalArtifactPaths() {
        assertThat(PathSecurity.validateRelativePath("spice/dc.csv")).containsExactly("spice", "dc.csv");
        assertThat(PathSecurity.validateRelativePath("metrics.jsonl")).containsExactly("metrics.jsonl");
    }

    @Test
    void resolvesInsideRootOnly(@TempDir Path root) throws Exception {
        Files.createDirectories(root.resolve("spice"));
        Files.writeString(root.resolve("spice/dc.csv"), "v,i\n");
        assertThat(PathSecurity.resolveWithin(root, List.of("spice", "dc.csv"))).isEqualTo(root.toRealPath().resolve("spice/dc.csv"));
        assertThatThrownBy(() -> PathSecurity.resolveWithin(root, List.of("missing.csv"))).isInstanceOf(NoSuchFileException.class);
    }

    @Test
    void refusesSymbolicLinks(@TempDir Path tmp) throws Exception {
        Path root = Files.createDirectories(tmp.resolve("run"));
        Path outside = Files.writeString(tmp.resolve("outside.txt"), "secret");
        Path link = root.resolve("link.txt");
        try {
            Files.createSymbolicLink(link, outside);
        } catch (UnsupportedOperationException | java.io.IOException e) {
            return; // creating links needs Developer Mode / admin on Windows; the check is still covered on CI
        }
        assertThatThrownBy(() -> PathSecurity.resolveWithin(root, List.of("link.txt"))).isInstanceOf(ApiProblem.class);
    }
}
