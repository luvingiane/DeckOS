# Avvia deckd su Windows COME UTENTE (mai amministratore). Uso:
#   deckd-win.ps1            avvia (se non gira gia')
#   deckd-win.ps1 -Installa  registra l'attivita' pianificata dell'utente all'accesso (nessun servizio, nessun admin)
#   deckd-win.ps1 -Rimuovi   toglie l'attivita'
#   deckd-win.ps1 -Hub       apre la pagina di casa-hub gia' entrati (come casa-hub.desktop su Linux)
param([switch]$Installa, [switch]$Rimuovi, [switch]$Hub)
$ErrorActionPreference = "Stop"
$prog = Split-Path -Parent $PSScriptRoot
$casa = if ($env:CASADECK_HOME) { $env:CASADECK_HOME } else { Join-Path (Split-Path -Parent (Split-Path -Parent $prog)) ".config\carplay-deck-win" }
$nome = "casa-deck deckd"
# Il venv sta con la configurazione, fuori dal repo: una pulizia del repo (da Linux) non lo porta via. Se manca, si rifa'.
$py = Join-Path $casa "venv\Scripts\python.exe"

if ($Hub) { & $py (Join-Path $prog "deckd\deckd.py") hub; return }
if ($Rimuovi) { Unregister-ScheduledTask -TaskName $nome -Confirm:$false; return }
if ($Installa) {
    $az = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    $tr = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $pr = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    $se = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $nome -Action $az -Trigger $tr -Principal $pr -Settings $se -Force | Out-Null
    "Attivita' '$nome' registrata (utente $env:USERNAME, livello limitato)."
    return
}
# gia' in esecuzione? (stessa copia di python nel venv del progetto)
$gia = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*deckd.py*" -and $_.ExecutablePath -eq $py }
if ($gia) { "deckd gira gia' (pid $($gia.ProcessId))"; return }
New-Item -ItemType Directory -Force $casa | Out-Null
if (-not (Test-Path $py)) {
    python -m venv (Join-Path $casa "venv")
    & $py -m pip install --quiet psutil pycaw winsdk Pillow numpy tzdata
}
Set-Location (Join-Path $prog "deckd")
$env:PYTHONUTF8 = "1"
Start-Process -FilePath $py -ArgumentList "deckd.py" -WindowStyle Hidden -RedirectStandardOutput (Join-Path $casa "deckd.log") -RedirectStandardError (Join-Path $casa "deckd.err")
"deckd avviato"
