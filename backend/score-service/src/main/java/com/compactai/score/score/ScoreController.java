package com.compactai.score.score;

import java.util.List;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.compactai.common.security.AuthenticatedUser;
import com.compactai.common.security.JwtService;
import com.compactai.score.score.ScoreService.SubmissionResult;
import com.compactai.score.score.dto.SubmitScoreRequest;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;

@RestController
@Validated
@RequestMapping("/api/scores")
public class ScoreController {

    private static final String GAME_ID = "[a-z0-9-]{1,40}";

    private final ScoreService scoreService;
    private final JwtService jwt;

    public ScoreController(ScoreService scoreService, JwtService jwt) {
        this.scoreService = scoreService;
        this.jwt = jwt;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public SubmissionResult submit(@RequestHeader(value = HttpHeaders.AUTHORIZATION, required = false) String authorization,
            @Valid @RequestBody SubmitScoreRequest request) {
        AuthenticatedUser player = jwt.requireUser(authorization);
        return scoreService.submit(player, request.game(), request.points(), request.efficiency());
    }

    @GetMapping("/{game}/leaderboard")
    public List<LeaderboardEntry> leaderboard(@PathVariable @Pattern(regexp = GAME_ID) String game,
            @RequestParam(defaultValue = "10") @Min(1) @Max(50) int limit) {
        return scoreService.leaderboard(game, limit);
    }

    @GetMapping("/{game}/me")
    public ResponseEntity<Score> personalBest(@PathVariable @Pattern(regexp = GAME_ID) String game,
            @RequestHeader(value = HttpHeaders.AUTHORIZATION, required = false) String authorization) {
        AuthenticatedUser player = jwt.requireUser(authorization);
        return ResponseEntity.of(scoreService.personalBest(player, game));
    }
}
