$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
$converterPython = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$converterScript = Join-Path $projectRoot 'scripts\converter_host.py'
$converterSpool = Join-Path $projectRoot 'var\converter'
if (-not (Test-Path -LiteralPath $converterPython)) { throw 'Create the project virtual environment first.' }
$converterArguments = '"' + $converterScript + '" --spool "' + $converterSpool + '" --watch'
$converterAction = New-ScheduledTaskAction -Execute $converterPython -Argument $converterArguments -WorkingDirectory $projectRoot
$converterTrigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$converterSettings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'DanasandLocalConverter' -Action $converterAction -Trigger $converterTrigger -Settings $converterSettings -Description 'Local isolated document conversion launcher; no Docker socket is exposed to the web application.' -Force | Out-Null
$converterStartedAt = Get-Date
Start-ScheduledTask -TaskName 'DanasandLocalConverter'
$converterHeartbeat = Join-Path $converterSpool 'launcher-heartbeat'
$converterReady = $false
for ($converterAttempt = 0; $converterAttempt -lt 20; $converterAttempt++) {
    Start-Sleep -Seconds 1
    if ((Test-Path -LiteralPath $converterHeartbeat) -and
        (Get-Item -LiteralPath $converterHeartbeat).LastWriteTime -ge $converterStartedAt.AddSeconds(-2)) {
        $converterReady = $true
        break
    }
}
if (-not $converterReady) { throw 'Converter did not publish a fresh heartbeat in the current project. Check the scheduled task executable and spool path.' }
Write-Output 'DanasandLocalConverter installed and started. Remove with Unregister-ScheduledTask -TaskName DanasandLocalConverter.'
