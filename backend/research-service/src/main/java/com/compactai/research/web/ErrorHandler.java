package com.compactai.research.web;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.validation.FieldError;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.async.AsyncRequestNotUsableException;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

import jakarta.validation.ConstraintViolationException;

/** One error shape for every failure: {@code {"error": {code, message, request_id, details}}}. */
@RestControllerAdvice
public class ErrorHandler {

    private static final Logger log = LoggerFactory.getLogger("compactai.api");

    public static Map<String, Object> body(String code, String message, Map<String, Object> details) {
        Map<String, Object> error = new LinkedHashMap<>();
        error.put("code", code);
        error.put("message", message);
        error.put("request_id", MDC.get(RequestContextFilter.MDC_REQUEST_ID));
        error.put("details", details == null ? Map.of() : details);
        return Map.of("error", error);
    }

    private static ResponseEntity<Map<String, Object>> respond(int status, String code, String message, Map<String, Object> details) {
        return ResponseEntity.status(status).contentType(MediaType.APPLICATION_JSON).body(body(code, message, details));
    }

    @ExceptionHandler(ApiProblem.class)
    ResponseEntity<Map<String, Object>> domain(ApiProblem problem) {
        return respond(problem.status(), problem.code(), problem.getMessage(), problem.details());
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<Map<String, Object>> invalidBody(MethodArgumentNotValidException ex) {
        List<Map<String, String>> problems = new ArrayList<>();
        for (FieldError err : ex.getBindingResult().getFieldErrors()) {
            if (problems.size() >= 20) break;
            problems.add(Map.of("location", "body." + err.getField(), "message", String.valueOf(err.getDefaultMessage())));
        }
        ex.getBindingResult().getGlobalErrors().stream().limit(5)
                .forEach(err -> problems.add(Map.of("location", "body", "message", String.valueOf(err.getDefaultMessage()))));
        return respond(422, "invalid_input", "The request is invalid.", Map.of("problems", problems));
    }

    @ExceptionHandler({HandlerMethodValidationException.class, ConstraintViolationException.class,
            MethodArgumentTypeMismatchException.class, MissingServletRequestParameterException.class,
            MissingRequestHeaderException.class})
    ResponseEntity<Map<String, Object>> invalidParameter(Exception ex) {
        String detail = ex instanceof MethodArgumentTypeMismatchException mismatch
                ? "Invalid value for '" + mismatch.getName() + "'."
                : ex instanceof MissingServletRequestParameterException missing
                        ? "Missing parameter '" + missing.getParameterName() + "'."
                        : "A path or query parameter is invalid.";
        return respond(422, "invalid_input", "The request is invalid.",
                Map.of("problems", List.of(Map.of("location", "query/path", "message", detail))));
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<Map<String, Object>> unreadable(HttpMessageNotReadableException ex) {
        return respond(422, "invalid_input", "The request is invalid.",
                Map.of("problems", List.of(Map.of("location", "body", "message", "Body is not valid JSON for this endpoint."))));
    }

    @ExceptionHandler(HttpMediaTypeNotSupportedException.class)
    ResponseEntity<Map<String, Object>> mediaType(HttpMediaTypeNotSupportedException ex) {
        return respond(415, "unsupported_media_type", "Send the request body as application/json.", Map.of());
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    ResponseEntity<Map<String, Object>> method(HttpRequestMethodNotSupportedException ex) {
        return respond(405, "method_not_allowed", "Method Not Allowed", Map.of());
    }

    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<Map<String, Object>> notFound(NoResourceFoundException ex) {
        return respond(404, "not_found", "Resource not found.", Map.of());
    }

    @ExceptionHandler(AsyncRequestNotUsableException.class)
    void clientGone(AsyncRequestNotUsableException ex) {
        // The browser closed a streaming response (e.g. "Stop generation"): nothing to send.
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<Map<String, Object>> unexpected(Exception ex) {
        // Never leak stack traces, paths or secrets to clients.
        log.error("unhandled error type={}", ex.getClass().getSimpleName(), ex);
        return respond(HttpStatus.INTERNAL_SERVER_ERROR.value(), "internal_error", "An unexpected error occurred.", Map.of());
    }
}
