# ADR-001 — UI və backend-in Python-a köçürülməsi (Streamlit + FastAPI)

- **Status:** Qəbul edildi (2026-12-15)
- **Müəllif:** Əli Hüseynli (UI Integration & Backend Lead)
- **Əlaqəli PDF bölmələri:** §5 Technical Stack (s. 14), §8.2 (s. 21–23), §12 Git Repository Structure (s. 44)

## Kontekst

PDF §8.2 deyir: “Mövcud UI-nin auditi və inteqrasiya planı (UI-ni sıfırdan yazmaq tapşırığı yoxdur)” və
`frontend/` qovluğunu “mövcud UI (Əlinin kodu) + src/api/client.*” kimi təsvir edir. Mövcud UI React + TypeScript +
Vite ilə yazılıb (`src/`), backend isə Java Spring Boot mikroservisləridir (`backend/gateway`, `user-service`,
`score-service`) və hesablar + “Physics Lab” oyununun liderlər cədvəli üçündür — PDF-in API-sində yoxdur.

Əlinin əlavə tələbi: komandanın yazdığı **bütün yeni tətbiq kodu yalnız Python** olmalıdır (JS/TS/Java/Node yoxdur).

## Qərar

1. Yeni UI **Streamlit** ilə yazılır (`frontend/`), yalnız native komponentlər, Plotly qrafikləri; əl ilə HTML/CSS/JS yoxdur.
2. Backend **FastAPI** modular monolith kimi `backend/app/` paketində yazılır (PDF §8.2 bənd 10 ilə eyni yollar).
3. React UI (`src/`, `public/`, `index.html`, `package.json`) və Java modulları (`backend/*/pom.xml`) **silinmir və dəyişdirilmir**;
   onlar git tarixçəsində və yerində “legacy” kimi qalır. Yeni Python paketi Maven modulları ilə yanaşı `backend/app/` altındadır.
4. Vizual kimlik saxlanılır: rəng palitrası (`src/style.css`: ink `#171717`, canvas `#fafaf7`, line `#e7e7e1`, lime `#d5eb55`),
   loqo (`public/favicon.svg` → `frontend/assets/compactai_mark.svg`), naviqasiya strukturu (Home, Workspace, Devices,
   Experiments, Benchmarks, Exports) — bax `frontend/navigation.py`, `.streamlit/config.toml`.

## Nəticələr

- `npm`/Node build tələb olunmur; bütün komponentlər `pytest` + Streamlit `AppTest` ilə test olunur.
- Streamlit daxilən brauzer texnologiyaları işlədir — bu, bizim yazdığımız kod deyil (tələbə uyğundur).
- PDF-dəki “mövcud UI-yə inteqrasiya qatı” (ApiClient, RunDashboard, IVPlot, PhysicsTable, ReplayPlayer) Python-da:
  `frontend/api_client.py`, `frontend/views/dashboard.py`, `frontend/charts/iv_curves.py`, `frontend/views/physics.py`,
  `frontend/views/replay.py`.
- Java servisləri (hesab, oyun) bu layihənin PDF-scope-unda deyil; onlar dəyişdirilmədən qalır.
