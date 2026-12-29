# Adds src/run_rebalances.py to Windows Task Scheduler, every weekday. From the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts/schedule_rebalances.ps1           # orders are only logged
#   powershell -ExecutionPolicy Bypass -File scripts/schedule_rebalances.ps1 -Send     # orders are sent to Alpaca
# Run it again to change the time or turn sending on or off; it replaces the old task.
param(
    [string]$At = "08:00",      # this computer's local time; pick one before the 9:30 New York open
    [string]$Python = "",       # defaults to the .env virtual environment, then the python on the PATH
    [switch]$Send
)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $Python = Join-Path $root ".env\Scripts\python.exe"
    if (-not (Test-Path $Python)) { $Python = (Get-Command python).Source }
}
$arguments = "src\run_rebalances.py"
if ($Send) { $arguments += " --send" }

$task = @{
    TaskName = "Quant rebalances"
    Action   = New-ScheduledTaskAction -Execute $Python -Argument $arguments -WorkingDirectory $root
    Trigger  = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $At
    # Wake the computer for it, and catch up if it was off at that time.
    Settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
}
Register-ScheduledTask @task -Force | Out-Null

$mode = if ($Send) { "SENDS ORDERS to Alpaca" } else { "only logs the orders" }
Write-Host "Scheduled for weekdays at $At. It $mode."
Write-Host "Python: $Python"
