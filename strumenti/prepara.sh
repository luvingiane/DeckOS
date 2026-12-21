#!/bin/sh
# Scarica i sorgenti esterni a commit fissati in ~/.cache/casa-deck (non in /tmp: un riavvio la svuota).
set -e
QUI=$(cd "$(dirname "$0")/.." && pwd)
C=${CASA_CACHE:-$HOME/.cache/casa-deck}
LVGL=933b2352bfec08b231e289546286aa0ef63d5ef8
KERNEL=b466df90d48fb7ef03f331e0c73c8012ac03a12e
prendi() { # url commit cartella
	[ -d "$3/.git" ] || git init -q "$3"
	[ "$(git -C "$3" rev-parse -q --verify HEAD || true)" = "$2" ] && return
	git -C "$3" fetch -q --depth 1 "$1" "$2" && git -C "$3" checkout -q FETCH_HEAD
}
mkdir -p "$C"
prendi https://github.com/lvgl/lvgl "$LVGL" "$C/lvgl"
prendi https://github.com/smaeul/linux "$KERNEL" "$C/linux"
ln -sfn "$C/lvgl" "$QUI/deck/lvgl"
echo pronto
