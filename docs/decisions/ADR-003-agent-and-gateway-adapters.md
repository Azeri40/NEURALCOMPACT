# ADR-003 — Agent və Job Gateway üçün adapter qatı

- **Status:** Qəbul edildi (2026-12-15)
- **Əlaqəli:** PDF §8.5 (Ruslan), §13.4 (s. 49), §13.5 Variant A/B (s. 51)

## Kontekst

Ruslanın `agent.loop.run_agent()`, `slurm/gateway.py`, `tools/registry.py` və `configs/schemas/experiment_config.py`
modulları bu repozitoriyada **hələ yoxdur**. Əlinin hissəsi onlardan asılı olmadan işləməli, amma onları gələndə
yenidən yazmadan qoşmalıdır.

## Qərar

- `backend/app/adapters/agent.py`: `disabled | direct | http | file | dev` rejimləri. `direct` rejimi `run_agent`-in
  imzasını `inspect.signature` ilə yoxlayır və yalnız qəbul etdiyi arqumentləri ötürür. `file` rejimi PDF §13.5 Variant B
  (`agent/inbox` → worker → `agent/outbox`), atomik yazı, request id korrelyasiyası, məhdud polling, dublikat qoruması.
- **Fallback yoxdur:** real agent xəta verərsə, cavab “Agent unavailable — live integration is not currently connected.”
  və ya 502/504-dür; heç vaxt saxta uğurlu cavab deyil. `dev` adapteri yalnız `COMPACTAI_MODE=development`-də icazəlidir
  və hər cavabı “[DEVELOPMENT ADAPTER — not a live agent]” ilə etiketləyir.
- `backend/app/adapters/job_gateway.py`: `jobs.db` yalnız `mode=ro` + `PRAGMA query_only` ilə oxunur; sxem runtime-da
  yoxlanılır (sütun adları üçün alias cədvəli). Ləğv və submit yalnız `slurm.gateway` vasitəsilə; API heç vaxt
  `scancel`/`sbatch` çağırmır.
- `backend/app/adapters/contracts.py`: `ExperimentConfig`-in **müvəqqəti** surəti (PDF §8.0). Ruslanın modulu
  import olunanda avtomatik o istifadə olunur (`schema_source: shared`).

## Nəticə

Bütün inteqrasiyalar contract test-ləri ilə test olunur (test double-lar açıq etiketlənib). Real modullarla
yoxlama **pending** kimi qeyd olunub (`docs/ali/implementation_status.md`).
