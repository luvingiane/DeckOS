#!/bin/sh
# Builds Vencord with the CasaDeck plugin and installs it in place of the build in use (with a backup copy).
# Use: discord.sh build | install | restore        After install/restore Discord must be restarted.
set -e
HERE=$(cd "$(dirname "$0")/.." && pwd); V=${CASA_CACHE:-$HOME/.cache/casa-deck}/Vencord
D=$HOME/.config/Vencord/dist; R=$HOME/.config/Vencord/dist.before-di-casadeck
case $1 in
build)
	[ -d "$V/.git" ] || git clone -q --filter=blob:none https://github.com/Vendicated/Vencord "$V"
	mkdir -p "$V/src/userplugins" && \cp -rfT "$HERE/discord/casaDeck.discordDesktop" "$V/src/userplugins/casaDeck.discordDesktop"
	cd "$V" && npx --yes pnpm@12.15.0 install --frozen-lockfile
	npx tsc --noEmit -p . 2>&1 | grep userplugins && exit 1
	npx pnpm@12.15.0 build --standalone --disable-updater
	grep -q HomeDeck dist/renderer.js && echo "ready" ;;
install)
	grep -q HomeDeck "$V/dist/renderer.js"
	[ -d "$R" ] || \cp -r "$D" "$R"
	for f in patcher preload renderer; do \cp -f "$V/dist/$f.js" "$V/dist/$f.js.map" "$D/"; done
	\cp -f "$V/dist/renderer.css" "$D/"; echo "installed: restart Discord" ;;
restore) \cp -rfT "$R" "$D"; echo "restored: restart Discord" ;;
*) sed -n 2,3p "$0"; exit 1 ;;
esac
