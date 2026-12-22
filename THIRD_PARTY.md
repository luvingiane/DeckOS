# Third-party code and data

Files in this repository that come from, or modify, other projects. Everything not listed here is GPL-3.0-or-later
([LICENSE](LICENSE)).

| Path | Origin | License |
|---|---|---|
| `box/panel-he0801a068.c` | Linux DRM panel driver written for this panel | GPL-2.0-or-later |
| `box/sun20i-f133-carplay.dts` | Device tree for this board, includes the kernel's `sun20i-d1.dtsi` | GPL-2.0-or-later OR MIT |
| `box/kernel.patch`, `box/kernel.config` | Changes and configuration for [smaeul/linux](https://github.com/smaeul/linux) `d1/all` | GPL-2.0 (the kernel's license) |
| `box/opensbi-sun20i-d1.c` | [OpenSBI](https://github.com/riscv-software-src/opensbi) `platform/generic/allwinner/sun20i-d1.c`, Copyright (c) 2022 Samuel Holland, with cache setup added | BSD-2-Clause |
| `box/prebuilt/fw_jump.bin` | OpenSBI 1.9, built for this box (see README, Status) | BSD-2-Clause |
| `box/boot0/f133-ddr.bin` | DRAM init payload from [xfel](https://github.com/xboot/xfel) `chips/d1_f133.c` (commit 96788a0), Copyright (c) Jianjun Jiang; it contains Allwinner's DRAM init code as distributed by xfel | MIT |
| `box/wifi/ssv6x5x-6.1.patch` | Patch for [cdhigh/armbian_sv6256p](https://github.com/cdhigh/armbian_sv6256p) at d0c7c5a (iComm SV6256P driver) | GPL-2.0 |
| `box/wifi/wpa_supplicant.config` | Build configuration for [wpa_supplicant](https://w1.fi/wpa_supplicant/) 2.11 | BSD-3-Clause |
| `discord/casaDeck.discordDesktop/` | Plugin for [Vencord](https://github.com/Vendicated/Vencord) | GPL-3.0-or-later |
| `deck/fonts/Inter-*.ttf`, Inter glyphs in `deck/gen/` | [Inter](https://github.com/rsms/inter) by Rasmus Andersson | SIL Open Font License 1.1 |
| `deck/fonts/NotoSansJP-sub.ttf` (subset: kana and JIS level 1 kanji), `deck/gen/f_jp*.c` | [Noto Sans CJK JP](https://github.com/notofonts/noto-cjk) by Google and Adobe | SIL Open Font License 1.1 |
| `deck/fonts/Symbols-Fill.ttf`, icon glyphs in `deck/gen/` | [Material Symbols](https://github.com/google/material-design-icons) by Google | Apache-2.0 |
| `deck/demo.bin` | Demo data: an abstract cover drawn for this repo, app icons from the desktop icon theme, distribution logos from [homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) | Logos and app icons are trademarks of their owners and are used only to illustrate the interface |

Fetched at build time and not stored here: [LVGL](https://github.com/lvgl/lvgl) (MIT), the Linux kernel (GPL-2.0),
[BusyBox](https://busybox.net) (GPL-2.0), [libnl](https://github.com/thom311/libnl) (LGPL-2.1).
