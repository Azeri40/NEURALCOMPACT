package com.compactai.research.config;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;
import java.util.regex.Pattern;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.AnonymousAuthenticationFilter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;
import org.springframework.web.filter.OncePerRequestFilter;

import com.compactai.common.security.AuthenticatedUser;
import com.compactai.common.security.JwtService;
import com.compactai.common.web.ApiException;
import com.compactai.research.web.ErrorHandler;
import com.fasterxml.jackson.databind.ObjectMapper;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

/**
 * Stateless security.
 *
 * <ul>
 *   <li>A signed-in user's JWT (issued by the user-service) is optional and identifies the caller.</li>
 *   <li>{@code COMPACTAI_API_TOKEN}, when set, protects every non-health endpoint (team deployments).</li>
 *   <li>Requests the gateway marks as remote ({@code X-CompactAI-Remote}, set after it verified the
 *       Vercel proxy key) can never control GPU jobs. This service listens on 127.0.0.1 only, so the
 *       marker cannot be forged from outside.</li>
 * </ul>
 * CORS here is a second layer only; CORS is not authentication.
 */
@Configuration
public class SecurityConfig {

    public static final String CALLER = "compactai.caller";
    public static final Pattern CLIENT_ID = Pattern.compile("^[A-Za-z0-9\\-]{16,64}$");

    /** Who is calling. {@code userId} is null for anonymous callers. */
    public record Caller(Long userId, String displayName, boolean team, boolean remote, String clientId) {
        /** Stable owner key for per-user data (Fizi conversations). */
        public String ownerKey() {
            if (userId != null) return "u:" + userId;
            if (clientId != null) return "c:" + clientId;
            return null;
        }
    }

    public static Caller caller(HttpServletRequest request) {
        Object c = request.getAttribute(CALLER);
        return c instanceof Caller caller ? caller : new Caller(null, null, false, true, null);
    }

    @Bean
    SecurityFilterChain filterChain(HttpSecurity http, ResearchProperties properties, JwtService jwt, ObjectMapper mapper) throws Exception {
        http.csrf(AbstractHttpConfigurer::disable) // stateless JSON API, no cookies
                .cors(c -> c.configurationSource(cors(properties)))
                .sessionManagement(s -> s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .requestCache(AbstractHttpConfigurer::disable)
                .headers(h -> h.cacheControl(cc -> cc.disable()).frameOptions(f -> f.deny()))
                .addFilterBefore(new CallerFilter(properties, jwt, mapper), AnonymousAuthenticationFilter.class)
                .authorizeHttpRequests(a -> a
                        .requestMatchers(HttpMethod.OPTIONS, "/**").permitAll()
                        .anyRequest().permitAll()); // per-endpoint rules are enforced in CallerFilter / controllers
        return http.build();
    }

    private static CorsConfigurationSource cors(ResearchProperties properties) {
        CorsConfiguration config = new CorsConfiguration();
        config.setAllowedOrigins(properties.allowedOrigins());
        config.setAllowedMethods(List.of("GET", "POST", "DELETE"));
        config.setAllowedHeaders(List.of("Content-Type", "Authorization", "X-Request-ID", "X-CompactAI-User", "X-Fizi-Client"));
        config.setExposedHeaders(List.of("X-Request-ID"));
        config.setAllowCredentials(false);
        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", config);
        return source;
    }

    static final class CallerFilter extends OncePerRequestFilter {
        private final ResearchProperties properties;
        private final JwtService jwt;
        private final ObjectMapper mapper;
        private final byte[] apiToken;

        CallerFilter(ResearchProperties properties, JwtService jwt, ObjectMapper mapper) {
            this.properties = properties;
            this.jwt = jwt;
            this.mapper = mapper;
            this.apiToken = properties.apiToken() == null ? null : ("Bearer " + properties.apiToken()).getBytes(StandardCharsets.UTF_8);
        }

        @Override
        protected boolean shouldNotFilterAsyncDispatch() {
            return true;
        }

        private static boolean open(String path) {
            return path.equals("/health") || path.equals("/ready") || path.startsWith("/actuator/health");
        }

        @Override
        protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
                throws ServletException, IOException {
            boolean remote = "1".equals(request.getHeader("X-CompactAI-Remote"));
            String auth = request.getHeader("Authorization");
            boolean team = apiToken != null && auth != null && MessageDigest.isEqual(apiToken, auth.getBytes(StandardCharsets.UTF_8));
            AuthenticatedUser user = null;
            if (!team && auth != null && auth.startsWith("Bearer ")) {
                try {
                    user = jwt.requireUser(auth);
                } catch (ApiException e) {
                    user = null; // an invalid or expired session is treated as anonymous
                }
            }
            String client = request.getHeader("X-Fizi-Client");
            Caller caller = new Caller(user == null ? null : user.id(), user == null ? null : user.displayName(), team, remote,
                    client != null && CLIENT_ID.matcher(client).matches() ? client : null);
            request.setAttribute(CALLER, caller);

            String path = request.getRequestURI();
            if (apiToken != null && !team && user == null && !open(path) && !"OPTIONS".equals(request.getMethod())) {
                deny(response, 401, "unauthorized", "Missing or invalid API token.");
                return;
            }
            if (user != null || team) {
                var authorities = List.of(new SimpleGrantedAuthority(team ? "ROLE_TEAM" : "ROLE_USER"));
                SecurityContextHolder.getContext().setAuthentication(
                        new UsernamePasswordAuthenticationToken(user != null ? "user:" + user.id() : "team", null, authorities));
            }
            chain.doFilter(request, response);
        }

        private void deny(HttpServletResponse response, int status, String code, String message) throws IOException {
            response.setStatus(status);
            response.setContentType("application/json");
            response.getOutputStream().write(mapper.writeValueAsBytes(ErrorHandler.body(code, message, null)));
        }
    }
}
