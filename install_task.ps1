# Registers a Windows scheduled task that runs CarFinder once a day.
#   .\install_task.ps1                 # daily at 7:00 AM
#   .\install_task.ps1 -At "6:30PM"
#   .\install_task.ps1 -Remove
param(
    [string]$At = "7:00AM",
    [string]$TaskName = "CarFinder daily deals",
    [switch]$Remove
)

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed scheduled task '$TaskName'."
    return
}

$project = $PSScriptRoot
$python = (Get-Command python -ErrorAction Stop).Source
# pythonw.exe runs without flashing a console window.
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$project\run.py`"" -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Daily -At $At
# StartWhenAvailable: if the PC was off/asleep at the scheduled time, run at next chance.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "Searches for hybrid AWD Palisade/Telluride deals (CarFinder)" -Force | Out-Null

Write-Host "Scheduled '$TaskName' daily at $At."
Write-Host "Run it now with:  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Logs: $project\data\carfinder.log    Reports: $project\reports\latest.html"
