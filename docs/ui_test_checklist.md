# UI test checklist — 12 ssenari (PDF §8.2 bənd 14)

**İcra mühiti (bütün sətirlər üçün):** Windows 11 Pro, Python 3.13.9, `.venv` (`requirements-ali.txt`), backend +
frontend lokal (`python scripts/run_local.py --dev`, 127.0.0.1), **DEVELOPMENT / TEST FIXTURE** data
(`tests/fixtures/dev_runs.py`), Microsoft Edge headless (screenshot-lar). Tarix: 2026-12-15.

**Statuslar:** PASS — real yoxlanıldı · FAIL — yoxlama uğursuz · BLOCKED — xarici asılılıq yoxdur · NOT RUN — icra olunmayıb.

> Vacib: bütün PASS-lar fixture data ilə yoxlanılıb. PDF-in DoD-u (real run ilə demo 3 dəfə) ayrıca, real run-lar
> gəldikdən sonra təkrarlanmalıdır (sütun “Real data”).

| # | Ssenari | Addımlar | Gözlənilən nəticə | Faktiki nəticə | Status (fixture) | Real data | Sübut |
|---|---------|----------|-------------------|----------------|------------------|-----------|-------|
| 1 | Tətbiq uğurla başlayır | `python scripts/run_local.py --dev` | Backend `/health` 200, Streamlit URL çap olunur | Backend sağlam, UI 8511-də açıldı | PASS | NOT RUN | `scripts/run_local.py`; screenshot `01_home.png` |
| 2 | Backend sağlamlığı görünür | Home → “System status”; sidebar badge | 5 komponent statusu (storage, templates, agent, ledger, gateway) | Hamısı göstərildi; Gateway “Not connected” | PASS | NOT RUN | `01_home.png`; `test_home_shows_status_and_counts` |
| 3 | Tamamlanmış eksperimentlər siyahıdadır | Experiments səhifəsi | Cədvəl, filtr, səhifələmə, fixture etiketi | 5 run, filtrlər işləyir | PASS | BLOCKED (real run yoxdur) | `test_experiments_table`; `GET /runs` smoke |
| 4 | Seçilmiş run real metadata göstərir | Dashboard `?run=<id>` → Overview | template, model, seed, dataset hash, git SHA, Slurm job, config | Hamısı `meta.json`/`config.yaml`-dan | PASS | BLOCKED | `02_dashboard_overview.png`; `test_dashboard_completed_run_shows_real_metadata_and_iv` |
| 5 | Training loss artifact-dan | Dashboard → Training | `metrics.jsonl`-dan loss qrafiki + source caption; aktiv run-da progress | Qrafik + “Source: …/metrics.jsonl”; RUNNING run-da 120/400 | PASS | BLOCKED | `test_dashboard_running_run_shows_progress`; `tests/frontend/test_charts.py::test_loss_figure_empty_and_log` |
| 6 | I–V linear və log | Dashboard → Accuracy & I–V → “Log \|Id\|”/“Linear Id” | Log oxunda yalnız müsbət \|Id\|, 0/NaN atılır və sayılır; linear-da işarə saxlanır | Hər iki rejim; reference solid mavi, model kəsik narıncı | PASS | BLOCKED | `test_iv_log_axis_has_no_nonpositive_values_and_units`, `test_iv_linear_axis_preserves_sign` |
| 7 | Physics statusları + provenance | Physics səhifəsi | Hər sətir: ölçü, tolerans, PASS/FAIL/N/A, izah, mənbə + sha256 | Göstərildi; charge conservation N/A | PASS | BLOCKED (Tural-ın report-u) | `04_physics.png`; `test_physics_list_shape_with_string_status` |
| 8 | Müqayisə uyğunsuz protokolu xəbərdar edir | Benchmarks & Comparison → hard-PCNN + MLP | “not directly comparable” + dataset/protokol xəbərdarlığı; ranking yoxdur | Xəbərdarlıqlar göründü | PASS | BLOCKED | `test_comparison_warns_on_incompatible_protocols` |
| 9 | Verilog-A və SPICE baxış/endirmə təhlükəsiz | Exports & SPICE | `.va` kodu + Download; SPICE cədvəli/qrafikləri; checkpoint serve olunmur | Göstərildi; `.pt` 403 | PASS | BLOCKED (Samur-un artifact-ları) | `08_simulation.png`; `test_simulation_page_offers_verilog_a`; security testləri |
| 10 | Səhv giriş, failed job, əlçatmaz servis aydın xəta verir | FAILED run; Jobs; agent disabled; backend dayandırılıb | Aydın mesajlar, “Agent unavailable — live integration is not currently connected.” | Hamısı göstərildi | PASS | NOT RUN | `test_dashboard_failed_run_is_explicit`, `test_chat_agent_unavailable_message`, `test_home_backend_offline_shows_error`, `06_jobs.png` |
| 11 | Replay training başlatmır | `/?replay=<id>` → Next/Show all | “REPLAY — Previously completed experiment.” etiketi, orijinal tarix; run qovluğu dəyişmir; agent/gateway lazım deyil | Etiket görünür; fayl sistemi dəyişmədi | PASS | BLOCKED (real tamamlanmış run) | `03_replay.png`; `test_offline_replay_without_agent_or_gateway`; `test_replay_label_and_no_training` |
| 12 | Backup hash uyğunsuzluğunu aşkarlayır | Saxta Jupyter server; korlanmış ötürmə; lokal faylı dəyiş | `failed` + “SHA-256 mismatch”; köhnə verified nüsxə qalır; `verify_backup` “mismatch” | Hamısı təsdiqləndi | PASS | BLOCKED (server token) | `tests/backup/test_backup.py::test_hash_mismatch_is_failed_and_never_replaces_verified_copy`, `test_verify_backup_detects_mismatch_and_missing` |

## Real data ilə təkrar (pending)

Real run-lar (`runs/`) Polad/Samur/Tural-dan gələndən sonra:
1. `.env`-də `COMPACTAI_TEAM_DIR`-i real komanda qovluğuna (və ya backup nüsxəsinə) yönəlt; `COMPACTAI_MODE=live`.
2. Yuxarıdakı 12 ssenarini əl ilə keç; “Real data” sütununu PASS/FAIL ilə doldur; screenshot-ları `docs/ali/evidence/screenshots/real/`-a qoy.
3. Demo ssenarisini (PDF §19) **3 dəfə ardıcıl** keç və nəticəni `docs/ali/verification_report.md`-yə yaz.
