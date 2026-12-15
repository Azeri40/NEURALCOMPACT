# ADR-002 — Read-only Results Storage və artifact provenance

- **Status:** Qəbul edildi (2026-12-15)
- **Əlaqəli:** PDF §8.2 bənd 11 (`RunStore`), §10.6 qayda R7 (runs/ write-once), §18 (rəqəmlərin mənbəyi)

## Qərar

- Backend `runs/` qovluğuna **yalnız oxuma** ilə daxil olur (`backend/app/storage.py::RunStore`). Heç bir endpoint
  `runs/`-a yazmır, silmir, dəyişmir. Yazan yalnız run-ın öz training/export prosesidir.
- Hər oxunan rəqəm `Provenance(run_id, artifact, sha256, key, recorded_at, fixture)` ilə qaytarılır; `sha256` məhz oxunan
  byte-ların hash-idir (UI onu göstərir).
- Çatışmayan dəyər **heç vaxt 0 deyil**: `value=null` və `status="not_available" | "not_applicable"`.
- Checkpoint-lər (`*.pt`, `*.ckpt`, pickle və s.) siyahıda görünür, amma **heç vaxt serve və ya deserialize edilmir**.
- YAML yalnız `yaml.safe_load` ilə; JSONL tail-read (son yarımçıq sətir atlanır və sayılır); CSV sətir limiti.
- Fixture run-lar `_` prefiksi ilə başlayır və hər yerdə `is_fixture=true` / “DEVELOPMENT / TEST FIXTURE” etiketi daşıyır.

## Səbəb

PDF-in əsas prinsipi: “hər rəqəm run_id-yə klikləməklə izlənə bilsin” və agent heç vaxt rəqəm uydurmasın. Read-only
qat + hash provenance bu prinsipi texniki cəhətdən məcburi edir.
