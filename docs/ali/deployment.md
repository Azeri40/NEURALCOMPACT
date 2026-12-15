# Deployment, F-07 feasibility testi və backup cədvəli

**Status:** konfiqurasiya və təlimatlar hazırdır; real server üzərində yoxlama **pending** (VPN/token bu mühitdə yoxdur).
Heç bir real IP, token və ya WireGuard açarı bu sənədə və ya koda yazılmayıb.

## 1. Lokal deployment (laptop, GPU lazım deyil)

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-ali.txt
copy .env.example .env            # Linux: cp .env.example .env ; sonra COMPACTAI_TEAM_DIR-i düzəlt
python scripts/check_environment.py
python scripts/run_local.py       # real data (TEAM_DIR/runs)
python scripts/run_local.py --dev # DEVELOPMENT / TEST FIXTURE data, .compactai_dev/ qovluğunda
```
Ayrı-ayrı:
```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
python -m streamlit run frontend/app.py
```
PyCharm: interpreter `.venv`; Run configuration 1 — module `uvicorn`, parameters `backend.app.main:app --port 8000`;
configuration 2 — module `streamlit`, parameters `run frontend/app.py`; working directory = repo kökü.

Laptopda real nəticələri görmək üçün ən sadə yol: `scripts/pull_backup.py` ilə `runs/`-u laptopa çəkmək və
`COMPACTAI_TEAM_DIR`-i backup qovluğuna yönəltmək (backend read-only olduğu üçün backup dəyişmir).

## 2. JupyterLab deployment (server, yüngül proses)

JupyterLab sessiyası 1 CPU / 6 GB RAM-dır, GPU yoxdur — backend və Streamlit üçün kifayətdir (PyTorch import olunmur).
JupyterLab terminalında:
```bash
cd $COMPACTAI_TEAM_DIR/compactai        # repo nüsxəsi
python -m venv envs/ui && source envs/ui/bin/activate
python -m pip install -r requirements-ali.txt
export COMPACTAI_TEAM_DIR=/data/teams/team17 COMPACTAI_MODE=live
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 &
python -m streamlit run frontend/app.py --server.port 8501 --server.baseUrlPath team17/proxy/8501 &
```
Prosesləri yalnız öz PID-ləri ilə dayandırın (`kill <pid>`); başqa üzvlərin proseslərinə toxunmayın.

## 3. F-07 — backend JupyterLab proxy ilə əlçatandırmı?

**Məqsəd (PDF §3, §8.2 addım 3):** backend-in harada işləyəcəyini təsdiqləmək.

| Addım | Əmr / hərəkət | Gözlənilən | Nəticə |
|-------|---------------|------------|--------|
| 1 | JupyterLab terminalında `pip list \| grep jupyter-server-proxy` | paket mövcuddur | **NOT RUN** (server girişi yoxdur) |
| 2 | Backend-i `127.0.0.1:8000`-də başlat (bölmə 2) | `curl 127.0.0.1:8000/health` → 200 | NOT RUN |
| 3 | Brauzerdə `<workspace-url>/team17/proxy/8000/health` (token Jupyter cookie ilə) | JSON health cavabı | NOT RUN |
| 4 | `API_BASE_URL`-i proxy URL-inə qoy, Streamlit-i laptopdan aç | UI backend-ə qoşulur | NOT RUN |

**Qərar ağacı:**
- 3-cü addım uğurludursa → Variant “server backend + laptop/server UI”.
- Proxy quraşdırılmayıbsa (admin icazəsi olmadan quraşdırmayın) → **laptop deployment** + gündəlik backup (bölmə 1).
  Agent üçün file bridge (Variant B) server tərəfdə işləyir, backend isə `agent/inbox|outbox`-a yalnız serverdə qoşula bilər.
- Proxy olmadan backend-i `0.0.0.0`-da açmayın: backend qeyri-lokal host üçün `API_TOKEN` tələb edir, amma
  komanda datasını internetə açmaq qadağandır.

## 4. File bridge (Variant B) deployment

Backend server tərəfdə: `AGENT_MODE=file`, `AGENT_INBOX_DIR=$TEAM_DIR/agent/inbox`, `AGENT_OUTBOX_DIR=$TEAM_DIR/agent/outbox`.
Ruslan-ın agent worker-i (Slurm job) inbox-u oxuyur və outbox-a yazır (`docs/ali/integration_contracts.md` §4.3).

## 5. Backup — gündəlik icra

### Serverdə (bir dəfə gündə, backup-dan əvvəl; CPU, JupyterLab terminalı)
```bash
python scripts/make_backup_manifest.py --team-dir $COMPACTAI_TEAM_DIR
```
(Server tərəfdə cron yoxdursa, bunu Ruslan-ın gündəlik Slurm/agent prosesinə və ya əl ilə gündəlik rutinə əlavə edin.)

### Laptopda — Windows Task Scheduler
```bat
schtasks /Create /SC DAILY /ST 21:00 /TN "CompactAI backup" ^
  /TR "\"C:\path\to\compactai\.venv\Scripts\python.exe\" \"C:\path\to\compactai\scripts\pull_backup.py\" --dest D:\CompactAI-backup"
```
Token `.env`-də deyil, istifadəçi mühit dəyişənində saxlanılır: `setx COMPACTAI_JUPYTER_TOKEN "<token>"` (yalnız öz hesabınızda).

### Laptopda — Linux/macOS cron
```cron
0 21 * * * cd /path/to/compactai && .venv/bin/python scripts/pull_backup.py --dest ~/CompactAI-backup >> ~/compactai_backup.cron.log 2>&1
```

### Yoxlama
```bash
python scripts/pull_backup.py --dest D:/CompactAI-backup --dry-run       # nə endiriləcək
python scripts/verify_backup.py --dest D:/CompactAI-backup               # bütün lokal hash-lər
python scripts/verify_backup.py --dest D:/CompactAI-backup --sample 3 --remote   # PDF testi: 3 təsadüfi fayl, server manifesti ilə
```
**5 günlük kriteriya:** `backup_log.csv`-də 5 ardıcıl tarix üzrə `failed` sətiri olmayan icra. Bu **yalnız real icra ilə**
doldurula bilər; saxta log yaradılmır.
