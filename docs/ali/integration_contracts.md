# İnteqrasiya contract-ları — komanda üzvləri Əlinin backend/UI-sinə necə qoşulur

**Sahibi:** Əli Hüseynli · **Versiya:** 1.0 (2026-12-15) · **API:** `docs/api/openapi.yaml` (generator: `scripts/generate_openapi.py`)

Ümumi qaydalar:
- Backend `runs/<run_id>/`-u **yalnız oxuyur** (ADR-002). Faylları yazan sizsiniz; tamamlanmış run-a yazmırıq və siz də yazmayın (R7, `notes.md` istisna).
- Fayl yoxdursa UI “Not generated yet” göstərir; rəqəm yoxdursa `null` yazın — **0 yazmayın** (0 həqiqi ölçü kimi göstərilər).
- NaN/Infinity qəbul olunur və `null`-a çevrilir. Vahidlər SI-dir (A, V, s, F, Ω); fraksiyalar 0–1 (UI `%` kimi göstərir).
- Run ID formatı: `<template>-<model>-<YYYYMMDD>-<HHMMSS>-<shortsha>`, regex `^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,127}$`, `..` qadağandır.
  `_` ilə başlayan run-lar **test fixture** sayılır və hər yerdə belə etiketlənir.

Yoxlamaq üçün: run qovluğunuzu `TEAM_DIR/runs/` altına qoyun və
```bash
python -m uvicorn backend.app.main:app --port 8000
curl http://127.0.0.1:8000/runs/<run_id>/metrics
```

---

## 0. Komanda repozitoriyasındakı real contract-lar (NEURALCOMPACT `main` 0255c00) — artıq dəstəklənir

Bu bölmə komandanın **hazırda işləyən** kodudur; aşağıdakı 1–4-cü bölmələr PDF layout-u üçün təklif olunan əlavə formatlardır.
Backend əvvəlcə PDF artifact-larını, onlar yoxdursa `run.json`-u oxuyur (ADR-006).

| Mənbə (sahib) | Fayl / funksiya | Backend-də istifadə | Test |
|---|---|---|---|
| Ruslan / Tural | `runs/<id>/run.json` (`neuralcompact/runs.py`) | `RunStore.read_run_record`, status, template, `created_at`, `wall_seconds`, `config` | `tests/integration/test_team_pipeline.py` |
| Polad | `run.json → training.history` = `[{epoch (0-based), train_loss, val_latent_mse}]` | `/runs/{id}/loss` (`val_latent_mse` → `val_loss`; progress = (epoch+1)/`config.training.epochs`) | `test_loss_history_simulation_and_replay` |
| Polad / Tural | `run.json → metrics.fit`, `metrics.figures_of_merit` (`fom_error`: `{reference, model, abs_error, rel_error}`, açarlar `vth_lin_V`, `ss_mV_per_dec`, `dibl_mV_per_V`, `ion_A`, `ioff_A`, `ion_ioff`; RRAM: `v_set_V`, `v_reset_V`, `on_off_ratio`, `hysteresis_area`) | `/runs/{id}/benchmark` | `test_every_benchmark_value_is_traceable_to_run_json` |
| Tural | `run.json → metrics.physics` = `[{check, value, tol, passed, along?, note?}]` (smoothness: `max_rel_d1_jump`, `d2_sign_changes`) | `/runs/{id}/physics` | `test_physics_rows_match_recorded_checks` |
| Samur | `runs/<id>/model.va`, `model.json`; `metrics.spice` = `{check, status: passed/failed/skipped, wall_seconds, newton_iterations, reason?}` | `/runs/{id}/simulation`, artifact download | `test_loss_history_simulation_and_replay` |
| Tural | `device_templates/<name>/template.yaml` + `template.py` + `README.md` | `/templates` (status `available` = yaml + template.py + README) | `test_templates_from_team_registry` |
| Ruslan | `backend.app.agent.orchestrator.run_agent(question, history) → {answer, run_ids, trace[{tool, input, run_id|error}], ungrounded_numbers, stop_reason}` | `AGENT_MODE=direct` (default modul), `ANTHROPIC_API_KEY` tələb olunur | `test_chat_through_real_agent_loop_is_grounded` |

**Qeydlər komanda üçün (təkliflər, məcburi deyil):**
- `val_latent_mse` latent fəzada MSE-dir, `train_loss` isə penalty-lər daxil — UI onları eyni qrafikdə göstərir; adlar fərqli olduğu üçün qrafik izahında qeyd edilib.
- Run qeydində `model` adı (məs. `"hard_pcnn"`) olsa, müqayisə səhifəsi modelləri adla qruplaşdıra bilər; hazırda “Not available” göstərilir.
- Agent trace-ə tool nəticəsinin qısa xülasəsi (`output_summary`) əlavə olunsa, replay-də müşahidələr də görünər.

## 1. Tural — physics report, template, FoM

### 1.1 `runs/<run_id>/physics_report.json`
Qəbul olunan iki forma (`backend/app/services/metrics_service.py::MetricsService.physics`):

```json
{"overall_pass": true,
 "checks": [
   {"name": "zero_current", "passed": true, "value": 3.1e-16, "tolerance": 1e-12, "unit": "A", "explanation": "max |Id| at Vds=0"},
   {"name": "gummel_symmetry", "passed": true, "value": 0.004, "tolerance": 0.01},
   {"name": "charge_conservation", "applicable": false}
 ]}
```
və ya `{"zero_current": {"passed": true, "value": ..., "tolerance": ...}, ...}`.
- Status sahələri: `passed`/`pass`/`ok`/`status` (`true/false`, `"pass"/"fail"`, `"n/a"`). `applicable: false` → “N/A”.
- Ölçü: `value`/`measured`/`metric`; tolerans: `tolerance`/`threshold`/`tol`. **UI threshold-ları özü təyin etmir.**
- Tanınan adlar: `zero_current`, `gummel_symmetry`, `smoothness`, `monotonicity`, `passivity`, `charge_conservation` (alias-lar da var).
- `overall_pass` yoxdursa: hər hansı `fail` → fail; yoxsa pass; heç biri qərar verməyibsə “Not available”.
- Gummel əyrisi (istəyə bağlı): `curves/gst.csv` (`vx`, + törəmə sütunları) və ya `figures/gst.png`.

### 1.2 `device_templates/<template_id>/template.yaml` + `TEMPLATE_CARD.md`
`template_id` regex: `^[a-z0-9][a-z0-9_]{0,63}$`. Oxunan sahələr (`backend/app/services/template_service.py`):
`name, device, description, status (available|ready|planned|draft…), inputs, outputs, constraints, models,
data_source, sweep, fom, capabilities`. `status` `available|ready|implemented|stable|p0`-dan biri deyilsə UI “Not complete” göstərir; `status` yoxdursa `TEMPLATE_CARD.md`-nin varlığına baxılır.
YAML yalnız `safe_load` ilə oxunur.

### 1.3 FoM-lar — `benchmark.json` daxilində (bax 2.2)

---

## 2. Polad — training metrics, benchmark, curves

### 2.1 `runs/<run_id>/metrics.jsonl` (hər epoch bir sətir, append-only)
```json
{"epoch": 120, "train_loss": 0.0123, "val_loss": 0.0151, "lr": 0.001, "time_s": 431.2}
```
- `epoch` = **tamamlanmış epoch sayı (1-dən)**. Progress = `epoch / config.yaml:epochs` — hər ikisi olmasa UI progress göstərmir.
- `loss` → `train_loss` alias-ı. Yarımçıq son sətir təhlükəsizdir (atlanır və sayılır). Fayl tail-read olunur (16 MiB).

### 2.2 `runs/<run_id>/benchmark.json`
```json
{
  "device_family": "finfet",
  "reference_model": "BSIM-CMG",
  "dataset_hash": "sha256:…",
  "eval_protocol": "curve_holdout_v1",
  "metrics": {"mae": 1.2e-7, "rmse": 3.4e-7, "nrmse": 0.012, "log_rmse": 0.031, "max_rel_error": 0.08},
  "fom": {
    "model":     {"vth_lin": 0.291, "vth_sat": 0.262, "ss": 66.1, "dibl": 31.0, "ion": 5.1e-5, "ioff": 1.2e-10, "ion_ioff": 4.2e5},
    "reference": {"vth_lin": 0.289, "vth_sat": 0.260, "ss": 65.4, "dibl": 30.2, "ion": 5.0e-5, "ioff": 1.1e-10, "ion_ioff": 4.5e5}
  },
  "performance": {"training_time_s": 2490, "peak_gpu_memory_gb": 3.1},
  "latency": {"batch1_ms": 0.21, "batch10000_ms": 3.4}
}
```
- Dəqiqlik bloku `metrics` və ya `accuracy` adlana bilər (və ya top-level). Hər dəyər rəqəm və ya `{"value": x, "unit": "A"}`.
- FoM alternativ forması: `"fom": {"ss": {"predicted": 66.1, "reference": 65.4, "unit": "mV/dec"}}`.
- Vahidlər (default): Vth V, SS mV/dec, DIBL mV/V, Ion/Ioff A. Nisbi xəta yalnız SS, Ion, Ioff, Ion/Ioff üçün hesablanır.
- RRAM: `device_family: "rram"`; FinFET FoM-ları avtomatik “Not applicable” olur; RRAM FoM-ları `r_lrs`, `r_hrs`, `ron_roff`.
- `dataset_hash` və `eval_protocol` müqayisə səhifəsinin “fair comparison” xəbərdarlıqları üçün **vacibdir**.

### 2.3 Əyrilər (ADR-005 təklifi)
`curves/iv_transfer.csv`, `curves/iv_output.csv`: `vgs,vds,i_ref,i_pred` (V, V, A, A), işarəli cərəyan.
CSV olmasa `figures/iv_transfer.png` olduğu kimi göstərilir (şəkildən rəqəm çıxarılmır). C–V (P1): `curves/cv.csv`.

### 2.4 `config.yaml`, `meta.json`
`meta.json`: `run_id, status, start, end, duration_s, seed, git_sha, dataset_hash, slurm_job_id, owner`.
`status`: `pending|queued|running|completed|failed|cancelled|timeout|out_of_memory` (Slurm adları da tanınır).

---

## 3. Samur — Verilog-A, export, SPICE

### 3.1 `export/model.va`, `export/model.osdi`
`.va` mətn kimi göstərilir və endirilir. `.osdi` siyahıda görünür (binary, `.gitignore`-da).

### 3.2 `export/export_report.json`
```json
{"openvaf_version": "23.5.0", "weights_sha256": "…", "passed": true,
 "equivalence": {"max_abs_error": 1.3e-12, "max_rel_error": 2.0e-6, "passed": true}, "warnings": []}
```

### 3.3 `spice/spice_report.json`
```json
{"circuits": [
  {"circuit": "inverter", "model": "bsim_cmg", "convergence_rate": 1.0, "median_runtime_s": 0.042, "iqr_runtime_s": 0.003, "newton_iterations": 5.1, "n_repeats": 20, "n_scenarios": 50},
  {"circuit": "inverter", "model": "pcnn_hard", "convergence_rate": 0.98, "median_runtime_s": 0.051, "iqr_runtime_s": 0.004, "n_repeats": 20, "n_scenarios": 50}
]}
```
Sürət nisbətləri UI-də hesablanmır — yalnız sizin yazdığınız dəyərlər göstərilir.
Dalğa formaları: `spice/dc.csv`, `spice/inverter.csv`, `spice/ro11.csv` — ilk sütun x oxu (məs. `time` və ya `vin`), qalanlar seriya.

---

## 4. Ruslan — agent, tool trace, Job Gateway, ExperimentConfig, file bridge

### 4.1 Agent entry point (Variant A, `AGENT_MODE=direct`)
`backend/app/adapters/agent.py::DirectAgent` `agent.loop.run_agent`-i import edir və imzasını yoxlayır; yalnız qəbul
etdiyi arqumentləri ötürür: `question`, `session` (`{"session_id", "history"}`), `session_id`, `history`.
Qaytarılan dəyər dict, Pydantic model və ya dataclass ola bilər:

```python
# agent/loop.py (Ruslan) — minimal uyğun nümunə
def run_agent(question: str, session: dict) -> dict:
    trace = [{"tool": "get_metrics", "arguments": {"run_id": "finfet_n-pcnn_hard-20261218-143005-a1b2c3d"},
              "observation": {"ss": 66.1, "unit": "mV/dec"}, "status": "ok", "timestamp": "2026-12-18T14:31:00Z"}]
    return {"answer": "SS = 66.1 mV/dec (run finfet_n-pcnn_hard-20261218-143005-a1b2c3d).",
            "tool_trace": trace, "run_ids": ["finfet_n-pcnn_hard-20261218-143005-a1b2c3d"], "job_ids": [],
            "sources": [{"run_id": "finfet_n-pcnn_hard-20261218-143005-a1b2c3d", "artifact": "benchmark.json"}]}
```
- Alias-lar: `final_answer`/`text`, `trace`/`steps`, `citations`; trace item-də `name`/`tool_name`, `args`/`input`, `output`/`result`.
- Run/job ID-lər trace-dən avtomatik toplanır. Müşahidələr 20 000 simvola qədər kəsilir, secret-lər redaktə olunur.
- Agent öz grounding yoxlamasını `ungrounded_numbers: [...]` ilə bildirə bilər — UI bunu da göstərir.
- Vaxt limiti `AGENT_TIMEOUT_S` (default 120 s) → 504; istisna → 502; import alınmasa → 503 “Agent unavailable — live integration is not currently connected.”

### 4.2 HTTP (Variant A, `AGENT_MODE=http`)
`POST {AGENT_BASE_URL}/run_agent` body `{"request_id","question","session_id","history"}` → yuxarıdakı JSON. `GET /health` → 200.

### 4.3 File bridge (Variant B, `AGENT_MODE=file`)
Backend yazır (atomik, `.tmp` → rename): `agent/inbox/req-<id>.json`
```json
{"schema_version": 1, "request_id": "req-abcdef1234", "question": "…", "session_id": "ui-…", "history": [], "created_at": "…"}
```
Worker cavabı atomik yazır: `agent/outbox/req-<id>.json` — `request_id` eyni olmalıdır (fərqlidirsə 502).
Backend ≤25 s gözləyir, sonra `status: "pending"` qaytarır; UI `GET /chat/{request_id}` ilə yenidən soruşur.
Eyni `client_request_id` ilə təkrar sorğu inbox faylını **yenidən yazmır** (dublikat qoruması).
```python
# Minimal worker (Ruslan-ın agent job-unda)
import json, os, time, pathlib
from agent.loop import run_agent
inbox, outbox = pathlib.Path("agent/inbox"), pathlib.Path("agent/outbox")
while True:
    for req in inbox.glob("req-*.json"):
        if (outbox / req.name).exists():
            continue
        data = json.loads(req.read_text(encoding="utf-8"))
        result = run_agent(data["question"], {"session_id": data["session_id"], "history": data["history"]})
        tmp = outbox / f".{req.name}.tmp"
        tmp.write_text(json.dumps({"request_id": data["request_id"], **result}), encoding="utf-8")
        os.replace(tmp, outbox / req.name)
    time.sleep(1)
```

### 4.4 Replay üçün tool trace
`runs/<run_id>/agent_trace.jsonl` — hər sətir bir trace item (4.1 formatı). Yoxdursa Replay bunu açıq bildirir.

### 4.5 Job Gateway və `jobs.db` (`GATEWAY_MODE=direct`)
- `jobs.db` read-only oxunur; cədvəl: `jobs` (və ya `job_id` + `state`/`run_id` olan ilk cədvəl). Tanınan sütun alias-ları
  `backend/app/adapters/job_gateway.py::COLUMN_ALIASES`: `job_id|jobid|slurm_job_id|slurm_id|id`, `run_id|run`,
  `state|status|slurm_state`, `job_name|name`, `owner|requester|user|submitted_by`, `slice|gres|gpu_slice|partition`,
  `submitted_at|submit_time|created_at|submitted`, `started_at|start_time|started`, `ended_at|end_time|finished_at|ended`,
  `reason|pending_reason|state_reason`, `cpus|cpus_per_task|n_cpus`, `mem|memory|mem_gb`,
  `time_limit|timelimit|requested_time|max_minutes`, `elapsed_s|elapsed`, `template|sbatch_template`.
- `slurm/gateway.py` modulunda gözlənilən interfeys (PDF §8.5 bənd 11), imzalar runtime-da yoxlanılır:
```python
def get_gateway(db_path) -> "Gateway": ...           # və ya Gateway(db_path=...)
class Gateway:
    def cancel(self, job_id: str, requester: str) -> bool: ...   # sahib deyilsə PermissionError
    def submit(self, spec: dict) -> dict: ...                     # {"job_id": ..., "run_id": ...}; büdcə yoxdursa ValueError
    def budget_remaining_minutes(self) -> int: ...
    def open_jobs(self) -> int: ...                               # istəyə bağlı
    def log_tail(self, job_id: str, n: int) -> list[str]: ...     # istəyə bağlı
```
- Backend ləğvi yalnız (a) job `jobs.db`-də varsa, (b) sahibi sorğu edəndirsə (owner sütunu və ya `<initials>-` job_name prefiksi, R2),
  (c) aktivdirsə Gateway-ə ötürür. `scancel -u $USER` və birbaşa Slurm əmrləri **heç vaxt** çağırılmır.

### 4.6 ExperimentConfig
`configs/schemas/experiment_config.py::ExperimentConfig` import olunanda o istifadə olunur; yoxsa müvəqqəti surət
`backend/app/adapters/contracts.py::CompatExperimentConfig` (PDF §8.0). Validasiya `tools.registry.call("validate_experiment_config", cfg)`
mövcuddursa oradan alınır. Submit yalnız Gateway validation token-i + `confirm_gpu_submission: true` ilə mümkündür.

### 4.7 Run provenance
Agent cavabındakı hər run ID UI-də düymə olur → Results Dashboard. Rəqəmlər “result card”-larda yalnız artifact-dan
göstərilir (`ChatService`), LLM mətnindəki dəstəklənməyən rəqəmlər “UNVERIFIED” kimi işarələnir.
