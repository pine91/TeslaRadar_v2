$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$tokenLine = Get-Content -LiteralPath .env | Where-Object { $_ -like 'RADAR_TOKEN=*' } | Select-Object -First 1
if (-not $tokenLine) { throw 'Set RADAR_TOKEN in .env before running TeslaRadar.' }
$radarToken = $tokenLine.Substring('RADAR_TOKEN='.Length).Trim()
$result = Invoke-RestMethod -Uri 'http://127.0.0.1:8180/run' -Method Post -TimeoutSec 900 -Headers @{
    Authorization = "Bearer $radarToken"
}
$result.path
$result.original_path
$result.audit_path
$result.warnings
