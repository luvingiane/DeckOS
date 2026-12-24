#!/usr/bin/env python3
"""A demo snapshot for the simulator, with made-up data: deck/deck-sim demo.bin shows every page without a real house.

  demo.py recorded.bin logos/ demo.bin

recorded.bin: a snapshot recorded with deckd/record.py and a cover of your choice; only its images are kept
(cover, background, glass, app icons). logos/: PNG logos named like the dashboard-icons set (manjaro.png,
raspberry-pi.png...). Every line of text (computers, servers, lights, AI) is written here."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deckd"))
import images  # noqa: E402

APP_KEPT = {"zen", "chromium", "org.gnome.Nautilus", "org.kde.konsole", "org.telegram.desktop", "discord-canary", "steam"}


def pieces(d):
    """Lines and IMG blocks of a snapshot."""
    i = 0
    while i < len(d):
        j = d.index(b"\n", i)
        row, i = d[i:j], j + 1
        if row.startswith(b"IMG\t"):
            n = int(row.split(b"\t")[4])
            yield row, d[i:i + n]
            i += n
        else:
            yield row, None


def main(registered, logos, output):
    images_kept, s, app = [], {}, []
    for row, px in pieces(Path(registered).read_bytes()):
        c = row.decode().split("\t")
        if px is not None:
            images_kept.append((c[1], row, px))
        elif c[0] == "S" and len(c) > 2:
            s[c[1]] = c[2]
        elif c[0] == "A" and c[1] in APP_KEPT:
            app.append(row.decode())
    used = {s.get("art"), s.get("background")} | {k for k, _, _ in images_kept if k[1:] == s.get("glass")}
    used |= {a.split("\t")[3] for a in app}
    blocks = [r + b"\n" + px for k, r, px in images_kept if k in used]
    finished = set()

    def logo(name, side):
        p = Path(logos) / f"{name}.png"
        if not p.exists():
            return ""
        k = f"l{side}" + images.key("", name.encode())
        if k not in finished:
            im = images.brand(p.read_bytes(), side)
            px = images.bgra(im)
            blocks.append(f"IMG\t{k}\t{im.width}\t{im.height}\t{len(px)}\tA\n".encode() + px)
            finished.add(k)
        return k

    now = int(time.mktime((2026, 12, 21, 18, 30, 0, 0, 0, -1)))
    S = dict(volume=42, mute=0, play=1, title=s.get("title", "Northern Lights"), artist=s.get("artist", "The Demo Band"),
             album=s.get("album", "Synthetic Skies"), player="AirPlay", monitor_brightness=60, monitor_ok=1, lights_ok=1, lights_conf=1,
             srv_conf=1, srv_ok=1, srv_cpu=14, srv_mem=46, srv_uptime="12 days", srv_ram_tot=64, srv_core=16, srv_ver="8.4.21",
             pos=92000, duration=234000, mixed=0, repeat=1, forward=1, back=1, video=0, ts=1, network="LAN", epoch=now, tz=3600,
             box_brightness=70, mode_network="auto", lang="it", shutdown=60, version="2.0", pc_name="Desktop", srv_name="Proxmox",
             ai_conf=1, pip_si=0, desktop=1, output="Living room", art=s.get("art", ""), background=s.get("background", ""), glass=s.get("glass", ""),
             home="lights|server|ai|screens|pc|audio", accent=s.get("accent", "7c8cf2"))
    rows = ["BEGIN"] + [f"S\t{k}\t{v}" for k, v in S.items()]
    rows += ["Y\tloc:shairport\tAirPlay\tNorthern Lights\tThe Demo Band\t1\t1",
              "Y\tpc:kitchen-pi\tAirPlay · Kitchen Pi\tMorning Radio\tStation One\t1\t0",
              "Y\tloc:browser\tBrowser\tHow solder works\tSome Channel\t0\t0"]
    rows += ["U\tsink.living\tLiving room\tspeakers\t1", "U\tsink.phones\tHeadphones\tspeakers\t0",
              "U\tairplay.kitchen\tKitchen\tairplay\t0", "U\tsink.tv\tTV (HDMI)\ttv\t0"]
    lights = [("Floor lamp", "Living room", 1, 70, 1), ("Ceiling", "Living room", 0, 100, 1), ("Desk", "Study", 1, 45, 1),
            ("Shelf strip", "Study", 1, 30, 1), ("Kitchen", "Kitchen", 0, 100, 0), ("Hallway", "Hallway", 0, 100, 0)]
    rows += [f"L\tlight{i}\t{n}\t{st}\t{on}\t{bright}\t{dim}" for i, (n, st, on, bright, dim) in enumerate(lights)]
    guest = [("100", "docker", "lxc", "running", "10.0.0.20", 31, 8, 6100, 16384, 41, 1036800, "debian · docker", "Portainer||0,Jellyfin||1", "debian-linux"),
             ("101", "homebridge", "lxc", "running", "10.0.0.21", 2, 1, 260, 512, 33, 1036800, "debian · homebridge", "", "debian-linux"),
             ("102", "pihole", "lxc", "running", "10.0.0.22", 1, 1, 110, 512, 28, 1036800, "debian · dns", "", "debian-linux"),
             ("103", "backup", "lxc", "running", "10.0.0.23", 4, 2, 820, 2048, 64, 86400, "debian · backup", "", "debian-linux"),
             ("110", "dev-box", "qemu", "running", "10.0.0.30", 12, 6, 7400, 12288, 52, 14400, "ubuntu · dev", "", "ubuntu-linux"),
             ("120", "windows", "qemu", "stopped", "", 0, 8, 0, 8192, -1, 0, "windows", "", "microsoft-windows"),
             ("121", "macos", "qemu", "stopped", "", 0, 8, 0, 6144, -1, 0, "macos", "", "apple")]
    for g in guest:
        rows.append("G\t" + "\t".join(str(x) for x in g[:13]) + f"\t{logo(g[13], 28)}\t{logo(g[13], 40)}")
    rows += [f"K\tdesk\tDesktop\tManjaro Linux\t1\t\t1\t9\t14200\t32000\t58\t46\t25200\t-1\t{logo("manjaro-linux", 40)}",
              f"K\tlaptop\tLaptop\tFedora Linux\t1\t\t0\t4\t5100\t16000\t40\t41\t9000\t76\t{logo('fedora', 40)}",
              f"K\tpi\tRaspberry Pi\tRaspbian 13\t0\tyesterday at 21:14\t0\t0\t0\t0\t0\t-1\t0\t-1\t{logo('raspberry-pi', 40)}"]
    rows += ["I\t312\t1840\t9420\t61200\t1\t2\t1\t0",
              "Q\tClaude\t5 hours\t64\trenews at 23:00", "Q\tClaude\tWeek\t81\trenews Wed 30 at 07:20",
              "Q\tCodex\tSettimana\t92\t", "M\tclaude-opus-5-5\t214\t6120", "M\tclaude-sonnet-5-5\t388\t2410",
              "M\tclaude-haiku-5-5\t902\t890", "J\tRefactor the parser\trunning\tclaude-opus-5-5",
              "J\tWrite the release notes\tqueued\tclaude-sonnet-5-5", "J\tFix flaky tests\tdone\tclaude-sonnet-5-5"]
    rows += app + ["END"]
    Path(output).write_bytes(b"".join(blocks) + ("\n".join(rows) + "\n").encode())
    print(output, len(blocks), "images,", len(rows), "lines")


if __name__ == "__main__":
    main(*sys.argv[1:4])
