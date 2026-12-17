package com.compactai.user.auth;

import java.util.Map;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.compactai.common.security.AuthenticatedUser;
import com.compactai.common.security.JwtService;
import com.compactai.user.auth.dto.AuthResponse;
import com.compactai.user.auth.dto.LoginRequest;
import com.compactai.user.auth.dto.RegisterRequest;
import com.compactai.user.auth.dto.UserResponse;
import com.compactai.user.user.User;
import com.compactai.user.user.UserService;

import jakarta.validation.Valid;

@RestController
@RequestMapping("/api")
public class AuthController {

    private final UserService userService;
    private final JwtService jwt;

    public AuthController(UserService userService, JwtService jwt) {
        this.userService = userService;
        this.jwt = jwt;
    }

    @PostMapping("/auth/register")
    @ResponseStatus(HttpStatus.CREATED)
    public AuthResponse register(@Valid @RequestBody RegisterRequest request) {
        User user = userService.register(request.email(), request.displayName(), request.password(), request.affiliation());
        return session(user);
    }

    @PostMapping("/auth/login")
    public AuthResponse login(@Valid @RequestBody LoginRequest request) {
        return session(userService.authenticate(request.email(), request.password()));
    }

    @GetMapping("/auth/me")
    public UserResponse me(@RequestHeader(value = HttpHeaders.AUTHORIZATION, required = false) String authorization) {
        AuthenticatedUser caller = jwt.requireUser(authorization);
        return UserResponse.from(userService.get(caller.id()));
    }

    @GetMapping("/users/stats")
    public Map<String, Long> stats() {
        return Map.of("total", userService.count());
    }

    private AuthResponse session(User user) {
        return new AuthResponse(jwt.issue(user.toIdentity()), jwt.ttlSeconds(), UserResponse.from(user));
    }
}
