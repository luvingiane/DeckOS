#!/bin/sh
# Compila Vencord con il plugin CasaDeck e lo installa al posto della build in uso (con copia di riserva).
# Uso: discord.sh compila | installa | ripristina        Dopo installa/ripristina va riavviato Discord.
set -e
QUI=$(cd "$(dirname "$0")/.." && pwd); V=${CASA_CACHE:-$HOME/.cache/casa-deck}/Vencord
D=$HOME/.config/Vencord/dist; R=$HOME/.config/Vencord/dist.prima-di-casadeck
case $1 in
compila)
	[ -d "$V/.git" ] || git clone -q --filter=blob:none https://github.com/Vendicated/Vencord "$V"
	mkdir -p "$V/src/userplugins" && \cp -rfT "$QUI/discord/casaDeck.discordDesktop" "$V/src/userplugins/casaDeck.discordDesktop"
	cd "$V" && npx --yes pnpm@12.15.0 install --frozen-lockfile
	npx tsc --noEmit -p . 2>&1 | grep userplugins && exit 1
	npx pnpm@12.15.0 build --standalone --disable-updater
	grep -q CasaDeck dist/renderer.js && echo "pronto" ;;
installa)
	grep -q CasaDeck "$V/dist/renderer.js"
	[ -d "$R" ] || \cp -r "$D" "$R"
	for f in patcher preload renderer; do \cp -f "$V/dist/$f.js" "$V/dist/$f.js.map" "$D/"; done
	\cp -f "$V/dist/renderer.css" "$D/"; echo "installato: riavvia Discord" ;;
ripristina) \cp -rfT "$R" "$D"; echo "ripristinato: riavvia Discord" ;;
*) sed -n 2,3p "$0"; exit 1 ;;
esac
