package com.compactai.research.fizi;

import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import com.compactai.research.config.SecurityConfig;
import com.compactai.research.model.Dto;
import com.compactai.research.web.ApiProblem;
import com.compactai.research.web.ErrorHandler;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.annotation.PreDestroy;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * Fizi conversations. Conversations belong to the signed-in user, or (anonymous) to the random
 * client id the browser generated and sends as {@code X-Fizi-Client}.
 */
@RestController
@Tag(name = "fizi")
public class FiziController {

    static final String CONVERSATION_ID = "^conv-[0-9a-f]{32}$";

    public record CreateConversation(@Size(max = 200) String title) {}

    public record SendMessage(@NotBlank @Size(max = 4000) String content, boolean regenerate) {
        public SendMessage {
            content = content == null ? null : content.strip();
            if (content != null && Dto.CONTROL_CHARS.matcher(content).find()) {
                throw new IllegalArgumentException("content contains control characters");
            }
        }
    }

    private final FiziService fizi;
    private final ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor();

    public FiziController(FiziService fizi) {
        this.fizi = fizi;
    }

    @PreDestroy
    void shutdown() {
        executor.shutdownNow();
    }

    private static String owner(HttpServletRequest request) {
        String owner = SecurityConfig.caller(request).ownerKey();
        if (owner == null) throw ApiProblem.invalidInput("Send X-Fizi-Client (a random id kept by the browser) or sign in.");
        return owner;
    }

    @Operation(summary = "Fizi availability and configured provider (never exposes keys)")
    @GetMapping("/fizi/status")
    public FiziService.Status status() {
        return fizi.status();
    }

    @Operation(summary = "The caller's conversations, newest first")
    @GetMapping("/fizi/conversations")
    public List<ConversationStore.Conversation> list(HttpServletRequest request) {
        return fizi.store().list(owner(request));
    }

    @Operation(summary = "Start a conversation")
    @PostMapping("/fizi/conversations")
    public ConversationStore.Conversation create(@Valid @RequestBody(required = false) CreateConversation body, HttpServletRequest request) {
        return fizi.store().create(owner(request), body == null ? null : body.title());
    }

    @Operation(summary = "A conversation with its messages")
    @GetMapping("/fizi/conversations/{id}")
    public ConversationStore.Thread get(@PathVariable @Pattern(regexp = CONVERSATION_ID) String id, HttpServletRequest request) {
        return fizi.store().get(owner(request), id);
    }

    @Operation(summary = "Delete a conversation")
    @DeleteMapping("/fizi/conversations/{id}")
    public Map<String, Object> delete(@PathVariable @Pattern(regexp = CONVERSATION_ID) String id, HttpServletRequest request) {
        fizi.store().delete(owner(request), id);
        return Map.of("deleted", true);
    }

    @Operation(summary = "Ask Fizi (Server-Sent Events: meta, status, tool, delta, done, error)")
    @PostMapping(path = "/fizi/conversations/{id}/messages", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter send(@PathVariable @Pattern(regexp = CONVERSATION_ID) String id, @Valid @RequestBody SendMessage body,
                           HttpServletRequest request) {
        String owner = owner(request);
        fizi.store().get(owner, id); // 404 before the stream starts
        FiziService.Status status = fizi.status();
        if (!status.available()) throw ApiProblem.dependencyUnavailable(status.detail());
        fizi.checkRate(owner);
        SseEmitter emitter = new SseEmitter(0L); // the model's own timeouts bound the stream
        executor.execute(() -> {
            try {
                fizi.converse(owner, id, body.content(), body.regenerate(), (event, data) ->
                        emitter.send(SseEmitter.event().name(event).data(data, MediaType.APPLICATION_JSON)));
                emitter.complete();
            } catch (ApiProblem e) {
                try {
                    emitter.send(SseEmitter.event().name("error").data(ErrorHandler.body(e.code(), e.getMessage(), null).get("error"),
                            MediaType.APPLICATION_JSON));
                    emitter.complete();
                } catch (IOException | IllegalStateException ignored) {
                    emitter.completeWithError(e);
                }
            } catch (RuntimeException e) {
                emitter.completeWithError(e);
            }
        });
        return emitter;
    }
}
