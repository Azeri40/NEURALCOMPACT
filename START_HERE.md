# NeuralCompact · Team 17
**18 December 2026 · Team handoff**

Extract the whole ZIP before opening files. Keep the folders together. Open **START_HERE.html** for a clickable notebook and results index, or open **runs/spice-checks/gaa-comparison.html** for an offline example. The comparison graphs work offline. Its experiment links use the preview server on port 3017.

## Explore each device

Open Device Library and choose any of the seven templates.

- **Overview** includes a diagram with selectable parts, model limits and a preview of the original dataset.
- **Applications** describes real devices and links to sources. Commercial examples provide context. The project results apply to the included datasets.
- **Notebook** lets you switch between the project file and saved executions. Expand code, review equations and figures, or download the notebook. Ask Fizi opens an editable draft with the selected cell or excerpt. Review it before sending.
- **Benchmarks** overlays saved original and retrained traces for matching variants. Move the cursor to inspect the values.
- **Verilog-A** shows the selected module and offers export and simulation options.

The read-only preview includes saved results. Use the full launcher for chat, training and new simulations.

## Start the full website first

Extract the entire archive to a short, writable local path such as `C:\NC` or `~/NC`. Open the matching launcher from the extracted folder. Use the same launcher next time. No npm build or Python package commands are needed for these launchers.

| Computer | Launcher | First run |
|---|---|---|
| Windows 10/11, x64 | Double-click **START-WINDOWS.cmd** | Needs Windows PowerShell, curl and WinGet (App Installer). Installs private Python 3.12 via uv. If the C++ linker is missing, WinGet requests Microsoft Build Tools. Review any Windows dialogs. Restart and rerun if prompted. |
| Ubuntu 24.04 or newer, x86-64 | **START-LINUX.sh** → Run in Terminal, or `bash START-LINUX.sh` | Uses Python 3.11+ and apt for missing packages. Ubuntu may ask for your password. Other Debian-based systems need an OSDI-capable ngspice package. |
| Mac with Docker Desktop | Double-click **START-MAC.command** or run `bash START-MAC.command` | Requires Docker Desktop running with Linux AMD64 support. If missing, the launcher opens its download page. Install it and relaunch. The container runs the CPU stack. Apple Silicon requires compatible x86 emulation and may be slow or unsupported. |

**Plan for a large first download.** The model is about 8 GB. Allow at least 25 GB of free space for native setup and more for Windows Build Tools or Docker. A machine with 16 GB or more memory is recommended. Give Docker enough memory for the model. The first run needs internet, and setup may ask for administrator permissions. Keep the terminal open. No private keys or cloud AI account are required.

The launcher sets up Python packages, OpenVAF, ngspice and Ollama, pulls Gemma 4 12B when missing, checks 231 GAA DC points and asks the model for a short response. The website opens after the checks pass. The native launcher uses the first available port from 3000 to 3016. The Docker launcher uses port 3027. Use the printed URL if a browser does not open. Press Ctrl+C to stop the site. A separately running native Ollama service can remain active. Use the preview below only when you want saved results without installation.

### What changes on my computer?

- Native setup puts Python packages in `.nc-env` and portable tools in `.nc-tools` inside this folder. Linux uses distribution packages for system dependencies including ngspice. Windows may install Microsoft C++ Build Tools system-wide. Opening the launcher again reuses completed installations. Re-extract into a fresh folder after moving between machines.
- Existing local Ollama is reused at 127.0.0.1:11434. Otherwise the launcher uses an installed CLI or downloads Ollama 0.40.24 to the tools folder. Models use the local Ollama model store. On Docker the files live in the named volume `nc-team17-cache`, separate from host Ollama. The app writes experiment outputs and chat history under runs/. Share the original clean ZIP, not a used runtime folder.
- The program checks hashes of pinned portable tool downloads. Sources include [uv](https://github.com/astral-sh/uv/releases/tag/0.14.0), [Ollama](https://github.com/ollama/ollama/releases/tag/v0.40.24), [Gemma 4 12B](https://ollama.com/library/gemma4:12b), [OpenVAF-Reloaded](https://fides.fe.uni-lj.si/openvaf/download/), [ngspice](https://ngspice.sourceforge.io/download.html), PyTorch CPU wheels and PyPI. Each tool and model is subject to its own terms.
- If startup fails, read the last message and retry after correcting the issue. For model errors, check memory and update an older Ollama installation. On Windows, if Build Tools already exists but the linker is missing, use Visual Studio Installer to add Desktop development with C++ and a Windows SDK. If the OS blocks a downloaded script, review the files and follow your organization's software policy.
- Linux is the tested native environment. The Windows and Mac launchers are provided for teammates to validate on their machines. Docker on Linux can also be tried with `bash setup/docker.sh`. The full website uses local guest scores. It does not install the separate legacy account and leaderboard services.


## 1. Optional saved-results preview

From the extracted folder, run one command with Python 3.11 or newer. No downloads or login are required.

- Windows PowerShell — `py -3 preview_site.py`
- macOS or Linux — `python3 preview_site.py`

The browser opens [Device Library](http://127.0.0.1:3017/devices). If needed, enter that address manually. Leave the terminal open. Press Ctrl+C to stop the server. The React app needs a server for routing and data access, so opening dist/index.html directly will give an incomplete page.

1. Open **GAA-FET** to review its architecture, code and benchmark plots.
2. Under **Experiments**, compare the Project and Upload runs. Select an export variant to download the verified source, simulation decks or parity report.
3. Open **Lab** to play Gate Keeper. Select **Verilog-A** for recorded traces and numerical errors. The preview disables new simulations. The missing simulator tools notice refers to the preview server.
4. For a quick example, open the [GAA comparison](http://127.0.0.1:3017/assets/gaa-comparison.html). The 15 nm model trained on modified data draws 4.81% more current at gate and drain voltages of 0.5 V.

The preview serves the packaged build and a fixed snapshot of saved results. It does not execute submissions. Chat, accounts, a shared leaderboard, new training and new simulations are unavailable in this mode. Use the full lab below for live work. The preview is tied to this build. Rebuild in a separate working copy.

## 2. Manual installation for developers

For a fresh Python environment on Linux or macOS, use the following commands in the extracted folder. Internet access is needed to install dependencies. The prebuilt site and saved experiments are included.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[lab]" "numpy>=2" "scipy>=1.11"
python -m uvicorn backend.lab.app:app --host 127.0.0.1 --port 3000
```

On Windows, use `py -3 -m venv .venv` and replace `python` in the last two commands with `.venv\Scripts\python.exe`. Linux is the tested platform. Use one server worker. The app is for local use on a trusted computer. It exposes experiment artifacts to anyone with access to the server.

Open [the full site](http://127.0.0.1:3000/). Node is only needed to change and rebuild the frontend. Use Node 22 or newer and run `npm ci` followed by `npm run build`. The source is in src/ and the production build goes into dist/. The standalone GAA comparison is preserved in runs/spice-checks/ after rebuilds.

- **Chat and training** need Ollama on port 11434 with `gemma4:12b` installed. Run `ollama pull gemma4:12b` and start Ollama. In Fizi, attach a file from retraining-tests/ and ask it to retrain. For MTJ attach both 06 files together. See retraining-tests/README.txt for the exact changes. These are synthetic variations for software tests.
- **New SPICE runs** need OpenVAF and OSDI-enabled ngspice installed on PATH before server startup. Check `openvaf --version` and `ngspice -v`. The tested Linux combination was OpenVAF-Reloaded 0.4-153-g2e066436 and ngspice 45.2. In Lab select Verilog-A, a device, experiment and model, then Run simulation. The command `python -m neuralcompact.spice.notebooks` checks website exports. Add `--originals` for the earlier standalone notebook outputs.
- The local server uses guest scores. The separate account and online leaderboard services are outside this release. The environment, external executables and Ollama model weights are excluded. Trained device weights are included.

## 3. Read the evidence

The seven root notebooks are the current editable sources. The 14 runs under runs/notebooks/ include earlier notebook snapshots, inputs, trained weights, scores and figures. Preserve these as experiment records. Their embedded code may predate exporter corrections. Running a root notebook may replace its standalone output in runs/, so keep a clean copy.

The 54 verified variants cover 18 original notebook outputs, 18 website project exports and 18 upload exports. Use runs/spice-checks/summary.csv as the index. Each run and module folder contains the tested .va, circuit decks, traces, report.json and bundle.zip. For standalone reproduction, extract the chosen bundle into its own directory and execute `sh run.sh` there with OpenVAF and ngspice installed. The raw timer-based notebook files may require a different simulator.

All 54 reports meet the 1e-6 limit for maximum absolute error divided by peak absolute Python output per signal. These tests measure simulator fidelity on selected inputs. They do not establish accuracy on fabricated devices or guarantee arbitrary circuit convergence. ReRAM, FeRAM and GaN TCN require the supplied stepped operating-point deck. The GaN test uses 128 complex samples. MTJ tests deterministic switching at two currents. The transistor tests use DC and loaded pulses, plus AC capacitance for GAA and CMOS.

## 4. Locate the project files

| Path | Purpose |
|---|---|
| src/, public/, package*.json, vite.config.ts | Current React and Vite website, assets and dependency lock |
| dist/, preview_site.py, preview/ | Production build and read-only demonstration |
| backend/lab/ | FastAPI local lab, Fizi tools, training worker and simulator |
| backend/knowledge/ | Fizi retrieval (RAG): SQLite FTS5/BM25 index of the notebooks and datasets. The launchers refresh it; by hand: `python -m backend.knowledge.search` |
| neuralcompact/ | Model implementation, export conversion and verification |
| datasets/, retraining-tests/ | Project inputs and modified test data |
| docs/architectures/, docs/, output/, root PDF | Device diagrams, technical notes and team plans |
| tests/, scripts/, .github/ | Tests, launch utilities and CI |
| backend/app/, frontend/, device_templates/, experiments/ | Separate research API, Streamlit dashboard and supporting research work |
| README.md, CONTRIBUTING.md, pyproject.toml | Repository documentation, contributor notes and dependencies |
| FILES.sha256 | Relative paths and SHA-256 hashes of all other packaged files |

This release includes working-directory changes beyond Git base 359b69c. It excludes private conversations, local configuration, Git history, intermediate lab checks, runtime logs, compiled OSDI binaries, dependency caches and the earlier source archive.
