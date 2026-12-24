"""Images for the deck: cover, blurred background and accent color, app logos and icons.

All the heavy work happens here on the PC: the box receives ready pixels (ARGB8888, BGRA order)
and draws them without processing."""
import base64
import colorsys
import configparser
import glob
import hashlib
import io
import os
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

BACKGROUND_W, BACKGROUND_H = 1024, 600
ART = 600
ART_X = 84             # the cover starts right after the dock (4 + 76 + 4), it does not go under it
GAME_W = 1024
# the deck's glass zones, the same in ui.c: dock and band of the Home tiles (x, y, width, height)
GLASSES = {"v": (4, 4, 76, 592), "t": (104, 362, 896, 226), "q": (664, 14, 336, 574),   # dock, tiles in a row, tiles in the grid
         "p": (0, 0, 1024, 600)}                                                        # everything: the cards of the other pages
BASE_BACKGROUND = (10, 14, 23)
TINT_GLASS = (24, 32, 52)


def bgra(im):
    """Pixels in LVGL's ARGB8888 format (in memory: B, G, R, A)."""
    return im.convert("RGBA").tobytes("raw", "BGRA")


def key(prefix, data):
    return prefix + hashlib.sha1(data).hexdigest()[:12]


def read_url(url, timeout=6):
    """Bytes from file:// or http(s), or None."""
    try:
        if url.startswith("data:") and ";base64," in url:   # another computer's cover, arrived through the hub
            return base64.b64decode(url.split(",", 1)[1])
        if url.startswith("file://"):
            return Path(urllib.parse.unquote(url[7:])).read_bytes()
        if url.startswith("/") or Path(url).drive:      # local path (C:\... on Windows too)
            return Path(url).read_bytes()
        if url.startswith(("http://", "https://")):
            req = urllib.request.Request(url, headers={"User-Agent": "deckd"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(4 << 20)
    except Exception:
        return None
    return None


def thumbnail_jpeg(data, side=240):
    """A small cover (JPEG, base64) to send to the other computers through the hub, or ''."""
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((side, side))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return base64.b64encode(b.getvalue()).decode()
    except Exception:
        return ""


def thumbnail_youtube(url):
    """Big thumbnail of a YouTube video: the browser passes a 336-pixel one. None if it is not YouTube or there is none."""
    import re
    m = re.match(r"https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})(?![\w-])", url or "")
    for n in ("maxresdefault", "sddefault") if m else ():
        d = read_url(f"https://i.ytimg.com/vi/{m[1]}/{n}.jpg")
        if d and len(d) > 2000:
            return d
    return None


def accent(im):
    """Accent color readable on a dark background: the most common saturated tint of the cover."""
    small = im.convert("RGB").resize((40, 40))
    buckets = {}
    px = small.tobytes()
    for r, g, b in zip(px[0::3], px[1::3], px[2::3]):
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.25 or v < 0.25:
            continue
        k = int(h * 24)
        weight = s * v
        tot = buckets.setdefault(k, [0.0, 0.0, 0.0, 0.0])
        tot[0] += weight
        tot[1] += h * weight
        tot[2] += s * weight
        tot[3] += v * weight
    if not buckets:
        return 0xC7D2FE  # gray cover: a light neutral accent
    p, h, s, _ = max(buckets.values(), key=lambda t: t[0])
    h, s = h / p, s / p
    r, g, b = colorsys.hsv_to_rgb(h, max(0.40, min(0.70, s)), 0.95)
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


# Arch and Debian (fonts-noto-color-emoji, fonts-dejavu-core) put them in different places
EMOJI_FONT = ["/usr/share/fonts/noto/NotoColorEmoji.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", "C:/Windows/Fonts/seguiemj.ttf"]
SIMBOLI_FONT = ["/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/seguisym.ttf"]


def emoji(c, side):
    """An emoji (or a symbol the box's fonts lack) in color, side pixels tall, ARGB8888; None if missing."""
    from PIL import ImageFont
    for font, dim, color in [(p, 109, True) for p in EMOJI_FONT] + [(p, 96, False) for p in SIMBOLI_FONT]:
        try:
            f = ImageFont.truetype(font, dim)
        except OSError:
            continue
        im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((10, 10), c, font=f, embedded_color=color, fill=None if color else (255, 255, 255, 255))
        b = im.getbbox()
        if not b:
            continue
        im = im.crop(b)
        w = max(1, round(im.width * side / max(im.height, 1)))
        return im.resize((min(w, side * 2), side), Image.LANCZOS)
    return None


def x8888(rgb):
    """RGB (numpy h,w,3) in the box screen's format (XRGB8888: in memory B, G, R, 255): copied without converting."""
    import numpy as np
    c = np.clip(rgb, 0, 255).astype(np.uint8)
    return np.dstack([c[..., 2], c[..., 1], c[..., 0], np.full(c.shape[:2], 255, np.uint8)])


def a565(rgb):
    """RGB (numpy h,w,3) to RGB565 with an 8x8 dither: without it, dark gradients would band."""
    import numpy as np
    m = np.array([[0]])
    for _ in range(3):
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    h, w, _ = rgb.shape
    r = (np.tile(m, (h // 8 + 1, w // 8 + 1))[:h, :w] / 64.0 - 0.5)[..., None]
    x = np.clip(rgb.astype(np.float32) + r * np.array([8, 4, 8]), 0, 255).astype(np.uint16)
    return ((x[..., 0] >> 3) << 11 | (x[..., 1] >> 2) << 5 | x[..., 2] >> 3).astype("<u2")


def senza_bands(im, threshold=14):
    """Removes the black bars above and below (4:3 YouTube thumbnails), at most a third per side."""
    import numpy as np
    r = np.asarray(im.convert("L")).mean(axis=1)
    n, su, down = len(r), 0, 0
    while su < n // 3 and r[su] < threshold:
        su += 1
    while down < n // 3 and r[n - 1 - down] < threshold:
        down += 1
    return im.crop((0, su, im.width, n - down)) if su + down and n - su - down >= n // 2 else im


def cover(data, game=False):
    """From an image's bytes: (ART x ART art that fades to the right, blurred screen background, accent, glasses).
    For a game or a video the art is as wide as the screen.
    The two images are (width, height, format, pixels): "M" = RGB565 + alpha, "5" = RGB565."""
    import numpy as np
    im = senza_bands(Image.open(io.BytesIO(data)).convert("RGB"))
    side = min(im.size)
    q = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2))

    wide16 = not game and im.width / im.height > 1.5          # a video thumbnail: whole, as wide as the screen
    if wide16:
        q = im
    if game:
        r = min(im.width / GAME_W, im.height / ART)
        w, h = GAME_W * r, ART * r
        q = im.crop((round((im.width - w) / 2), round((im.height - h) / 2), round((im.width + w) / 2), round((im.height + h) / 2)))
    acc = accent(q)
    # light covers get darkened: white text goes on them
    media = float(np.asarray(q.convert("L").resize((32, 32))).mean())
    if media > 105:
        q = q.point(lambda v: int(v * 105 / media))

    # the art starts at the left edge, goes under the dock and fades out to the right; the text goes over it
    wide = GAME_W if game or wide16 else ART
    high = min(ART, round(GAME_W * im.height / im.width)) if wide16 else ART
    x, y = np.linspace(0, 1, wide), np.arange(high)
    art = np.asarray(q.resize((wide, high), Image.LANCZOS)).astype(np.float32)
    # vignette at the top: source, volume and output are there, and with light covers they disappeared
    art *= np.interp(y, [0, 40, 130], [0.30, 0.42, 1])[:, None, None]
    if game:       # full up to the right edge, slightly darker at the bottom where title and tiles are
        alfa = np.full(wide, 0.70)[None, :] * np.interp(y / ART, [0, 0.25, 0.5, 1], [1, 1, 0.72, 0.72])[:, None]
    elif wide16:   # ends before the bottom: where the title is it fades, thumbnails often have their own lettering
        alfa = np.full(wide, 0.80)[None, :] * np.interp(y / high, [0, 0.30, 0.52, 0.8, 1], [1, 1, 0.30, 0.16, 0])[:, None]
    else:
        # fades in next to the dock (you cannot see where it starts), full in the middle, fades out to the right
        alfa = np.tile(np.interp(x, [0, 0.55, 0.82, 1], [0.82, 0.80, 0.30, 0]), (high, 1))
    # where the art is transparent too the band at the top stays dark
    alfa = np.maximum(alfa, np.interp(y, [0, 40, 130], [0.75, 0.70, 0])[:, None] * (1 if wide == GAME_W else np.interp(x, [0, 0.8, 1], [1, 1, 0])[None, :]))
    if wide == ART:      # next to the dock: fades in, top band included, with no visible edge
        alfa = alfa * np.interp(x, [0, 0.10, 0.32], [0, 0.35, 1])[None, :]

    # behind: the cover blurred full screen (at low resolution: fast and soft), darkened just enough for the text
    p = q.resize((128, 128), Image.BILINEAR).crop((0, 26, 128, 101)).filter(ImageFilter.GaussianBlur(7))
    sf = np.asarray(p.resize((BACKGROUND_W, BACKGROUND_H), Image.BICUBIC)).astype(np.float32)
    sf = np.array(BASE_BACKGROUND) * 0.30 + sf * 0.70
    sf *= np.interp(np.arange(BACKGROUND_H), [0, 40, 130], [0.55, 0.65, 1])[:, None, None]   # at the top: source and volume

    # glass: what is seen under the dock and the tiles, really blurred and lightly tinted
    below = sf.copy()
    k = alfa[..., None]
    ax = 0 if wide == GAME_W else ART_X
    below[:high, ax:ax + wide] = below[:high, ax:ax + wide] * (1 - k) + art * k
    vp = Image.fromarray(np.clip(below, 0, 255).astype(np.uint8)).resize((256, 150), Image.BOX).filter(ImageFilter.GaussianBlur(5))
    v = np.asarray(vp.resize((BACKGROUND_W, BACKGROUND_H), Image.BICUBIC)).astype(np.float32)
    # the dock is darker: it has small gray icons
    tinted = lambda n, z: z * (0.52 if n in "vp" else 0.76) + np.array(TINT_GLASS) * (0.40 if n in "vp" else 0.24)   # dock and pages darker: lots of text
    # no full-screen glass ("p", 1.2 MB) for covers: over Home and Audio the windows are solid
    tinted_c = lambda n, z: z * (0.70 if n == "v" else 0.76) + np.array(TINT_GLASS) * (0.22 if n == "v" else 0.24)   # the dock lets the background through
    glasses = {n: (w, h, "5", a565(tinted_c(n, v[y0:y0 + h, x0:x0 + w])).tobytes()) for n, (x0, y0, w, h) in GLASSES.items() if n != "p"}
    # ...but the windows on top (call, confirmations, outputs) want a glass: at 1/4 (77 KB), the box enlarges it; it is already blurred
    glasses["o"] = (256, 150, "5", a565(tinted("p", np.asarray(vp).astype(np.float32))).tobytes())
    art = (wide, high, "M", a565(art).tobytes() + (alfa * 255).astype(np.uint8).tobytes())
    return art, (BACKGROUND_W, BACKGROUND_H, "5", a565(sf).tobytes()), acc, glasses


def background_home(data):
    """The background chosen on the hub's page, with the screen idle: sharp, darkened just enough for white text,
    with its accent and the glass of dock and tiles. Returns (background, accent, glasses) like cover()."""
    import numpy as np
    im = Image.open(io.BytesIO(data)).convert("RGB")
    r = max(BACKGROUND_W / im.width, BACKGROUND_H / im.height)
    im = im.resize((max(BACKGROUND_W, round(im.width * r)), max(BACKGROUND_H, round(im.height * r))), Image.LANCZOS)
    x0, y0 = (im.width - BACKGROUND_W) // 2, (im.height - BACKGROUND_H) // 2
    im = im.crop((x0, y0, x0 + BACKGROUND_W, y0 + BACKGROUND_H))
    acc = accent(im)
    sf = np.asarray(im).astype(np.float32)
    # busy photos (a satellite view, foliage): fine detail fights the white text drawn straight on the background
    # (section titles, subtitles, the date): blend in a blurred copy, then darken to an average a white text reads on
    soft = np.asarray(im.filter(ImageFilter.GaussianBlur(6))).astype(np.float32)
    sf = sf * 0.6 + soft * 0.4
    sf *= min(1.0, 62 / max(float(sf.mean()), 1.0))                                 # light images get darkened
    sf *= np.interp(np.arange(BACKGROUND_H), [0, 40, 130], [0.45, 0.6, 1])[:, None, None]   # at the top: volume and source
    v = Image.fromarray(np.clip(sf, 0, 255).astype(np.uint8)).resize((256, 150), Image.BOX).filter(ImageFilter.GaussianBlur(5))
    v = np.asarray(v.resize((BACKGROUND_W, BACKGROUND_H), Image.BICUBIC)).astype(np.float32)
    tinted = lambda n, z: z * (0.52 if n in "vp" else 0.76) + np.array(TINT_GLASS) * (0.40 if n in "vp" else 0.24)   # dock and pages darker: lots of text
    # full-screen background and page glass are drawn at every frame while scrolling: in the screen's format
    fmt = lambda n, z: (z.shape[1], z.shape[0], "X", x8888(z).tobytes()) if n == "p" else (z.shape[1], z.shape[0], "5", a565(z).tobytes())
    glasses = {n: fmt(n, tinted(n, v[y:y + h, x:x + w])) for n, (x, y, w, h) in GLASSES.items()}
    return (BACKGROUND_W, BACKGROUND_H, "X", x8888(sf).tobytes()), acc, glasses


def logo(data, side=36):
    """A logo (webp/png) in a side x side square, transparency kept."""
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    im.thumbnail((side, side), Image.LANCZOS)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2), im)
    return canvas


def brand(data, side=40):
    """A logo in a single color, like the deck's icons: the dark parts (black outlines) become empty, the rest solid."""
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))
    r, g, b, a = im.split()
    full = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: max(0, min(255, (v - 50) * 3)))
    only = Image.new("RGBA", im.size, (203, 213, 225, 0))
    only.putalpha(ImageChops.multiply(a, full))
    only.thumbnail((side, side), Image.LANCZOS)
    canvas = Image.new("RGBA", (side, side), (203, 213, 225, 0))
    canvas.paste(only, ((side - only.width) // 2, (side - only.height) // 2))
    return canvas


def rounded(data, side):
    """Round avatar."""
    im = Image.open(io.BytesIO(data)).convert("RGBA").resize((side, side), Image.LANCZOS)
    m = Image.new("L", (side * 4, side * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, side * 4 - 1, side * 4 - 1), fill=255)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m.resize((side, side), Image.LANCZOS)))
    return im


# ---------------------------------------------------------------- desktop applications
FOLDERS_DESKTOP = [Path.home() / ".local/share/applications", Path("/usr/share/applications"),
                    Path("/var/lib/flatpak/exports/share/applications"),
                    Path.home() / ".local/share/flatpak/exports/share/applications"]
FOLDERS_ICONS = [Path.home() / ".local/share/icons", Path("/usr/share/icons"),
                  Path("/var/lib/flatpak/exports/share/icons"), Path.home() / ".local/share/flatpak/exports/share/icons"]


def find_desktop(name):
    for c in FOLDERS_DESKTOP:      # "org.telegram.desktop" is already the file name without extension
        if (c / (name + ".desktop")).exists():
            return c / (name + ".desktop")
    name = name[:-8] if name.endswith(".desktop") else name
    for c in FOLDERS_DESKTOP:
        p = c / (name + ".desktop")
        if p.exists():
            return p
    # short names like "zen" (zen-browser) or "parsec" (com.parsecgaming.parsec), never a generic "contains"
    candidates = [p for c in FOLDERS_DESKTOP for p in c.glob("*.desktop")
                 if p.stem.endswith("." + name) or p.stem.startswith((name + "-", name + "_"))]
    return min(candidates, key=lambda p: len(p.stem)) if candidates else None


def read_desktop(p):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read(p, encoding="utf-8")
        e = cp["Desktop Entry"]
    except Exception:
        return None
    executable = (e.get("Exec", "").split() or [""])[0]
    if executable in ("env", "flatpak", "/usr/bin/flatpak") or "=" in executable:
        process = e.get("StartupWMClass", "") or p.stem.split(".")[-1]
    else:
        process = os.path.basename(executable)
    return {"id": p.stem, "name": e.get("Name[it]") or e.get("Name", p.stem), "icon": e.get("Icon", ""),
            "process": process, "desktop": str(p)}


def png_icon(name, side=48):
    """PNG of the theme icon (the closest size), svg converted with rsvg-convert. Bytes or None."""
    if not name:
        return None
    if name.startswith("/") and Path(name).exists():
        p = Path(name)
    else:
        candidates = []
        for c in FOLDERS_ICONS:
            for est in ("png", "svg"):
                candidates += glob.glob(f"{c}/*/*/apps/{name}.{est}")
        candidates += glob.glob(f"/usr/share/pixmaps/{name}.png") + glob.glob(f"/usr/share/pixmaps/{name}.svg")
        if not candidates:
            return None

        def size(x):
            for part in x.split("/"):
                if "x" in part and part.split("x")[0].isdigit():
                    return abs(int(part.split("x")[0]) - side * 2)
            return 0 if x.endswith(".svg") else 999
        p = Path(min(candidates, key=size))
    if p.suffix == ".svg":
        try:
            return subprocess.run(["rsvg-convert", "-w", str(side * 2), "-h", str(side * 2), str(p)],
                                  capture_output=True, timeout=5).stdout or None
        except Exception:
            return None
    try:
        return p.read_bytes()
    except Exception:
        return None


if __name__ == "__main__":
    # quick check: accent of a full red, background and cover of the right size
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), (200, 20, 30)).save(buf, "PNG")
    art, sf, a, glasses = cover(buf.getvalue())
    assert len(art[3]) == ART * ART * 3 and len(sf[3]) == BACKGROUND_W * BACKGROUND_H * 2
    assert (a >> 16) > 200 and (a & 0xFF) < 120, hex(a)
    for size in ((1920, 1080), (1920, 620), (600, 900)):
        b2 = io.BytesIO()
        Image.new("RGB", size, (200, 20, 30)).save(b2, "PNG")
        assert len(cover(b2.getvalue(), True)[0][3]) == GAME_W * ART * 3
    b2 = io.BytesIO()
    Image.new("RGB", (1280, 720), (200, 20, 30)).save(b2, "PNG")
    assert all(len(v[3]) == v[0] * v[1] * 2 for v in glasses.values())
    assert cover(b2.getvalue())[0][:2] == (GAME_W, 576)                      # 16:9 intero
    b2 = io.BytesIO()
    lg = Image.new("RGBA", (100, 50), (0, 0, 0, 255))
    lg.paste((200, 20, 40, 255), (50, 0, 100, 50))
    lg.save(b2, "PNG")
    m = brand(b2.getvalue())
    assert m.getpixel((35, 20)) == (203, 213, 225, 255) and m.getpixel((5, 20))[3] == 0          # full red, empty black
    black = Image.new("RGB", (400, 300), (0, 0, 0))
    black.paste((90, 90, 90), (0, 40, 400, 260))
    assert senza_bands(black).size == (400, 220)
    print("ok", hex(a))
