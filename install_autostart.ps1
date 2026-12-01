$ErrorActionPreference = "Stop"

$TaskName = "PC-RGB Studio"
$WorkDir = $PSScriptRoot
$PythonW = Join-Path $WorkDir ".venv\Scripts\pythonw.exe"
$ServerPy = Join-Path $WorkDir "server.py"

if (-not (Test-Path $PythonW)) {
    throw "pythonw.exe not found at $PythonW"
}

$Action = New-ScheduledTaskAction `
    -Execute $PythonW `
    -Argument "`"$ServerPy`"" `
    -WorkingDirectory $WorkDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Trigger.Delay = "PT5S"

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "PC-RGB Studio web dashboard and OpenRGB/Gigabyte animation engine" `
    -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Host "Scheduled Task '$TaskName' registered and started." -ForegroundColor Green
