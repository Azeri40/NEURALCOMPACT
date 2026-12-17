# CompactAI Backend

Java 21+ / Spring Boot 3.5 microservices. Each service is its own process with its own
database. The frontend only talks to the **gateway**.

```
                       ┌──────────────────────┐
  React (Vite :5173) ──►  gateway      :8080  │  Spring Cloud Gateway
        /api/**        │  routing · CORS ·    │  + Resilience4j circuit breakers
                       │  circuit breakers    │
                       └───┬──────────────┬───┘
          /api/auth/**     │              │   /api/scores/**
          /api/users/**    ▼              ▼
              ┌────────────────┐   ┌────────────────┐
              │ user-service   │   │ score-service  │
              │ :8081          │   │ :8082          │
              │ users.db (SQL) │   │ scores.db (SQL)│
              │ registrations  │   └────────────────┘
              │   .csv         │
              └────────────────┘
         Both trust the same signed JWT (common module)
```

## Modules

| Module          | Port | Responsibility                                                         |
| --------------- | ---- | ---------------------------------------------------------------------- |
| `gateway`       | 8080 | Single entry point; routes `/api/**`, CORS, 503 fallback when a service is down |
| `user-service`  | 8081 | Register, sign in, current user; BCrypt passwords; registration ledger |
| `score-service` | 8082 | Physics Lab scores and leaderboards                                    |
| `common`        | —    | JWT issue/verify, uniform JSON errors, SQLite DataSource factory       |

Code inside each service is organised by feature:

```
user-service/src/main/java/com/compactai/user/
├── auth/            AuthController + request/response DTOs
├── user/            User, UserRepository (plain SQL), UserService
├── registration/    UserRegisteredEvent, RegistrationLedger (CSV writer)
└── config/          Storage paths, SQLite DataSource, password encoder
```

## Where your data lives

By default everything is written to **`%USERPROFILE%\CompactAI\data`**
Override it with the `COMPACTAI_DATA_DIR` environment variable.

| File                | Written by    | Contents                                                       |
| ------------------- | ------------- | -------------------------------------------------------------- |
| `users.db`          | user-service  | SQLite database, `users` table (password stored as BCrypt hash) |
| `registrations.csv` | user-service  | One line appended per new registration: id, time, name, email, affiliation |
| `scores.db`         | score-service | SQLite database, `scores` table                                 |

The CSV line is written only after the database transaction commits, and it never contains
passwords. Open the databases with any SQLite tool, for example:

```sh
sqlite3 "%USERPROFILE%\CompactAI\data\users.db" "SELECT id, email, display_name, created_at FROM users;"
```

## Run

Prerequisites: JDK 21 or newer, Maven 3.9+.

```powershell
cd backend
.\start-all.ps1          # builds if needed, opens one window per service
.\stop-all.ps1           # stops all three
```

Or run a single service: `mvn -pl user-service -am spring-boot:run`.

Then start the frontend from the project root with `npm run dev`. Vite proxies `/api` to the gateway.

## Test

```sh
mvn test
```

Integration tests cover registration (SQL row + CSV line, no password leakage), duplicate
emails, login/`/me`, validation errors, leaderboard ranking and token checks.

## API

| Method | Path                                   | Auth   | Description                       |
| ------ | -------------------------------------- | ------ | --------------------------------- |
| POST   | `/api/auth/register`                   | —      | Create account → `{token, user}`  |
| POST   | `/api/auth/login`                      | —      | Sign in → `{token, user}`         |
| GET    | `/api/auth/me`                         | Bearer | Current user                      |
| GET    | `/api/users/stats`                     | —      | `{total}` registered users        |
| POST   | `/api/scores`                          | Bearer | Submit `{game, points, efficiency}` |
| GET    | `/api/scores/{game}/leaderboard?limit` | —      | Best round per player, ranked     |
| GET    | `/api/scores/{game}/me`                | Bearer | Your personal best                |

Errors always use one shape: `{status, error, message, fields, timestamp}`.

## Configuration

| Variable               | Default                            |
| ---------------------- | ---------------------------------- |
| `COMPACTAI_DATA_DIR`   | `${user.home}/CompactAI/data`      |
| `COMPACTAI_JWT_SECRET` | development secret, **change it for production**; must be identical for user-service and score-service |
| `USER_SERVICE_URL`, `SCORE_SERVICE_URL` | `http://localhost:8081`, `:8082` (used by the gateway) |
| `GATEWAY_PORT`, `USER_SERVICE_PORT`, `SCORE_SERVICE_PORT` | 8080, 8081, 8082 |
