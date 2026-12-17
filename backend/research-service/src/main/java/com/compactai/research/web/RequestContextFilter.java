package com.compactai.research.web;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import com.fasterxml.jackson.databind.ObjectMapper;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ReadListener;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletInputStream;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;
import jakarta.servlet.http.HttpServletResponse;

import com.compactai.research.config.ResearchProperties;

/**
 * Assigns {@code X-Request-ID}, enforces the request-body limit, adds security headers and
 * writes one structured access-log line per request.
 */
@Component("compactaiRequestContextFilter")
@Order(Ordered.HIGHEST_PRECEDENCE)
public class RequestContextFilter extends OncePerRequestFilter {

    public static final String MDC_REQUEST_ID = "request_id";
    private static final Pattern REQUEST_ID = Pattern.compile("^[A-Za-z0-9_\\-]{8,64}$");
    private static final Logger access = LoggerFactory.getLogger("compactai.access");

    private final int maxBodyBytes;
    private final ObjectMapper mapper;

    public RequestContextFilter(ResearchProperties properties, ObjectMapper mapper) {
        this.maxBodyBytes = properties.limits().maxRequestBytes();
        this.mapper = mapper;
    }

    @Override
    protected boolean shouldNotFilterAsyncDispatch() {
        return false;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String incoming = request.getHeader("X-Request-ID");
        String requestId = incoming != null && REQUEST_ID.matcher(incoming).matches()
                ? incoming : UUID.randomUUID().toString().replace("-", "");
        MDC.put(MDC_REQUEST_ID, requestId);
        long start = System.nanoTime();
        response.setHeader("X-Request-ID", requestId);
        response.setHeader("X-Content-Type-Options", "nosniff");
        response.setHeader("X-Frame-Options", "DENY");
        response.setHeader("Referrer-Policy", "no-referrer");
        response.setHeader("Cache-Control", "no-store");
        try {
            long length = request.getContentLengthLong();
            if (length > maxBodyBytes) {
                reject(response);
                return;
            }
            try {
                chain.doFilter(new LimitedRequest(request, maxBodyBytes), response);
            } catch (BodyTooLarge e) {
                if (!response.isCommitted()) {
                    response.reset();
                    response.setHeader("X-Request-ID", requestId);
                    reject(response);
                }
            } catch (ServletException e) {
                if (e.getRootCause() instanceof BodyTooLarge && !response.isCommitted()) {
                    response.reset();
                    reject(response);
                } else {
                    throw e;
                }
            }
        } finally {
            if (!request.isAsyncStarted()) {
                access.info("request method={} path={} status={} duration_ms={}", request.getMethod(),
                        request.getRequestURI(), response.getStatus(),
                        Math.round((System.nanoTime() - start) / 10_000.0) / 100.0);
            }
            MDC.remove(MDC_REQUEST_ID);
        }
    }

    private void reject(HttpServletResponse response) throws IOException {
        response.setStatus(413);
        response.setContentType("application/json");
        byte[] body = mapper.writeValueAsBytes(ErrorHandler.body("request_too_large", "Request body is too large.", null));
        response.getOutputStream().write(body);
    }

    static final class BodyTooLarge extends IOException {
        BodyTooLarge() { super("request body too large", null); }
    }

    /** Counts body bytes as they are read, so chunked uploads cannot bypass the limit. */
    static final class LimitedRequest extends HttpServletRequestWrapper {
        private final int limit;
        private ServletInputStream stream;

        LimitedRequest(HttpServletRequest request, int limit) {
            super(request);
            this.limit = limit;
        }

        @Override
        public ServletInputStream getInputStream() throws IOException {
            if (stream == null) {
                ServletInputStream inner = super.getInputStream();
                stream = new ServletInputStream() {
                    private long count;

                    private void add(long n) throws BodyTooLarge {
                        count += n;
                        if (count > limit) throw new BodyTooLarge();
                    }

                    @Override public int read() throws IOException {
                        int b = inner.read();
                        if (b >= 0) add(1);
                        return b;
                    }

                    @Override public int read(byte[] buf, int off, int len) throws IOException {
                        int n = inner.read(buf, off, len);
                        if (n > 0) add(n);
                        return n;
                    }

                    @Override public boolean isFinished() { return inner.isFinished(); }
                    @Override public boolean isReady() { return inner.isReady(); }
                    @Override public void setReadListener(ReadListener listener) { inner.setReadListener(listener); }
                };
            }
            return stream;
        }

        @Override
        public java.io.BufferedReader getReader() throws IOException {
            return new java.io.BufferedReader(new java.io.InputStreamReader(getInputStream(), StandardCharsets.UTF_8));
        }
    }
}
