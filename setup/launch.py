"""Install supported local tools, verify the training and simulation stack, then serve Lab."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
import zipfile

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
WIN = os.name == "nt"
CONTAINER = os.environ.get("NC_CONTAINER") == "1"
TOOLS = Path(os.environ.get("NC_TOOLS", ROOT / ".nc-tools")).resolve()
BIN = TOOLS / "bin"
BIN.mkdir(parents=True, exist_ok=True)
os.environ.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", OLLAMA_HOST="127.0.0.1:11434")
MODEL = "gemma4:12b"
API = "http://127.0.0.1:11434/api"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
OV = "https://fides.fe.uni-lj.si/openvaf/download/openvaf-reloaded-osdi_0.4-153-g2e066436-"
OL = "https://github.com/ollama/ollama/releases/download/v0.40.24/"


def prepend(folder):
    os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")


def download(url, sha):
    target = TOOLS / url.rsplit("/", 1)[-1]
    for attempt in range(2):
        if target.exists():
            with target.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == sha:
                    return target
            target.unlink()
        if attempt:
            break
        print("Downloading", url, flush=True)
        subprocess.run(
            [
                "curl.exe" if WIN else "curl",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "3",
                "-fL",
                "-C",
                "-",
                "-o",
                str(target),
                url,
            ],
            check=True,
        )
    raise RuntimeError(f"Checksum failed for {target.name}. Download removed. Please retry.")


def spice():
    prepend(BIN)
    if WIN:
        prepend(TOOLS / "Spice64/bin")
    if not shutil.which("openvaf"):
        if WIN:
            package = download(
                OV + "win_x64.zip",
                "52252fa127218c30327b762343aa8ce4de986ab2848d47aecfb0c3497d609811",
            )
            with zipfile.ZipFile(package) as z:
                (BIN / "openvaf.exe").write_bytes(z.read("openvaf-r.exe"))
        else:
            package = download(
                OV + "linux_x64.tar.gz",
                "9c570bf8f3e29fed5bac66298bf0b631a40a9075c5fe1ce3f6754cadd106df04",
            )
            subprocess.run(["tar", "xzf", package, "-C", BIN, "openvaf-r"], check=True)
            (BIN / "openvaf-r").replace(BIN / "openvaf")
    if WIN and not (TOOLS / "Spice64/bin/ngspice_con.exe").exists():
        package = download(
            "https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/47/ngspice-47_64.7z",
            "59225971bd68cdd1199443649aa4615a9e6d684933f205ab49006a3942518f5a",
        )
        import py7zr

        with py7zr.SevenZipFile(package) as z:
            z.extractall(TOOLS)
    if WIN:
        tools = TOOLS / "Spice64"
        if not (tools / "bin/.console").is_file():
            shutil.copyfile(tools / "bin/ngspice_con.exe", tools / "bin/ngspice.exe")
            (tools / "bin/.console").touch()
        os.environ["SPICE_SCRIPTS"] = str(tools / "share/ngspice/scripts")
    print("Checking OpenVAF compilation and ngspice on the GAA circuit...", flush=True)
    base = ROOT / "runs/spice-checks/originals/pimlp_gaa_base_Lg15_R3_tox1"
    with tempfile.TemporaryDirectory() as tmp:
        module = base.name + ".va"
        for name in [module, "dc.cir"]:
            shutil.copyfile(base / name, Path(tmp) / name)
        subprocess.run(
            ["openvaf", "-O", "1", module, "-o", "dut.osdi"], cwd=tmp, check=True, timeout=180
        )
        subprocess.run(["ngspice", "-n", "-b", "dc.cir"], cwd=tmp, check=True, timeout=120)
        import numpy as np

        x = np.loadtxt(Path(tmp) / "dc.txt")
        ref = np.loadtxt(base / "dc.txt")
        if (
            x.shape != ref.shape
            or not np.isfinite(x).all()
            or np.max(abs(x[:, -1] - ref[:, -1])) > 1e-6 * np.max(abs(ref[:, -1]))
        ):
            raise RuntimeError("GAA test failed. Check ngspice OSDI support and compiler output.")
        print("GAA passed at", len(x), "DC points.", flush=True)


def read(url, timeout=3):
    with HTTP.open(url, timeout=timeout) as r:
        return json.load(r)


def online():
    try:
        return isinstance(read(API + "/tags").get("models"), list)
    except (OSError, ValueError, AttributeError):
        return False


def ollama():
    if online():
        print("Using the existing local Ollama server.")
        return
    if WIN:
        prepend(Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama")
    install = TOOLS / "ollama"
    prepend(install if WIN else install / "bin")
    if not shutil.which("ollama"):
        install.mkdir(exist_ok=True)
        if WIN:
            archive = download(
                OL + "ollama-windows-amd64.zip",
                "facd06d85ff7375a14e8f32a0b32295357a8325500090b7768ab3d3b05dbda7d",
            )
            with zipfile.ZipFile(archive) as z:
                z.extractall(install)
        else:
            archive = download(
                OL + "ollama-linux-amd64.tar.zst",
                "0c19ca9dd31b1c942442ddbe2eb901a9961ee55d127e3d0828f34cb4beef2245",
            )
            subprocess.run(["tar", "--zstd", "-xf", archive, "-C", install], check=True)
        archive.unlink()
    with (TOOLS / "ollama.log").open("a") as log:
        child = subprocess.Popen(["ollama", "serve"], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(90):
        if online():
            return
        if child.poll() is not None:
            break
        time.sleep(1)
    raise RuntimeError(f"Ollama did not start. Inspect {TOOLS / 'ollama.log'}.")


def model():
    if not any(m.get("name") == MODEL for m in read(API + "/tags")["models"]):
        print("Pulling Gemma 4 12B. This is a large download. Keep this window open.", flush=True)
        req = urllib.request.Request(
            API + "/pull",
            data=json.dumps({"model": MODEL, "stream": True}).encode(),
            headers={"Content-Type": "application/json"},
        )
        last = None
        with HTTP.open(req, timeout=900) as response:
            for line in response:
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(event["error"])
                pct = 100 * event.get("completed", 0) // (event.get("total") or 1)
                progress = event.get("status", "") + " " + str(pct) + "%"
                if progress != last:
                    print(progress, flush=True)
                    last = progress
    print("Testing local Gemma inference. The first load may take several minutes.", flush=True)
    req = urllib.request.Request(
        API + "/chat",
        data=json.dumps(
            {
                "model": MODEL,
                "stream": False,
                "think": False,
                "messages": [{"role": "user", "content": "Reply with OK."}],
                "options": {"num_predict": 12, "num_ctx": 4096},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    answer = read(req, 600)
    if not answer.get("message", {}).get("content", "").strip():
        raise RuntimeError("Gemma did not answer. Check Ollama and available memory.")
    print("Gemma responded.", flush=True)


def launch():
    import uvicorn
    import fastapi, httpx, matplotlib, sklearn, torch, scipy  # noqa: F401

    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("This setup requires x86-64 or the supplied Docker option.")
    if not CONTAINER and sys.platform not in ("win32", "linux"):
        raise RuntimeError("On macOS use START-MAC.command.")
    if not (ROOT / "dist/index.html").is_file():
        raise RuntimeError("Extract the entire ZIP before launching.")
    spice()
    ollama()
    model()
    for port in [3000] if CONTAINER else range(3000, 3017):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
    else:
        raise RuntimeError("No free site port. Close the previous Lab window and retry.")
    url = f"http://127.0.0.1:{port}"
    sys.path.insert(0, str(ROOT))
    from backend.knowledge import search
    from backend.lab.app import app

    print("Indexing notebooks and datasets for Fizi...", flush=True)
    search.build()

    def ready():
        for _ in range(80):
            try:
                if (
                    read(url + "/api/fizi/status")["available"]
                    and len(read(url + "/api/lab")["devices"]) == 7
                ):
                    print(f"Full Lab ready at {url}/devices   -   Stop with Ctrl+C", flush=True)
                    if not CONTAINER and "--no-browser" not in sys.argv:
                        webbrowser.open(url + "/devices")
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.5)

    threading.Thread(target=ready, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0" if CONTAINER else "127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    try:
        launch()
    except Exception as exc:
        print("\nSetup stopped:", exc, flush=True)
        print("Check the messages above, then rerun the launcher. See START_HERE.md for help.")
        raise
