# NeuralCompact

**Agentic neural compact modeling with physics-constrained device templates.**
Team 17: Tural Usubov, Əli Hüseynli, Polad İbrahimli, Samur Eyyubov, Ruslan Sadıqov.

An LLM agent turns natural-language device questions into reproducible neural
compact-modeling experiments. At the core is an open library of **device templates**
(FinFET, RRAM, and others). Each template bundles:

- a **data source**: ngspice/BSIM-CMG sweeps, published datasets, or a synthetic stand-in
- a **neural model** with **physics constraints** built in: zero current at zero bias,
  smooth derivatives, charge conservation
- a **training configuration**
- a **Verilog-A exporter**
- a **standard benchmark**: I-V/C-V fit error, physics checks, figures of merit
  (Vth, SS, DIBL, Ion/Ioff; set/reset voltage and on/off ratio for RRAM), and SPICE
  convergence and runtime

The agent only calls tools and reports logged results. Every answer links to the run
that produced it, and the API flags any number in an answer that no tool returned.
The LLM never generates the numbers itself.

```
"What SS and DIBL does the FinFET model reach with a 3×64 network?"
        │
        ▼
   Claude agent ──tools──▶ list_templates / describe_template / run_experiment / get_run
        │                              │
        │                              ▼
        │                 template → data → train (physics penalties) → benchmark → Verilog-A
        │                              │
        ▼                              ▼
   answer citing run 20261129-071105-eb69d2      runs/<id>/run.json, model.json, model.va
```

## Repository layout

```
neuralcompact/            core library (pip package)
  templates/              DeviceTemplate interface + registry
  physics/                constraints.py (torch penalties), checks.py (numpy report checks)
  training/               CompactMLP + training loop (PyTorch, optional extra)
  benchmark/metrics.py    fit errors and figures of merit (Vth, SS, DIBL, Ion/Ioff, V_set, ...)
  export/verilog_a.py     trained network → Verilog-A module
  spice/convergence.py    OpenVAF + ngspice convergence/runtime check
  data/sources.py         CSV loader, ngspice batch runner
  inference.py            torch-free forward pass over exported params
  pipeline.py             template → data → train → benchmark → export → logged run
  runs.py                 run store (runs/<id>/)
device_templates/
  finfet/                 template.yaml, template.py (data + benchmark), netlists/, data/
  rram/                   template.yaml, template.py (I-V loop prediction benchmark), data/
  _template/              copy this to add a device
backend/app/              FastAPI app + Claude agent (tools, orchestrator)
frontend/                 web UI (Ali): see frontend/README.md for the API contract
docs/                     architecture, adding a template, deployment
tests/                    pytest suite (training test skips without torch)
render.yaml               Render blueprint (API + static frontend)
```

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[api,train,dev]" --extra-index-url https://download.pytorch.org/whl/cpu
pytest -q
```

Train and benchmark one template from the command line:

```bash
python -m neuralcompact.pipeline finfet --epochs 300
```

Run the API (agent needs `ANTHROPIC_API_KEY`; copy `.env.example` to `.env`):

```bash
uvicorn backend.app.main:app --reload
```

Then open http://localhost:8000/docs.

## Status

| Part | State |
|---|---|
| FinFET template (synthetic data, benchmark, Verilog-A export) | working |
| RRAM template (synthetic data, I-V loop benchmark, export with state node) | working; on/off ratio needs tuning |
| ngspice/BSIM-CMG data source | written, **untested**: needs ngspice + OpenVAF + a BSIM-CMG model card |
| SPICE convergence check | written, skips cleanly when ngspice/OpenVAF are missing |
| Agent (Claude, tool calling, run citations, ungrounded-number check) | written, not yet run against the live API |
| Frontend | pending (Ali) |

See `docs/` for architecture, how to add a device template, and deployment.
