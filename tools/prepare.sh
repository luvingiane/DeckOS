#!/bin/sh
# Downloads the external sources at pinned commits into ~/.cache/casa-deck (not /tmp: a reboot empties it).
set -e
HERE=$(cd "$(dirname "$0")/.." && pwd)
C=${CASA_CACHE:-$HOME/.cache/casa-deck}
LVGL=933b2352bfec08b231e289546286aa0ef63d5ef8
KERNEL=b466df90d48fb7ef03f331e0c73c8012ac03a12e
take() { # url commit folder
	[ -d "$3/.git" ] || git init -q "$3"
	[ "$(git -C "$3" rev-parse -q --verify HEAD || true)" = "$2" ] && return
	git -C "$3" fetch -q --depth 1 "$1" "$2" && git -C "$3" checkout -q FETCH_HEAD
}
mkdir -p "$C"
take https://github.com/lvgl/lvgl "$LVGL" "$C/lvgl"
take https://github.com/smaeul/linux "$KERNEL" "$C/linux"
ln -sfn "$C/lvgl" "$HERE/deck/lvgl"
echo ready
