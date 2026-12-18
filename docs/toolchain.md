# SPICE toolchain (Windows): ngspice + OpenVAF + BSIM-CMG

How to set up the simulator tools on a Windows PC and run the Verilog-A parity check and the
SPICE benchmark for a trained run. Tested on Windows 11 with ngspice 47 and
OpenVAF-Reloaded 20260616.

## What each tool does

| Tool | Role |
|---|---|
| ngspice (≥ 39, tested 47) | Circuit simulator. Loads compiled Verilog-A models (`.osdi`) with `pre_osdi`. |
| OpenVAF-Reloaded | Compiles a Verilog-A file (`model.va`) into an `.osdi` library ngspice can load. |
| Visual Studio Build Tools (C++) | OpenVAF uses the MSVC linker (`link.exe`, `msvcrt.lib`) on Windows. Without it compiling fails with "linker not found". |
| BSIM-CMG 111 Verilog-A | The industry-standard FinFET model, our reference ("teacher"). |
| ASAP7 model card | Parameter values for a 7 nm FinFET, used with BSIM-CMG. |

## 1. Install

The paths below are an example (`C:\Users\<you>\tools`); any folder works.

1. **ngspice**: download the 64-bit Windows build (`ngspice-47_64.7z`) from
   <https://ngspice.sourceforge.io/download.html> and unpack it to `tools\ngspice`.
   Use `Spice64\bin\ngspice_con.exe`: `ngspice.exe` is the GUI build and its batch output
   cannot be captured.
2. **OpenVAF-Reloaded**: download the Windows release from
   <https://github.com/arpadbuermen/OpenVAF/releases> and unpack `openvaf-r.exe` to
   `tools\openvaf`.
3. **Visual Studio Build Tools 2022**: install with the "Desktop development with C++"
   workload, either from <https://visualstudio.microsoft.com/visual-cpp-build-tools/> or:

   ```powershell
   winget install Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
   ```

4. Put both tool folders on your user `PATH` and tell the code which executables to use:

   ```powershell
   [Environment]::SetEnvironmentVariable("NGSPICE_BIN", "ngspice_con", "User")
   [Environment]::SetEnvironmentVariable("OPENVAF_BIN", "openvaf-r", "User")
   ```

   Open a new terminal afterwards so the variables are picked up.

5. **BSIM-CMG**: get `code/bsimcmg/vacode111` from <https://github.com/dwarning/VA-Models>
   (keep its `LICENSE.txt`) and compile it once:

   ```powershell
   cd tools\models\bsimcmg111
   openvaf-r bsimcmg.va -o bsimcmg.osdi
   ```

6. **ASAP7 card**: `asap7_pdk_r1p7/models/hspice/7nm_TT_160803.pm` from
   <https://github.com/The-OpenROAD-Project/asap7> (BSD-3-Clause). The benchmark converts the
   HSPICE card to ngspice syntax itself (`neuralcompact.spice.benchmark.asap7_to_ngspice`).

7. Tell the benchmark where the two files are (or pass `--bsimcmg-osdi` / `--card`):

   ```powershell
   [Environment]::SetEnvironmentVariable("BSIMCMG_OSDI", "C:\Users\<you>\tools\models\bsimcmg111\bsimcmg.osdi", "User")
   [Environment]::SetEnvironmentVariable("BSIMCMG_MODELCARD", "C:\Users\<you>\tools\models\asap7\7nm_TT_160803.pm", "User")
   ```

`.osdi` files are build products: never commit them.

## 2. Check the install

```powershell
ngspice_con -v
openvaf-r --version
python -m pytest --noconftest -q tests/test_spice_dc_parity.py
```

The parity test compiles a small network with OpenVAF and runs it in ngspice; it is skipped
(not failed) when either tool is missing.

## 3. Verify a trained run (one command)

```powershell
python -m neuralcompact.spice.verify_run <run_id>
```

This re-exports the run's network to Verilog-A, compiles it, runs both parity checks and the
SPICE benchmark, and writes a new folder `runs/verify-<run_id>-<time>/` (the run itself is not
changed):

| File | Contents |
|---|---|
| `model.va` | the fresh Verilog-A export |
| `parity_report.json` | `verilog_a_parity`: generated text vs the Python model; `spice_dc_parity`: compiled model in ngspice vs the Python model (pass at relative error ≤ 1e-6) |
| `spice_report.json` | speed and convergence vs BSIM-CMG, see below |

Options: `--repeats N` (default 10), `--scenarios N` (stress set size, default 50, 0 skips
it), `--skip-benchmark` (parity only, no BSIM-CMG needed). The exit code is non-zero when a
parity check fails. OpenVAF needs a few minutes for a 3×64 network; the model is compiled once
per command.

A model trained outside the pipeline (for example in a notebook), with its own Verilog-A file
(module ports `d, g, s`, drain current as `I(d, s) <+`):

```powershell
python -m neuralcompact.spice.verify_external --va model.va --predict my_predict.py:predict
```

`predict(X)` takes an N×2 float64 array (Vgs, Vds in volts) and returns the drain current in A,
usually by loading the checkpoint and calling the model in float64. It runs the same ngspice DC
parity check (default grid Vgs 0–0.8 V, Vds −0.2–0.8 V; change with `--vgs` / `--vds START STOP
POINTS`) and the same benchmark, and writes `runs/verify-ext-<module>-<time>/`.

The benchmark alone (on an existing `model.va`):

```powershell
python -m neuralcompact.spice.benchmark --run runs/<run_id> --repeats 10 --scenarios 50
```

## 4. What the benchmark measures

Both models (the neural `.osdi` and BSIM-CMG with the ASAP7 `nmos_rvt` card, L = 21 nm,
NFIN = 3, `igcmod = 0`) run the same netlists with the same ngspice options:

- DC Id–Vg at Vd = 0.05 and 0.7 V; DC Id–Vd at Vg = 0.3…0.7 V (5 curves)
- inverter (n-FET + 20 kΩ load, 1 fF): DC transfer and a transient pulse
- 11- and 21-stage ring oscillators built from that inverter

Each circuit runs `1 + repeats` times. The first (cold) run is reported separately; the
median and IQR come from the rest. Time is ngspice's own "Total analysis time" plus the wall
time of the ngspice process. A run converged when ngspice exits cleanly, reports no
"timestep too small" / "no convergence" / "singular matrix", and its output has no NaN.
Each circuit also reports one behaviour number (Ion, inverter switch point, ring-oscillator
frequency) so a model that is fast but wrong is visible.

The stress set runs transient inverter and 11-stage ring-oscillator circuits under seeded
random conditions: VDD 0.5–0.9 V, time step 0.5/1/2/5 ps, random start voltages, reltol 1e-3
or 1e-4. It reports the convergence rate per model; the scenarios are listed in the report so
any failure can be rerun.

## Troubleshooting

- **"linker not found"** when compiling: the Build Tools C++ workload is missing.
- **No output captured from ngspice**: `NGSPICE_BIN` points to the GUI `ngspice.exe`; use
  `ngspice_con`.
- **`tests/conftest.py` import error (fastapi)**: the backend dependencies are not installed;
  run the simulator tests with `pytest --noconftest`.
