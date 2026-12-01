$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$port = if ($env:PCRGB_PORT) { $env:PCRGB_PORT } else { "18765" }
Write-Host "Starting PC-RGB Studio on http://127.0.0.1:$port ..." -ForegroundColor Cyan
& "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\server.py"
