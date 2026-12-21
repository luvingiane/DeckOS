#!/bin/sh
# Ricostruisce Image (kernel + initramfs con il deck) e deck.dtb in ~/.cache/casa-deck/uscita.
set -e
QUI=$(cd "$(dirname "$0")/.." && pwd)
C=${CASA_CACHE:-$HOME/.cache/casa-deck}
K=$C/linux; L=$C/rootfs-list.txt; U=$C/uscita
mkdir -p "$U"
# pannello
\cp -f "$QUI/box/panel-he0801a068.c" "$QUI/box/he0801a068-seq.h" "$K/drivers/gpu/drm/panel/"
grep -q HE0801A068 "$K/drivers/gpu/drm/panel/Makefile" || {
	echo 'obj-$(CONFIG_DRM_PANEL_HE0801A068) += panel-he0801a068.o' >> "$K/drivers/gpu/drm/panel/Makefile"
	sed -i 's/^endmenu$/config DRM_PANEL_HE0801A068\n\ttristate "HE0801A068 DSI panel"\n\tdepends on OF \&\& DRM_MIPI_DSI \&\& BACKLIGHT_CLASS_DEVICE\n\nendmenu/' "$K/drivers/gpu/drm/panel/Kconfig"
}
D=$K/arch/riscv/boot/dts/allwinner
\cp -f "$QUI/box/sun20i-f133-carplay.dts" "$D/"
grep -q f133-carplay "$D/Makefile" || echo 'dtb-$(CONFIG_ARCH_SUNXI) += sun20i-f133-carplay.dtb' >> "$D/Makefile"
# modifiche al kernel
git -C "$K" apply --reverse --check "$QUI/box/kernel.patch" 2>/dev/null || git -C "$K" apply "$QUI/box/kernel.patch"
# initramfs
{
	for d in dev proc sys tmp bin sbin etc root usr usr/bin usr/sbin lib lib/firmware; do echo "dir /$d 755 0 0"; done
	echo "nod /dev/console 600 0 0 c 5 1"; echo "nod /dev/null 666 0 0 c 1 3"; echo "nod /dev/tty0 600 0 0 c 4 0"
	echo "file /init $QUI/box/init 755 0 0"
	echo "file /bin/busybox $QUI/box/busybox 755 0 0"
	echo "file /bin/deck $QUI/deck/deck 755 0 0"
	# WiFi, se compilato come in box/wifi/README.md (in $C/wifi/box): senza, il box funziona solo via USB
	echo "file /bin/wifi $QUI/box/wifi/wifi.sh 755 0 0"
	if [ -f "$C/wifi/box/ssv.ko" ]; then
		for f in wpa_supplicant wpa_cli; do echo "file /bin/$f $C/wifi/box/$f 755 0 0"; done
		echo "file /lib/ssv.ko $C/wifi/box/ssv.ko 644 0 0"
		for f in ssv6x5x-sw.bin ssv6x5x-wifi.cfg; do echo "file /lib/firmware/$f $C/wifi/box/$f 644 0 0"; done
	fi
	while read -r a; do echo "slink $a /bin/busybox 777 0 0"; done < "$QUI/box/applet.txt"
} > "$L"
# senza questi il box non parte o si riavvia da solo (devmem accarezza il watchdog)
for c in devmem ifconfig telnetd grep mount sleep dmesg; do grep -q "/$c\$" "$QUI/box/applet.txt" || { echo "manca $c"; exit 1; }; done
sed "s#@ROOTFS_LIST@#$L#" "$QUI/box/kernel.config" > "$K/.config"
M="make -C $K ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- -j$(nproc)"
$M olddefconfig > "$C/kernel.log" 2>&1
$M Image dtbs >> "$C/kernel.log" 2>&1 || { tail -20 "$C/kernel.log"; exit 1; }
\cp -f "$K/arch/riscv/boot/Image" "$U/Image"
\cp -f "$D/sun20i-f133-carplay.dtb" "$U/deck.dtb"
ls -l "$U"
