# Starts deckd on Windows AS THE USER (never administrator). Use:
#   deckd-win.ps1            start (if not already running)
#   deckd-win.ps1 -Install   registers the user's scheduled task at logon (no service, no admin)
#   deckd-win.ps1 -Remove    removes the task
#   deckd-win.ps1 -Hub       opens the casa-hub page already logged in (like casa-hub.desktop on Linux)
param([switch]$Install, [switch]$Remove, [switch]$Hub)
$ErrorActionPreference = "Stop"
$prog = Split-Path -Parent $PSScriptRoot
$confdir = if ($env:CASADECK_HOME) { $env:CASADECK_HOME } else { Join-Path (Split-Path -Parent (Split-Path -Parent $prog)) ".config\carplay-deck-win" }
$name = "casa-deck deckd"
# The venv lives with the configuration, outside the repo: a cleanup of the repo (from Linux) does not take it away. If missing, it is recreated.
$py = Join-Path $confdir "venv\Scripts\python.exe"

if ($Hub) { & $py (Join-Path $prog "deckd\deckd.py") hub; return }
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; return }
if ($Install) {
    $act = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    $tr = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $pr = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    $se = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $name -Action $act -Trigger $tr -Principal $pr -Settings $se -Force | Out-Null
    "Task '$name' registered (user $env:USERNAME, limited level)."
    return
}
# already running? (same python copy in the project's venv)
$already = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*deckd.py*" -and $_.ExecutablePath -eq $py }
if ($already) { "deckd already running (pid $($already.ProcessId))"; return }
New-Item -ItemType Directory -Force $confdir | Out-Null
if (-not (Test-Path $py)) {
    python -m venv (Join-Path $confdir "venv")
    & $py -m pip install --quiet psutil pycaw winsdk Pillow numpy tzdata
}
Set-Location (Join-Path $prog "deckd")
$env:PYTHONUTF8 = "1"
Start-Process -FilePath $py -ArgumentList "deckd.py" -WindowStyle Hidden -RedirectStandardOutput (Join-Path $confdir "deckd.log") -RedirectStandardError (Join-Path $confdir "deckd.err")
"deckd started"
