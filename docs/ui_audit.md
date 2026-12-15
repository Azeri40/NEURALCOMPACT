# UI Audit — CompactAI (PDF §8.2, addım 1)

**Müəllif:** Əli Hüseynli · **Tarix:** 2026-12-15 · **Status:** tamamlandı
Bu fayl mövcud UI barədə yeganə mənbədir (PDF §8.2 bənd 9.1).

> **Komanda repozitoriyası (NEURALCOMPACT) üzrə əlavə (2026-12-15):** aşağıda audit olunan React/Java UI Əlinin
> ayrıca lokal repozitoriyasındadır və komanda repozitoriyasına **köçürülməyib**. Komanda repozitoriyasında `frontend/`-də
> yalnız `README.md` (npm/Vite contract-ı) var idi; backend skeleti `backend/app/main.py` (`/api/*`) idi. Hər ikisi Python
> UI və `create_app()` ilə əvəzləndi, `/api/*` contract-ı isə dəyişmədən saxlanıldı (ADR-006).

## 1. Mövcud arxitektura (audit anında, commit `7fa2c62`)

| Qat | Texnologiya | Yer | Qeyd |
|-----|-------------|-----|------|
| Frontend | React 18 + TypeScript + Vite, `react-router`, `recharts`, `three.js` | `src/`, `index.html`, `public/`, `dist/` | Əlinin əvvəlki UI-si |
| Backend | Java Spring Boot mikroservisləri (Maven) | `backend/gateway` :8080, `backend/user-service` :8081, `backend/score-service` :8082, `backend/common` | Hesab qeydiyyatı + “Physics Lab” oyununun liderlər cədvəli |
| Saxlama | Lokal SQLite + `registrations.csv` | `%USERPROFILE%\CompactAI\data` | Yalnız hesablar/oyun xalları |
| CI | GitHub Actions | `.github/workflows/deploy.yml` | Statik saytın deploy-u |

**Nəticə:** mövcud backend PDF-in API-sini (chat, runs, templates, jobs, artifacts) **təmin etmir**; PDF scope-u üçün
backend tamamilə əlavə olunmalı idi. UI Python deyil (Əlinin Python-only tələbi) → köçürmə lazımdır (ADR-001).

## 2. Mövcud ekranlar (`src/data.ts` naviqasiyası)

| Ekran | Fayl | Funksiya | Data mənbəyi | Vəziyyət |
|-------|------|----------|--------------|----------|
| Home | `src/pages/Home.tsx` | Brend, layihə təsviri, pipeline (Data → Physics → Training → Verilog-A), 3D səhnə | statik mətn | İşləyir, rəqəm yoxdur |
| AI Workspace | `src/pages/Workspace.tsx` | Chat interfeysi | backend yoxdur → “Backend offline” | Agent inteqrasiyası **yoxdur** |
| Device Library | `src/pages/Devices.tsx` | FinFET/RRAM kartları | `src/data.ts` **hardcoded** spesifikasiya | Mətn mock-dur, rəqəm yoxdur |
| Experiments | `src/pages/Experiments.tsx` | Eksperiment cədvəli | boş | Run oxunmur |
| Benchmarks | `src/pages/Benchmarks.tsx` + `ResultChart.tsx` | Müqayisə cədvəli və qrafik | boş → “Awaiting measured results”, “No logged data” | Rəqəm uydurulmayıb ✔ |
| Lab | `src/pages/Lab.tsx`, `src/game/*` | “Gate Keeper” oyunu | Java score-service | PDF scope-undan kənar |
| Exports | `src/pages/Exports.tsx` | Verilog-A export səhifəsi | boş | Artifact oxunmur |
| Team | `src/pages/Team.tsx` | Komanda üzvləri | `src/data.ts` | Statik |
| Join | `src/pages/Join.tsx` | Qeydiyyat | Java user-service | PDF scope-undan kənar |

Komponentlər: `Layout.tsx` (sidebar/naviqasiya), `CommandPalette.tsx`, `ResultChart.tsx` (recharts), `Leaderboard.tsx`,
`Logo.tsx` (tünd yuvarlaq kvadrat + lime “C” qövsü + sarı nöqtə), `Motion.tsx`.

## 3. Mock / hardcoded data inventarı

| Yer | Məzmun | Risk | Qərar |
|-----|--------|------|-------|
| `src/data.ts::devices` | FinFET/RRAM giriş/çıxış/constraint siyahıları | RRAM constraint-ləri (“Set / reset hysteresis”) PDF §13.8-in quasi-static RRAM şablonu ilə uyğun gəlmir | Yeni UI template-ləri yalnız `device_templates/*/template.yaml`-dan oxuyur |
| `src/data.ts::team`, `project` | Ad və başlıq | Yoxdur | Mətn kimi saxlanıldı |
| Benchmarks/ResultChart | Boş vəziyyət mətnləri | Yoxdur — rəqəm uydurulmayıb | Eyni prinsip davam etdirildi (“Not available”) |
| Elmi rəqəm | **Yoxdur** | — | `tests/frontend/test_no_hardcoded_metrics.py` bunu avtomatik yoxlayır |

## 4. Çatışmayan funksionallıq və inteqrasiya tələbləri

1. Backend API (PDF §8.2 bənd 2): `POST /chat`, `GET /runs`, `GET /runs/{id}`, `/metrics`, `/artifacts/{path}`, `/templates`, `/jobs`, `POST /runs/{id}/cancel`.
2. Results Storage (`runs/` read-only, path traversal qoruması).
3. Agent (Ruslan `run_agent`) və Job Gateway (`jobs.db`) inteqrasiyası; job status polling (5 s).
4. Dashboard panelləri: loss, I–V log/lin, physics, FoM, baseline müqayisəsi, Verilog-A, SPICE, run ID, config.
5. Replay mode `?replay=<run_id>`; off-server backup.

Hamısı həyata keçirildi — bax `docs/ali/requirements_traceability.md`.

## 5. Python miqrasiyası və dizaynın qorunması

| Element | Orijinal | Yeni (Python) |
|---------|----------|---------------|
| Rəng palitrası | `src/style.css`: ink `#171717`, canvas `#fafaf7`, line `#e7e7e1`, lime `#d5eb55`, sun `#f5dc65`, graphite `#2b2d2f` | `.streamlit/config.toml` (eyni ink/canvas/border); qrafik seriya rəngləri ayrıca validasiya olunmuş palitra (`frontend/charts/__init__.py`) |
| Loqo | `public/favicon.svg` | `frontend/assets/compactai_mark.svg` (`st.logo`, `page_icon`) |
| Naviqasiya | Home · AI Workspace · Device Library · Experiments · Benchmarks · Exports | Eyni adlar + Results Dashboard, Physics, Jobs, Replay, Settings (`frontend/navigation.py`) |
| Boş vəziyyətlər | “Awaiting measured results” | “Not available” / “Not generated yet” + izah |
| Lab/Join/Team | Oyun və hesablar | PDF scope-undan kənar; React versiyasında qalır, köçürülmədi |

Orijinal kod silinmədi: `src/`, `public/`, `package.json`, Java modulları yerindədir (ADR-001).

## 6. Təhlükəsizlik müşahidələri (audit anında)

- `.gitignore` `.env.*`-i ignore edirdi, amma `!.env.example` yox idi; Python/secret/run nümunələri yox idi → genişləndirildi.
- Java servislərində CORS konfiqurasiyası və token saxlanması bu auditin scope-undan kənardır (dəyişdirilmədi).
- Yeni backend: lokal default (`127.0.0.1`), qeyri-lokal host üçün `API_TOKEN` məcburi, CORS `*` qadağandır.

## 7. Prioritetlər (icra sırası)

1. Backend contract + storage + security (P0) → 2. Dashboard + charts (P0) → 3. Agent/Jobs adapterləri (P0, xarici asılılıq)
→ 4. Replay (P0, demo fallback) → 5. Backup (P0, gündəlik) → 6. Testlər, sənədlər, polish.

## 8. Screenshot-lar

Yeni UI-nin screenshot-ları `docs/ali/evidence/screenshots/` qovluğundadır (development fixture-ləri ilə çəkilib və
üzərində “DEVELOPMENT / TEST FIXTURE” etiketi görünür). Report üçün real run-larla yenidən çəkilməlidir.
