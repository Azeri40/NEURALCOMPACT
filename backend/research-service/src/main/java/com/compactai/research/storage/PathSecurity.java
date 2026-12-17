package com.compactai.research.storage;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.List;
import java.util.regex.Pattern;

import com.compactai.research.web.ApiProblem;

/**
 * Client-supplied path validation. Small and dependency-free so it can be reviewed line by line.
 *
 * <p>Accepts only plain relative POSIX paths such as {@code spice/dc.csv}. Rejects absolute paths,
 * any {@code ..} or {@code .} component, hidden components, drive or UNC forms, backslashes,
 * percent-encoded sequences, NUL bytes and Windows reserved device names. Containment on the
 * filesystem (including symbolic links and junctions) is checked by {@link #resolveWithin}.
 */
public final class PathSecurity {

    public static final int MAX_RELATIVE_PATH_LENGTH = 512;
    public static final int MAX_PATH_DEPTH = 6;
    private static final String FORBIDDEN = "\u0000\\%:~";
    private static final Pattern WINDOWS_RESERVED = Pattern.compile("^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\\..*)?$", Pattern.CASE_INSENSITIVE);

    private PathSecurity() {}

    /** Returns the validated components of {@code raw}. */
    public static List<String> validateRelativePath(String raw) {
        if (raw == null || raw.isEmpty()) throw ApiProblem.unsafePath("Artifact path must be a non-empty relative path.");
        if (raw.length() > MAX_RELATIVE_PATH_LENGTH) throw ApiProblem.unsafePath("Artifact path is too long.");
        for (int i = 0; i < raw.length(); i++) {
            char ch = raw.charAt(i);
            if (ch < 32 || FORBIDDEN.indexOf(ch) >= 0) throw ApiProblem.unsafePath("Artifact path contains forbidden characters.");
        }
        if (raw.startsWith("/")) throw ApiProblem.unsafePath("Absolute paths are not allowed.");
        String[] parts = raw.split("/", -1);
        if (parts.length > MAX_PATH_DEPTH) throw ApiProblem.unsafePath("Artifact path is too deep.");
        for (String part : parts) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) {
                throw ApiProblem.unsafePath("Artifact path must not contain empty, '.' or '..' components.");
            }
            if (part.startsWith(".")) throw ApiProblem.unsafePath("Hidden files are not served.");
            if (part.endsWith(" ") || part.endsWith(".") || WINDOWS_RESERVED.matcher(part).matches()) {
                throw ApiProblem.unsafePath("Artifact path contains an invalid component.");
            }
        }
        return List.of(parts);
    }

    /**
     * Resolves {@code root/parts} and guarantees the result stays inside {@code root}. Every existing
     * component is checked without following links, so a symbolic link or junction anywhere on the
     * path is rejected, even one pointing back inside the root.
     *
     * @throws NoSuchFileException if the target does not exist
     */
    public static Path resolveWithin(Path root, List<String> parts) throws IOException {
        Path rootReal = root.toRealPath();
        Path current = rootReal;
        for (String part : parts) {
            current = current.resolve(part);
            BasicFileAttributes attrs;
            try {
                attrs = Files.readAttributes(current, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            } catch (NoSuchFileException e) {
                throw new NoSuchFileException(part);
            }
            if (attrs.isSymbolicLink() || attrs.isOther()) { // isOther: Windows junctions / reparse points
                throw ApiProblem.unsafePath("Symbolic links are not followed.");
            }
        }
        Path real = current.toRealPath();
        if (!real.startsWith(rootReal)) throw ApiProblem.unsafePath("Path escapes the run directory.");
        return real;
    }

    public static boolean isRegularFile(Path path) {
        try {
            BasicFileAttributes attrs = Files.readAttributes(path, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            return attrs.isRegularFile();
        } catch (IOException e) {
            return false;
        }
    }

    public static boolean isPlainDirectory(Path path) {
        try {
            BasicFileAttributes attrs = Files.readAttributes(path, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            return attrs.isDirectory();
        } catch (IOException e) {
            return false;
        }
    }
}
