"""Immagini per il deck: copertina, sfondo sfocato e colore d'accento, logo e icone delle app.

Tutto il lavoro pesante si fa qui sul PC: il box riceve pixel pronti (ARGB8888, ordine BGRA)
e li disegna senza elaborarli.
"""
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

SFONDO_W, SFONDO_H = 1024, 600
ARTE = 600
ARTE_X = 84             # la copertina parte subito a destra della dock (4 + 76 + 4), non ci passa sotto
GIOCO_W = 1024
# zone di vetro del deck, uguali in ui.c: dock e fascia dei riquadri di Casa (x, y, larghezza, altezza)
VETRI = {"v": (4, 4, 76, 592), "t": (104, 362, 896, 226), "q": (664, 14, 336, 574),   # dock, riquadri in riga, riquadri in griglia
         "p": (0, 0, 1024, 600)}                                                        # tutto: le schede delle altre pagine
BASE_SFONDO = (10, 14, 23)
TINTA_VETRO = (24, 32, 52)


def bgra(im):
    """Pixel nel formato ARGB8888 di LVGL (in memoria: B, G, R, A)."""
    return im.convert("RGBA").tobytes("raw", "BGRA")


def chiave(prefisso, dati):
    return prefisso + hashlib.sha1(dati).hexdigest()[:12]


def leggi_url(url, timeout=6):
    """Byte da file:// o http(s), oppure None."""
    try:
        if url.startswith("data:") and ";base64," in url:   # la copertina di un altro computer, arrivata dall'hub
            return base64.b64decode(url.split(",", 1)[1])
        if url.startswith("file://"):
            return Path(urllib.parse.unquote(url[7:])).read_bytes()
        if url.startswith("/") or Path(url).drive:      # percorso locale (anche C:\... su Windows)
            return Path(url).read_bytes()
        if url.startswith(("http://", "https://")):
            req = urllib.request.Request(url, headers={"User-Agent": "deckd"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(4 << 20)
    except Exception:
        return None
    return None


def miniatura_jpeg(dati, lato=240):
    """Una copertina piccola (JPEG, base64) da mandare agli altri computer tramite l'hub, o ''."""
    try:
        im = Image.open(io.BytesIO(dati)).convert("RGB")
        im.thumbnail((lato, lato))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return base64.b64encode(b.getvalue()).decode()
    except Exception:
        return ""


def miniatura_youtube(url):
    """Miniatura grande di un video di YouTube: il browser ne passa una da 336 pixel. None se non e' YouTube o non c'e'."""
    import re
    m = re.match(r"https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})(?![\w-])", url or "")
    for n in ("maxresdefault", "sddefault") if m else ():
        d = leggi_url(f"https://i.ytimg.com/vi/{m[1]}/{n}.jpg")
        if d and len(d) > 2000:
            return d
    return None


def accento(im):
    """Colore d'accento leggibile su fondo scuro: la tinta satura più diffusa della copertina."""
    piccola = im.convert("RGB").resize((40, 40))
    secchi = {}
    px = piccola.tobytes()
    for r, g, b in zip(px[0::3], px[1::3], px[2::3]):
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.25 or v < 0.25:
            continue
        k = int(h * 24)
        peso = s * v
        tot = secchi.setdefault(k, [0.0, 0.0, 0.0, 0.0])
        tot[0] += peso
        tot[1] += h * peso
        tot[2] += s * peso
        tot[3] += v * peso
    if not secchi:
        return 0xC7D2FE  # copertina grigia: un accento neutro chiaro
    p, h, s, _ = max(secchi.values(), key=lambda t: t[0])
    h, s = h / p, s / p
    r, g, b = colorsys.hsv_to_rgb(h, max(0.40, min(0.70, s)), 0.95)
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


# Arch e Debian (fonts-noto-color-emoji, fonts-dejavu-core) li mettono in posti diversi
EMOJI_FONT = ["/usr/share/fonts/noto/NotoColorEmoji.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", "C:/Windows/Fonts/seguiemj.ttf"]
SIMBOLI_FONT = ["/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/seguisym.ttf"]


def emoji(c, lato):
    """Un'emoji (o un simbolo che i font del box non hanno) a colori, alta lato pixel, ARGB8888; None se non c'e'."""
    from PIL import ImageFont
    for font, dim, colore in [(p, 109, True) for p in EMOJI_FONT] + [(p, 96, False) for p in SIMBOLI_FONT]:
        try:
            f = ImageFont.truetype(font, dim)
        except OSError:
            continue
        im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((10, 10), c, font=f, embedded_color=colore, fill=None if colore else (255, 255, 255, 255))
        b = im.getbbox()
        if not b:
            continue
        im = im.crop(b)
        w = max(1, round(im.width * lato / max(im.height, 1)))
        return im.resize((min(w, lato * 2), lato), Image.LANCZOS)
    return None


def x8888(rgb):
    """RGB (numpy h,w,3) nel formato dello schermo del box (XRGB8888: in memoria B, G, R, 255): si copia senza convertire."""
    import numpy as np
    c = np.clip(rgb, 0, 255).astype(np.uint8)
    return np.dstack([c[..., 2], c[..., 1], c[..., 0], np.full(c.shape[:2], 255, np.uint8)])


def a565(rgb):
    """RGB (numpy h,w,3) in RGB565 con retino 8x8: senza, le sfumature scure farebbero le strisce."""
    import numpy as np
    m = np.array([[0]])
    for _ in range(3):
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    h, w, _ = rgb.shape
    r = (np.tile(m, (h // 8 + 1, w // 8 + 1))[:h, :w] / 64.0 - 0.5)[..., None]
    x = np.clip(rgb.astype(np.float32) + r * np.array([8, 4, 8]), 0, 255).astype(np.uint16)
    return ((x[..., 0] >> 3) << 11 | (x[..., 1] >> 2) << 5 | x[..., 2] >> 3).astype("<u2")


def senza_bande(im, soglia=14):
    """Toglie le bande nere sopra e sotto (miniature 4:3 di YouTube), al massimo un terzo per lato."""
    import numpy as np
    r = np.asarray(im.convert("L")).mean(axis=1)
    n, su, giu = len(r), 0, 0
    while su < n // 3 and r[su] < soglia:
        su += 1
    while giu < n // 3 and r[n - 1 - giu] < soglia:
        giu += 1
    return im.crop((0, su, im.width, n - giu)) if su + giu and n - su - giu >= n // 2 else im


def copertina(dati, gioco=False):
    """Dai byte di un'immagine: (arte ARTE x ARTE che sfuma verso destra, sfondo sfocato dello schermo, accento, vetri).
    Per un gioco o un video l'arte e' larga quanto lo schermo.
    Le due immagini sono (larghezza, altezza, formato, pixel): "M" = RGB565 + alfa, "5" = RGB565."""
    import numpy as np
    im = senza_bande(Image.open(io.BytesIO(dati)).convert("RGB"))
    lato = min(im.size)
    q = im.crop(((im.width - lato) // 2, (im.height - lato) // 2, (im.width + lato) // 2, (im.height + lato) // 2))

    larga16 = not gioco and im.width / im.height > 1.5          # miniatura di un video: intera, larga quanto lo schermo
    if larga16:
        q = im
    if gioco:
        r = min(im.width / GIOCO_W, im.height / ARTE)
        w, h = GIOCO_W * r, ARTE * r
        q = im.crop((round((im.width - w) / 2), round((im.height - h) / 2), round((im.width + w) / 2), round((im.height + h) / 2)))
    acc = accento(q)
    # le copertine chiare si abbassano: sopra ci va testo bianco
    media = float(np.asarray(q.convert("L").resize((32, 32))).mean())
    if media > 105:
        q = q.point(lambda v: int(v * 105 / media))

    # l'arte parte dal bordo sinistro, passa sotto la dock e svanisce a destra; il testo le passa sopra
    larga = GIOCO_W if gioco or larga16 else ARTE
    alta = min(ARTE, round(GIOCO_W * im.height / im.width)) if larga16 else ARTE
    x, y = np.linspace(0, 1, larga), np.arange(alta)
    arte = np.asarray(q.resize((larga, alta), Image.LANCZOS)).astype(np.float32)
    # vignettatura in alto: li' ci sono sorgente, volume e uscita, e con le copertine chiare sparivano
    arte *= np.interp(y, [0, 40, 130], [0.30, 0.42, 1])[:, None, None]
    if gioco:       # piena fino al bordo destro, appena piu' scura in basso dove stanno titolo e riquadri
        alfa = np.full(larga, 0.70)[None, :] * np.interp(y / ARTE, [0, 0.25, 0.5, 1], [1, 1, 0.72, 0.72])[:, None]
    elif larga16:   # finisce prima del fondo: dove sta il titolo si attenua, le miniature hanno spesso scritte loro
        alfa = np.full(larga, 0.80)[None, :] * np.interp(y / alta, [0, 0.30, 0.52, 0.8, 1], [1, 1, 0.30, 0.16, 0])[:, None]
    else:
        # entra sfumando accanto alla dock (non si vede dove comincia), piena al centro, svanisce a destra
        alfa = np.tile(np.interp(x, [0, 0.55, 0.82, 1], [0.82, 0.80, 0.30, 0]), (alta, 1))
    # anche dove l'arte e' trasparente la fascia in alto resta scura
    alfa = np.maximum(alfa, np.interp(y, [0, 40, 130], [0.75, 0.70, 0])[:, None] * (1 if larga == GIOCO_W else np.interp(x, [0, 0.8, 1], [1, 1, 0])[None, :]))
    if larga == ARTE:      # accanto alla dock: entra sfumando, fascia in alto compresa, senza bordo che si veda
        alfa = alfa * np.interp(x, [0, 0.10, 0.32], [0, 0.35, 1])[None, :]

    # dietro: la copertina sfocata a tutto schermo (a bassa risoluzione: veloce e morbida), scurita quanto basta per il testo
    p = q.resize((128, 128), Image.BILINEAR).crop((0, 26, 128, 101)).filter(ImageFilter.GaussianBlur(7))
    sf = np.asarray(p.resize((SFONDO_W, SFONDO_H), Image.BICUBIC)).astype(np.float32)
    sf = np.array(BASE_SFONDO) * 0.30 + sf * 0.70
    sf *= np.interp(np.arange(SFONDO_H), [0, 40, 130], [0.55, 0.65, 1])[:, None, None]   # in alto: sorgente e volume

    # vetro: cio' che si vede sotto dock e riquadri, sfocato davvero e appena tinto
    sotto = sf.copy()
    k = alfa[..., None]
    ax = 0 if larga == GIOCO_W else ARTE_X
    sotto[:alta, ax:ax + larga] = sotto[:alta, ax:ax + larga] * (1 - k) + arte * k
    vp = Image.fromarray(np.clip(sotto, 0, 255).astype(np.uint8)).resize((256, 150), Image.BOX).filter(ImageFilter.GaussianBlur(5))
    v = np.asarray(vp.resize((SFONDO_W, SFONDO_H), Image.BICUBIC)).astype(np.float32)
    # la dock e' piu' scura: ha icone piccole e grigie
    tinto = lambda n, z: z * (0.52 if n in "vp" else 0.76) + np.array(TINTA_VETRO) * (0.40 if n in "vp" else 0.24)   # dock e pagine piu' scure: tanto testo
    # niente vetro a schermo intero ("p", 1,2 MB) per le copertine: sopra a Casa e Audio le finestre sono piene
    tinto_c = lambda n, z: z * (0.70 if n == "v" else 0.76) + np.array(TINTA_VETRO) * (0.22 if n == "v" else 0.24)   # la dock lascia passare lo sfondo
    vetri = {n: (w, h, "5", a565(tinto_c(n, v[y0:y0 + h, x0:x0 + w])).tobytes()) for n, (x0, y0, w, h) in VETRI.items() if n != "p"}
    # ...ma le finestre sopra (chiamata, conferme, uscite) un vetro lo vogliono: a 1/4 (77 KB), il box lo ingrandisce; e' gia' sfocato
    vetri["o"] = (256, 150, "5", a565(tinto("p", np.asarray(vp).astype(np.float32))).tobytes())
    arte = (larga, alta, "M", a565(arte).tobytes() + (alfa * 255).astype(np.uint8).tobytes())
    return arte, (SFONDO_W, SFONDO_H, "5", a565(sf).tobytes()), acc, vetri


def sfondo_casa(dati):
    """Lo sfondo scelto nella pagina dell'hub, a schermo fermo: nitido, scurito quanto basta per il testo bianco,
    col suo accento e il vetro di dock e riquadri. Torna (sfondo, accento, vetri) come copertina()."""
    import numpy as np
    im = Image.open(io.BytesIO(dati)).convert("RGB")
    r = max(SFONDO_W / im.width, SFONDO_H / im.height)
    im = im.resize((max(SFONDO_W, round(im.width * r)), max(SFONDO_H, round(im.height * r))), Image.LANCZOS)
    x0, y0 = (im.width - SFONDO_W) // 2, (im.height - SFONDO_H) // 2
    im = im.crop((x0, y0, x0 + SFONDO_W, y0 + SFONDO_H))
    acc = accento(im)
    sf = np.asarray(im).astype(np.float32)
    sf *= min(1.0, 90 / max(float(sf.mean()), 1.0))                                 # le immagini chiare si abbassano
    sf *= np.interp(np.arange(SFONDO_H), [0, 40, 130], [0.45, 0.6, 1])[:, None, None]   # in alto: volume e sorgente
    v = Image.fromarray(np.clip(sf, 0, 255).astype(np.uint8)).resize((256, 150), Image.BOX).filter(ImageFilter.GaussianBlur(5))
    v = np.asarray(v.resize((SFONDO_W, SFONDO_H), Image.BICUBIC)).astype(np.float32)
    tinto = lambda n, z: z * (0.52 if n in "vp" else 0.76) + np.array(TINTA_VETRO) * (0.40 if n in "vp" else 0.24)   # dock e pagine piu' scure: tanto testo
    # sfondo e vetro di pagina a schermo intero si disegnano a ogni fotogramma mentre si scorre: nel formato dello schermo
    fmt = lambda n, z: (z.shape[1], z.shape[0], "X", x8888(z).tobytes()) if n == "p" else (z.shape[1], z.shape[0], "5", a565(z).tobytes())
    vetri = {n: fmt(n, tinto(n, v[y:y + h, x:x + w])) for n, (x, y, w, h) in VETRI.items()}
    return (SFONDO_W, SFONDO_H, "X", x8888(sf).tobytes()), acc, vetri


def logo(dati, lato=36):
    """Un logo (webp/png) in un quadrato lato x lato, trasparenza conservata."""
    im = Image.open(io.BytesIO(dati)).convert("RGBA")
    im.thumbnail((lato, lato), Image.LANCZOS)
    tela = Image.new("RGBA", (lato, lato), (0, 0, 0, 0))
    tela.paste(im, ((lato - im.width) // 2, (lato - im.height) // 2), im)
    return tela


def marchio(dati, lato=40):
    """Un logo in un colore solo, come le icone del deck: le parti scure (contorni neri) diventano vuote, il resto pieno."""
    im = Image.open(io.BytesIO(dati)).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))
    r, g, b, a = im.split()
    pieno = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: max(0, min(255, (v - 50) * 3)))
    solo = Image.new("RGBA", im.size, (203, 213, 225, 0))
    solo.putalpha(ImageChops.multiply(a, pieno))
    solo.thumbnail((lato, lato), Image.LANCZOS)
    tela = Image.new("RGBA", (lato, lato), (203, 213, 225, 0))
    tela.paste(solo, ((lato - solo.width) // 2, (lato - solo.height) // 2))
    return tela


def tondo(dati, lato):
    """Avatar rotondo."""
    im = Image.open(io.BytesIO(dati)).convert("RGBA").resize((lato, lato), Image.LANCZOS)
    m = Image.new("L", (lato * 4, lato * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, lato * 4 - 1, lato * 4 - 1), fill=255)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m.resize((lato, lato), Image.LANCZOS)))
    return im


# ---------------------------------------------------------------- applicazioni dal desktop
CARTELLE_DESKTOP = [Path.home() / ".local/share/applications", Path("/usr/share/applications"),
                    Path("/var/lib/flatpak/exports/share/applications"),
                    Path.home() / ".local/share/flatpak/exports/share/applications"]
CARTELLE_ICONE = [Path.home() / ".local/share/icons", Path("/usr/share/icons"),
                  Path("/var/lib/flatpak/exports/share/icons"), Path.home() / ".local/share/flatpak/exports/share/icons"]


def trova_desktop(nome):
    for c in CARTELLE_DESKTOP:      # "org.telegram.desktop" è già il nome del file senza estensione
        if (c / (nome + ".desktop")).exists():
            return c / (nome + ".desktop")
    nome = nome[:-8] if nome.endswith(".desktop") else nome
    for c in CARTELLE_DESKTOP:
        p = c / (nome + ".desktop")
        if p.exists():
            return p
    # nomi corti come "zen" (zen-browser) o "parsec" (com.parsecgaming.parsec), mai un "contiene" generico
    candidati = [p for c in CARTELLE_DESKTOP for p in c.glob("*.desktop")
                 if p.stem.endswith("." + nome) or p.stem.startswith((nome + "-", nome + "_"))]
    return min(candidati, key=lambda p: len(p.stem)) if candidati else None


def leggi_desktop(p):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read(p, encoding="utf-8")
        e = cp["Desktop Entry"]
    except Exception:
        return None
    eseguibile = (e.get("Exec", "").split() or [""])[0]
    if eseguibile in ("env", "flatpak", "/usr/bin/flatpak") or "=" in eseguibile:
        processo = e.get("StartupWMClass", "") or p.stem.split(".")[-1]
    else:
        processo = os.path.basename(eseguibile)
    return {"id": p.stem, "nome": e.get("Name[it]") or e.get("Name", p.stem), "icona": e.get("Icon", ""),
            "processo": processo, "desktop": str(p)}


def png_icona(nome, lato=48):
    """PNG dell'icona del tema (la misura più vicina), svg convertito con rsvg-convert. Byte o None."""
    if not nome:
        return None
    if nome.startswith("/") and Path(nome).exists():
        p = Path(nome)
    else:
        candidati = []
        for c in CARTELLE_ICONE:
            for est in ("png", "svg"):
                candidati += glob.glob(f"{c}/*/*/apps/{nome}.{est}")
        candidati += glob.glob(f"/usr/share/pixmaps/{nome}.png") + glob.glob(f"/usr/share/pixmaps/{nome}.svg")
        if not candidati:
            return None

        def misura(x):
            for parte in x.split("/"):
                if "x" in parte and parte.split("x")[0].isdigit():
                    return abs(int(parte.split("x")[0]) - lato * 2)
            return 0 if x.endswith(".svg") else 999
        p = Path(min(candidati, key=misura))
    if p.suffix == ".svg":
        try:
            return subprocess.run(["rsvg-convert", "-w", str(lato * 2), "-h", str(lato * 2), str(p)],
                                  capture_output=True, timeout=5).stdout or None
        except Exception:
            return None
    try:
        return p.read_bytes()
    except Exception:
        return None


if __name__ == "__main__":
    # verifica veloce: accento di un rosso pieno, sfondo e copertina della misura giusta
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), (200, 20, 30)).save(buf, "PNG")
    arte, sf, a, vetri = copertina(buf.getvalue())
    assert len(arte[3]) == ARTE * ARTE * 3 and len(sf[3]) == SFONDO_W * SFONDO_H * 2
    assert (a >> 16) > 200 and (a & 0xFF) < 120, hex(a)
    for misura in ((1920, 1080), (1920, 620), (600, 900)):
        b2 = io.BytesIO()
        Image.new("RGB", misura, (200, 20, 30)).save(b2, "PNG")
        assert len(copertina(b2.getvalue(), True)[0][3]) == GIOCO_W * ARTE * 3
    b2 = io.BytesIO()
    Image.new("RGB", (1280, 720), (200, 20, 30)).save(b2, "PNG")
    assert all(len(v[3]) == v[0] * v[1] * 2 for v in vetri.values())
    assert copertina(b2.getvalue())[0][:2] == (GIOCO_W, 576)                      # 16:9 intero
    b2 = io.BytesIO()
    lg = Image.new("RGBA", (100, 50), (0, 0, 0, 255))
    lg.paste((200, 20, 40, 255), (50, 0, 100, 50))
    lg.save(b2, "PNG")
    m = marchio(b2.getvalue())
    assert m.getpixel((35, 20)) == (203, 213, 225, 255) and m.getpixel((5, 20))[3] == 0          # rosso pieno, nero vuoto
    nero = Image.new("RGB", (400, 300), (0, 0, 0))
    nero.paste((90, 90, 90), (0, 40, 400, 260))
    assert senza_bande(nero).size == (400, 220)
    print("ok", hex(a))
