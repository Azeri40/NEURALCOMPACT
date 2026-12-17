# Starts every CompactAI microservice, each in its own window.
#   .\start-all.ps1            build (if needed) and start
#   .\start-all.ps1 -Rebuild   force a fresh Maven build first
param([switch]$Rebuild)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

# Service name -> port. The gateway starts last so its routes find live services.
$services = [ordered]@{
    'user-service'  = 8081
    'score-service' = 8082
    'gateway'       = 8080
}

$missing = $services.Keys | Where-Object { -not (Test-Path "$root\$_\target\$_-0.1.0.jar") }
if ($Rebuild -or $missing) {
    Write-Host 'Building backend (mvn package)...' -ForegroundColor Cyan
    Push-Location $root
    try { mvn -q -B package -DskipTests; if ($LASTEXITCODE) { throw 'Maven build failed' } }
    finally { Pop-Location }
}

foreach ($name in $services.Keys) {
    $jar = "$root\$name\target\$name-0.1.0.jar"
    Write-Host ("Starting {0,-14} on http://localhost:{1}" -f $name, $services[$name]) -ForegroundColor Green
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle='CompactAI $name'; java -jar '$jar'"
}

$dataDir = if ($env:COMPACTAI_DATA_DIR) { $env:COMPACTAI_DATA_DIR } else { Join-Path $HOME 'CompactAI\data' }
Write-Host ''
Write-Host "API gateway : http://localhost:8080/api" -ForegroundColor Yellow
Write-Host "Data folder : $dataDir  (users.db, scores.db, registrations.csv)" -ForegroundColor Yellow
