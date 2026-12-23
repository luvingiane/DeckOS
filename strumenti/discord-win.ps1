# Installa su Windows il Vencord col plugin CasaDeck, COME UTENTE (in %APPDATA%\Vencord\dist, con copia di riserva).
# La build e' la stessa di Linux: si compila li' con "strumenti/discord.sh compila" e si copia la cartella dist.
# Uso: discord-win.ps1 -Da <cartella dist>      installa      (poi riavviare Discord)
#      discord-win.ps1 -Ripristina              rimette il Vencord di prima
param([string]$Da, [switch]$Ripristina)
$ErrorActionPreference = "Stop"
$d = Join-Path $env:APPDATA "Vencord\dist"
$r = Join-Path $env:APPDATA "Vencord\dist.prima-di-casadeck"
if ($Ripristina) { Copy-Item -Recurse -Force (Join-Path $r "*") $d; "ripristinato: riavvia Discord"; return }
if (-not $Da) { Get-Content $PSCommandPath -TotalCount 4 | Select-Object -Skip 2; return }
if (-not (Select-String -Quiet -SimpleMatch "casa-deck-discord" (Join-Path $Da "patcher.js"))) { throw "in $Da non c'e' la build col plugin CasaDeck" }
if (-not (Test-Path $d)) { throw "Vencord non e' installato ($d manca): prima l'installer di Vencord" }
if (-not (Test-Path $r)) { Copy-Item -Recurse $d $r }
foreach ($f in "patcher", "preload", "renderer") { Copy-Item -Force (Join-Path $Da "$f.js"), (Join-Path $Da "$f.js.map") $d }
Copy-Item -Force (Join-Path $Da "renderer.css") $d
"installato: riavvia Discord"
