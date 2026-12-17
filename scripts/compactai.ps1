<#
.SYNOPSIS
  CompactAI launcher for Windows: starts, checks and stops the local stack.

.DESCRIPTION
  start    Python bridge (127.0.0.1:8001), research-service (127.0.0.1:8083), user-service (8081),
           score-service (8082), API gateway (8080) and the web app (http://localhost:3000).
           -Tunnel     also opens a Cloudflare Quick Tunnel to the gateway (public HTTPS URL).
           -Deploy     with -Tunnel: points the Vercel project at the new tunnel URL and redeploys.
           -Build      rebuild the Java services first (mvn package).
  stop     stops only the processes this launcher started (PIDs in .run\pids.json).
  status   health of every service and the current public URL.
  tunnel   start (or restart) only the tunnel; -Deploy as above.
  index    re-index the materials folder for Fizi (incremental; 'start' does this too).

  Configuration: optional .env in the repository root (see .env.example). Without COMPACTAI_TEAM_DIR the
  development fixtures in .compactai_dev are used and labelled as such in the UI.
  Generated secrets (JWT, proxy key, bridge token) live in %USERPROFILE%\CompactAI\secrets.json — never in the repo.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\compactai.ps1 start -Tunnel
#>
param(
    [Parameter(Position = 0)][ValidateSet('start', 'stop', 'status', 'tunnel', 'restart', 'index')][string]$Command = 'status',
    [switch]$Tunnel,
    [switch]$Deploy,
    [switch]$Build,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Run = Join-Path $Root '.run'
$Logs = Join-Path $Run 'logs'
$Bin = Join-Path $Run 'bin'
$PidFile = Join-Path $Run 'pids.json'
$StateFile = Join-Path $Run 'state.json'
$DataDir = Join-Path $env:USERPROFILE 'CompactAI'
$SecretsFile = Join-Path $DataDir 'secrets.json'
New-Item -ItemType Directory -Force -Path $Run, $Logs, $Bin, $DataDir | Out-Null

function Write-Step($text) { Write-Host "  $text" -ForegroundColor DarkGray }
function Write-Ok($text) { Write-Host "  [ok] $text" -ForegroundColor Green }
function Write-Warn2($text) { Write-Host "  [!]  $text" -ForegroundColor Yellow }

# ------------------------------------------------------------------ state
function Read-Json($path) {
    if (Test-Path $path) { try { return Get-Content $path -Raw | ConvertFrom-Json } catch { } }
    return $null
}
function Save-Json($obj, $path) { $obj | ConvertTo-Json -Depth 5 | Out-File -Encoding utf8 $path }

function Get-Pids {
    $p = Read-Json $PidFile
    $map = @{}
    if ($p) { $p.PSObject.Properties | ForEach-Object { $map[$_.Name] = [int]$_.Value } }
    return $map
}
function Set-Pid($name, $id) {
    $map = Get-Pids
    $map[$name] = $id
    Save-Json $map $PidFile
}
function Test-Alive($id) { return $null -ne (Get-Process -Id $id -ErrorAction SilentlyContinue) }

function New-Secret([int]$bytes = 32) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return -join ($b | ForEach-Object { $_.ToString('x2') })
}

function Get-Secrets {
    $s = Read-Json $SecretsFile
    if (-not $s) { $s = [pscustomobject]@{} }
    $changed = $false
    foreach ($k in 'jwt_secret', 'proxy_key', 'bridge_token') {
        if (-not $s.PSObject.Properties[$k] -or -not $s.$k) {
            $s | Add-Member -NotePropertyName $k -NotePropertyValue (New-Secret) -Force
            $changed = $true
        }
    }
    if ($changed) {
        Save-Json $s $SecretsFile
        # Only the current user may read the file.
        & icacls $SecretsFile /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null
    }
    return $s
}

function Import-DotEnv {
    $file = Join-Path $Root '.env'
    if (-not (Test-Path $file)) { return }
    foreach ($line in Get-Content $file) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith('#') -or -not $t.Contains('=')) { continue }
        $k, $v = $t.Split('=', 2)
        $v = ($v -replace '\s+#.*$', '').Trim().Trim('"').Trim("'")
        if ($k -match '^[A-Z_][A-Z0-9_]*$' -and $v -ne '') { Set-Item -Path "Env:$k" -Value $v }
    }
}

# ------------------------------------------------------------------ ports and health
function Get-PortOwner([int]$port) {
    $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return [int]$c.OwningProcess }
    return $null
}

# True when $procId is one of ours or a descendant of one (java.exe / venv python.exe are launcher stubs).
function Test-Ours([int]$procId) {
    $ours = @((Get-Pids).Values)
    $cur = $procId
    for ($i = 0; $i -lt 4 -and $cur; $i++) {
        if ($ours -contains $cur) { return $true }
        $cur = (Get-CimInstance Win32_Process -Filter "ProcessId=$cur" -ErrorAction SilentlyContinue).ParentProcessId
    }
    return $false
}

function Wait-Http($url, [int]$seconds = 60, $headers = @{}) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3 -Headers $headers
            if ($r.StatusCode -lt 500) { return $true }
        } catch {
            if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -lt 500) { return $true }
        }
        Start-Sleep -Milliseconds 700
    }
    return $false
}

function Start-Service2($name, [int]$port, $file, $arguments, $healthUrl, [int]$timeout = 90) {
    $pids = Get-Pids
    $owner = Get-PortOwner $port
    if ($owner) {
        if (Test-Ours $owner) { Write-Ok "$name already running (port $port)"; return }
        throw "Port $port is used by another program (PID $owner). Stop it or change the port; the launcher does not stop programs it did not start."
    }
    $out = Join-Path $Logs "$name.log"
    $err = Join-Path $Logs "$name.err.log"
    $p = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError $err
    Set-Pid $name $p.Id
    Write-Step "$name starting (PID $($p.Id))"
    if ($healthUrl -and -not (Wait-Http $healthUrl $timeout)) {
        Write-Warn2 "$name did not become healthy - see $out"
        return
    }
    Write-Ok "$name  $healthUrl"
}

function Copy-Jar($module) {
    $src = Join-Path $Root "backend\$module\target\$module-0.1.0.jar"
    if (-not (Test-Path $src)) { throw "$src not found - run with -Build (needs Maven)" }
    $dst = Join-Path $Bin "$module.jar"
    Copy-Item $src $dst -Force   # services run from a copy, so rebuilding never hits a locked jar
    return $dst
}

# ------------------------------------------------------------------ tunnel / vercel
function Start-QuickTunnel {
    $pids = Get-Pids
    if ($pids['tunnel'] -and (Test-Alive $pids['tunnel'])) { Stop-Process -Id $pids['tunnel'] -Force; Start-Sleep 1 }
    $cf = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
    if (-not $cf) { throw 'cloudflared is not installed (winget install Cloudflare.cloudflared).' }
    $log = Join-Path $Logs 'tunnel.log'
    if (Test-Path $log) { Remove-Item $log -Force }
    # Only the API gateway is exposed: nothing else on this computer is reachable through the tunnel.
    $p = Start-Process -FilePath $cf -ArgumentList @('tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:8080', '--logfile', $log, '--loglevel', 'info') `
        -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $Logs 'tunnel.err.log') -RedirectStandardOutput (Join-Path $Logs 'tunnel.out.log')
    Set-Pid 'tunnel' $p.Id
    Write-Step "cloudflared starting (PID $($p.Id))"
    $url = $null
    $deadline = (Get-Date).AddSeconds(60)
    while (-not $url -and (Get-Date) -lt $deadline) {
        Start-Sleep 1
        $text = ''
        foreach ($f in @($log, (Join-Path $Logs 'tunnel.err.log'))) {
            if (Test-Path $f) {
                try {   # cloudflared keeps its logs open for writing: read with shared access
                    $fs = [IO.File]::Open($f, 'Open', 'Read', 'ReadWrite, Delete')
                    try { $text += (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
                } catch { }
            }
        }
        $m = [regex]::Match($text, 'https://[a-z0-9-]+\.trycloudflare\.com')
        if ($m.Success) { $url = $m.Value }
    }
    if ($url) {
        # A new trycloudflare name can take a minute to appear in DNS, and Windows caches the miss.
        # Ask 1.1.1.1 directly and pin that address for the health check; nothing on the system changes.
        $hostName = ([uri]$url).Host
        $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
        # New quick-tunnel names have taken 3+ minutes to be published (Dec 2026).
        $deadline = (Get-Date).AddSeconds(540)
        while ((Get-Date) -lt $deadline) {
            $code = ''
            try {
                $ip = (Resolve-DnsName $hostName -Server 1.1.1.1 -Type A -DnsOnly -ErrorAction Stop | Where-Object IPAddress | Select-Object -First 1).IPAddress
                if ($ip -and (Test-Path $curl)) { $code = & $curl -s -o NUL -m 8 -w '%{http_code}' --resolve "${hostName}:443:$ip" "$url/api/health" }
            } catch { }
            if ($code -eq '200') {
                $state = Read-Json $StateFile; if (-not $state) { $state = [pscustomobject]@{} }
                $state | Add-Member -NotePropertyName tunnel_url -NotePropertyValue $url -Force
                Save-Json $state $StateFile
                Write-Ok "tunnel  $url"
                return $url
            }
            Start-Sleep 2
        }
    }
    throw 'The Cloudflare tunnel did not come up - see .run\logs\tunnel*.log'
}

function Update-Vercel($backendUrl, $proxyKey) {
    # Runs the Vercel CLI through npx; needs a one-time `npx vercel login`.
    Push-Location $Root
    try {
        $who = & npx --yes vercel@latest whoami 2>&1 | Select-Object -Last 1
        if ($LASTEXITCODE) { throw 'Vercel CLI is not logged in - run: npx vercel login' }
        if (-not (Test-Path (Join-Path $Root '.vercel\project.json'))) {
            $project = if ($env:VERCEL_PROJECT) { $env:VERCEL_PROJECT } else { 'compactai' }
            Write-Step "Vercel: linking project $project"
            & npx --yes vercel@latest link --yes --project $project 2>&1 | Out-Null
            if ($LASTEXITCODE) { throw "vercel link failed for project $project" }
        }
        Write-Step "Vercel ($who): updating BACKEND_URL and redeploying"
        foreach ($pair in @(@('BACKEND_URL', $backendUrl), @('COMPACTAI_PROXY_KEY', $proxyKey))) {
            # Sensitive: the value is write-only in the Vercel dashboard and never reaches the browser bundle.
            # Update in place (the CLI refuses unattended removal); add it when it does not exist yet.
            $pair[1] | & npx --yes vercel@latest env update $pair[0] --environment production --sensitive --yes 2>&1 | Out-Null
            if ($LASTEXITCODE) {
                $pair[1] | & npx --yes vercel@latest env add $pair[0] production --sensitive 2>&1 | Out-Null
                if ($LASTEXITCODE) { throw "vercel env add $($pair[0]) failed" }
            }
        }
        $out = & npx --yes vercel@latest deploy --prod --yes 2>&1
        if ($LASTEXITCODE) { $out | Select-Object -Last 15 | Write-Host; throw 'vercel deploy failed' }
        $url = ($out | Select-String -Pattern 'https://\S+\.vercel\.app' -AllMatches | Select-Object -Last 1).Matches.Value
        Write-Ok "Vercel deployed $url"
    } finally { Pop-Location }
}

# ------------------------------------------------------------------ commands
function Update-Knowledge($py) {
    # Incremental: only new or changed files in materials\ are processed; materials\ itself is never written.
    if (-not (Test-Path (Join-Path $Root 'materials'))) { Write-Warn2 'no materials folder - Fizi runs without it'; return }
    Push-Location $Root
    try {
        $out = & $py -m backend.knowledge.ingest 2>&1 | Select-Object -Last 1
        if ($LASTEXITCODE -eq 0) { Write-Ok "materials indexed  $out" } else { Write-Warn2 "materials index: $out" }
    } finally { Pop-Location }
}

function Start-All {
    Import-DotEnv
    $secrets = Get-Secrets
    $py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path $py)) { throw '.venv not found - create it: python -m venv .venv; .venv\Scripts\pip install -r requirements-ali.txt' }

    if (-not $env:COMPACTAI_TEAM_DIR) {
        $env:COMPACTAI_MODE = 'development'
        $env:COMPACTAI_TEAM_DIR = Join-Path $Root '.compactai_dev'
        if (-not $env:COMPACTAI_AGENT_MODE) { $env:COMPACTAI_AGENT_MODE = 'dev' }
        if (-not (Test-Path (Join-Path $env:COMPACTAI_TEAM_DIR 'runs'))) {
            Write-Step 'creating development fixtures'
            Push-Location $Root
            try { & $py -c "from pathlib import Path; from tests.fixtures.dev_runs import make_dev_environment; make_dev_environment(Path('.compactai_dev'))" } finally { Pop-Location }
        }
        Write-Warn2 'No COMPACTAI_TEAM_DIR: serving DEVELOPMENT FIXTURES (labelled in the UI).'
    }
    if (-not $env:COMPACTAI_FIZI_PROVIDER) {
        # Use the local Ollama model when it is running (free, on this computer); otherwise Fizi stays off.
        try {
            $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2
            if ($tags.models.Count -gt 0) {
                $env:COMPACTAI_FIZI_PROVIDER = 'ollama'
                if (-not $env:COMPACTAI_FIZI_MODEL) { $env:COMPACTAI_FIZI_MODEL = ($tags.models | Where-Object { $_.name -like 'qwen3*' } | Select-Object -First 1).name }
                if (-not $env:COMPACTAI_FIZI_MODEL) { $env:COMPACTAI_FIZI_MODEL = $tags.models[0].name }
            }
        } catch { $env:COMPACTAI_FIZI_PROVIDER = 'none' }
    }
    $env:COMPACTAI_JWT_SECRET = $secrets.jwt_secret
    $env:COMPACTAI_PROXY_KEY = $secrets.proxy_key
    $env:COMPACTAI_BRIDGE_TOKEN = $secrets.bridge_token
    $env:COMPACTAI_BRIDGE_URL = 'http://127.0.0.1:8001'
    $env:COMPACTAI_ALLOWED_ORIGINS = 'http://localhost:3000,http://127.0.0.1:3000'

    if ($Build) {
        Write-Step 'building Java services (mvn package)'
        Push-Location (Join-Path $Root 'backend'); try { & mvn -q -B -DskipTests package; if ($LASTEXITCODE) { throw 'Maven build failed' } } finally { Pop-Location }
    }
    $java = (Get-Command java).Source

    Write-Host "`nCompactAI - starting" -ForegroundColor White
    Update-Knowledge $py
    Start-Service2 'python-bridge' 8001 $py @('-m', 'uvicorn', 'backend.python_bridge.app:app', '--host', '127.0.0.1', '--port', '8001', '--log-level', 'warning') 'http://127.0.0.1:8001/internal/health' 60
    Start-Service2 'research-service' 8083 $java @('-jar', (Copy-Jar 'research-service')) 'http://127.0.0.1:8083/health' 120
    Start-Service2 'user-service' 8081 $java @('-jar', (Copy-Jar 'user-service')) 'http://127.0.0.1:8081/actuator/health' 120
    Start-Service2 'score-service' 8082 $java @('-jar', (Copy-Jar 'score-service')) 'http://127.0.0.1:8082/actuator/health' 120
    Start-Service2 'gateway' 8080 $java @('-jar', (Copy-Jar 'gateway')) 'http://127.0.0.1:8080/api/health' 120
    $node = (Get-Command node).Source
    $vite = Join-Path $Root 'node_modules\vite\bin\vite.js'
    if (-not (Test-Path $vite)) { throw 'node_modules missing - run: npm install' }
    # Serve the production build (what Vercel ships); rebuild when the sources are newer than dist/.
    $index = Join-Path $Root 'dist\index.html'
    $newest = (Get-ChildItem (Join-Path $Root 'src'), (Join-Path $Root 'index.html'), (Join-Path $Root 'vite.config.ts') -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime
    if ($Build -or -not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $newest) {
        Write-Step 'building the web app (vite build)'
        Push-Location $Root; try { & $node $vite build --logLevel warn; if ($LASTEXITCODE) { throw 'web build failed' } } finally { Pop-Location }
    }
    Start-Service2 'web' 3000 $node @($vite, 'preview', '--port', '3000', '--strictPort', '--host', '127.0.0.1') 'http://127.0.0.1:3000/' 60

    if ($Tunnel) {
        $url = Start-QuickTunnel
        if ($Deploy) { Update-Vercel $url $secrets.proxy_key }
    }
    Show-Status
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:3000' }
}

function Stop-All {
    $pids = Get-Pids
    if ($pids.Count -eq 0) { Write-Step 'nothing to stop'; return }
    foreach ($name in $pids.Keys) {
        $id = $pids[$name]
        if (Test-Alive $id) {
            & taskkill /PID $id /T /F 2>$null | Out-Null
            Write-Ok "stopped $name (PID $id)"
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

function Show-Status {
    $pids = Get-Pids
    $state = Read-Json $StateFile
    Write-Host "`nCompactAI" -ForegroundColor White
    $rows = @(
        @('web', 'http://127.0.0.1:3000', 'http://127.0.0.1:3000/'),
        @('gateway', 'http://127.0.0.1:8080/api', 'http://127.0.0.1:8080/api/health'),
        @('research-service', 'http://127.0.0.1:8083/docs', 'http://127.0.0.1:8083/health'),
        @('user-service', 'http://127.0.0.1:8081', 'http://127.0.0.1:8081/actuator/health'),
        @('score-service', 'http://127.0.0.1:8082', 'http://127.0.0.1:8082/actuator/health'),
        @('python-bridge', 'http://127.0.0.1:8001 (internal)', $null)
    )
    foreach ($r in $rows) {
        $ok = $false
        if ($r[2]) { $ok = Wait-Http $r[2] 2 } else { $ok = [bool](Get-PortOwner 8001) }
        $mark = if ($ok) { '[up]  ' } else { '[down]' }
        $color = if ($ok) { 'Green' } else { 'DarkGray' }
        $own = if ($pids[$r[0]]) { "pid $($pids[$r[0]])" } else { '' }
        Write-Host ("  {0} {1,-17} {2,-38} {3}" -f $mark, $r[0], $r[1], $own) -ForegroundColor $color
    }
    if ($state -and $state.tunnel_url -and $pids['tunnel'] -and (Test-Alive $pids['tunnel'])) {
        Write-Host ("  [up]   {0,-17} {1}" -f 'tunnel', $state.tunnel_url) -ForegroundColor Green
    }
    Write-Host ''
}

switch ($Command) {
    'start' { Start-All }
    'stop' { Stop-All }
    'restart' { Stop-All; Start-Sleep 2; Start-All }
    'status' { Show-Status }
    'index' { Update-Knowledge (Join-Path $Root '.venv\Scripts\python.exe') }
    'tunnel' {
        $secrets = Get-Secrets
        $url = Start-QuickTunnel
        if ($Deploy) { Update-Vercel $url $secrets.proxy_key }
    }
}
