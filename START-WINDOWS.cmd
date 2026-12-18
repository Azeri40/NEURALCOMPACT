@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "TOOLS=%CD%\.nc-tools"
set "PY=%CD%\.nc-env\Scripts\python.exe"
if not exist "%TOOLS%" mkdir "%TOOLS%"
if exist "%PY%" goto deps
echo Installing a private Python 3.12 environment...
if not exist "%TOOLS%\uv.exe" (
  curl.exe --fail --location --retry 3 --proto "=https" --proto-redir "=https" -o "%TOOLS%\uv.zip" https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip || goto fail
  powershell.exe -NoProfile -Command "$f=Join-Path $env:TOOLS 'uv.zip'; if ((Get-FileHash -Algorithm SHA256 -LiteralPath $f).Hash -ne '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f') {throw 'uv checksum mismatch'}; Expand-Archive -LiteralPath $f -DestinationPath $env:TOOLS -Force -ErrorAction Stop" || goto fail
)
"%TOOLS%\uv.exe" venv --seed --python 3.12 --managed-python .nc-env || goto fail
:deps
if exist ".nc-env\.ready" goto run
echo Checking for the Microsoft C++ linker required by OpenVAF...
if defined VCToolsInstallDir goto packages
if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" (
  "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | findstr . >nul && goto packages
)
echo Windows may prompt you to approve Microsoft C++ Build Tools.
winget install --id Microsoft.VisualStudio.2022.BuildTools --exact --source winget --override "--wait --passive --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended" || goto fail
:packages
"%PY%" -m pip install "torch>=2.6,<3" --index-url https://download.pytorch.org/whl/cpu || goto fail
"%PY%" -m pip install -r setup\requirements.txt "py7zr>=1.0,<2" || goto fail
"%PY%" -m pip check || goto fail
echo OK > ".nc-env\.ready"
:run
"%PY%" -u setup\launch.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup stopped. Check the messages above and see START_HERE.md. Rerun this file to retry.
pause
exit /b 1
