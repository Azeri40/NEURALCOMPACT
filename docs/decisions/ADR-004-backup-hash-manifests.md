# ADR-004 — Backup-da mənbə hash-ləri server tərəfli manifestdən gəlir

- **Status:** Qəbul edildi (2026-12-15)
- **Əlaqəli:** PDF §8.2 bənd 8 və 14, §10.12 (s. 41), qayda R7

## Kontekst

Jupyter Contents API faylın SHA-256-sını vermir. Yalnız laptopda hesablanan hash “endirilən fayl özü ilə eynidir”
deməkdir — serverdəki ilə eyni olduğunu sübut etmir. `runs/` write-once olduğu üçün manifesti run qovluğuna yazmaq olmaz.

## Qərar

- Serverdə (JupyterLab terminalında, CPU) `scripts/make_backup_manifest.py` işləyir və
  `<TEAM_DIR>/backups/manifests/<run_id>.json` yazır (`runs/`-a toxunmur, dəyişməyən faylları yenidən hash etmir).
- Laptopda `scripts/pull_backup.py` faylı `.part`-a stream edir, hash-i manifestlə müqayisə edir:
  `verified` (uyğun), `unverified` (manifestdə yoxdur — yalnız lokal hash məlumdur), `failed` (uyğunsuzluq/xəta).
- Uyğunsuz byte-lar atılır; artıq `verified` olan nüsxə heç vaxt pis məlumatla əvəz olunmur.
- `backup_log.csv` hər fayl üçün sətir saxlayır; token heç vaxt log-a düşmür (`redact_text`).

## Nəticə

PDF testi “təsadüfi 3 faylın hash-i server və laptopda eynidir” `python scripts/verify_backup.py --sample 3 --remote`
ilə yerinə yetirilir. 5 günlük ardıcıl backup tələbi yalnız real icra ilə təsdiqlənə bilər (pending).
