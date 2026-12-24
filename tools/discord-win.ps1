# Installs on Windows the Vencord with the CasaDeck plugin, AS THE USER (in %APPDATA%\Vencord\dist, with a backup copy).
# The build is the same as on Linux: built there with "tools/discord.sh build" and the dist folder copied over.
# Use: discord-win.ps1 -From <dist folder>    install      (then restart Discord)
#      discord-win.ps1 -Restore                puts back the previous Vencord
param([string]$From, [switch]$Restore)
$ErrorActionPreference = "Stop"
$d = Join-Path $env:APPDATA "Vencord\dist"
$r = Join-Path $env:APPDATA "Vencord\dist.before-di-casadeck"
if ($Restore) { Copy-Item -Recurse -Force (Join-Path $r "*") $d; "restored: restart Discord"; return }
if (-not $From) { Get-Content $PSCommandPath -TotalCount 4 | Select-Object -Skip 2; return }
if (-not (Select-String -Quiet -SimpleMatch "casa-deck-discord" (Join-Path $From "patcher.js"))) { throw "in $From there is no build with the CasaDeck plugin" }
if (-not (Test-Path $d)) { throw "Vencord is not installed ($d is missing): run Vencord's installer first" }
if (-not (Test-Path $r)) { Copy-Item -Recurse $d $r }
foreach ($f in "patcher", "preload", "renderer") { Copy-Item -Force (Join-Path $From "$f.js"), (Join-Path $From "$f.js.map") $d }
Copy-Item -Force (Join-Path $From "renderer.css") $d
"installed: restart Discord"
