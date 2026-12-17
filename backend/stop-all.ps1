# Stops every CompactAI microservice started by start-all.ps1.
$ports = 8080, 8081, 8082
foreach ($port in $ports) {
    $owners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($procId in $owners) {
        Stop-Process -Id $procId -Force -Confirm:$false
        Write-Host "Stopped process $procId on port $port"
    }
}
