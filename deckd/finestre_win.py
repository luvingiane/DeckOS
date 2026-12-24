"""Le finestre su Windows, con la stessa interfaccia di finestre.py (KWin): elenco, gesti, menu, "Guarda sul deck" e tocchi.
Tutto come utente: Win32 per le finestre, Windows.Graphics.Capture per l'immagine, SendInput per i tocchi.
Limite di Windows: le finestre dei programmi avviati come amministratore si vedono ma non si comandano."""
import asyncio
import ctypes
import re
import threading
import time
from ctypes import wintypes as W

import finestre

u32, dwm, k32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.windll.dwmapi, ctypes.windll.kernel32
u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # coordinate vere su ogni monitor
for f in ("GetWindow", "GetMenu", "GetSubMenu", "MonitorFromWindow", "GetForegroundWindow"):
    getattr(u32, f).restype = ctypes.c_void_p
u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.GetWindowLongPtrW.argtypes = (W.HWND, ctypes.c_int)
u32.PostMessageW.argtypes = (W.HWND, W.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
u32.SetWindowPos.argtypes = (W.HWND, W.HWND, *[ctypes.c_int] * 4, W.UINT)
u32.GetSubMenu.argtypes = (W.HMENU, ctypes.c_int)
u32.GetMenuItemID.argtypes = (W.HMENU, ctypes.c_int)
u32.GetMenuItemID.restype = W.UINT
u32.GetMenuItemCount.argtypes = (W.HMENU,)
u32.GetMenuState.argtypes = u32.GetMenuStringW.argtypes = None
u32.GetMenuState.argtypes = (W.HMENU, W.UINT, W.UINT)
u32.GetMenuState.restype = W.UINT
u32.GetMenuStringW.argtypes = (W.HMENU, W.UINT, W.LPWSTR, ctypes.c_int, W.UINT)
ENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
ENUM_MON = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)
PIP = re.compile(r"^(picture.in.picture|immagine (nell'|in )immagine)$", re.I)
WM_CLOSE, WM_COMMAND, STILE, STILE_EX = 0x10, 0x111, -16, -20
GESTI = ("attiva", "mostra", "chiudi", "riduci", "ingrandisci", "sinistra", "destra", "schermo")
ADMIN = "Windows non lo permette: il programma gira come amministratore"


class MonitorInfo(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("tutto", W.RECT), ("lavoro", W.RECT), ("flag", W.DWORD), ("nome", W.WCHAR * 32)]


class Tasto(ctypes.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flag", W.DWORD), ("t", W.DWORD), ("extra", ctypes.c_size_t)]


class Mouse(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("dati", W.DWORD), ("flag", W.DWORD), ("t", W.DWORD), ("extra", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("k", Tasto), ("m", Mouse)]


class Input(ctypes.Structure):
    _fields_ = [("tipo", W.DWORD), ("u", _U)]


def _manda(*eventi):
    v = (Input * len(eventi))(*eventi)
    return u32.SendInput(len(eventi), v, ctypes.sizeof(Input)) == len(eventi)


def hwnd(wid):
    """Gli id hanno la forma di quelli di KWin ({uuid}): protocollo e controlli sono gli stessi sui due sistemi."""
    m = re.fullmatch(r"\{00000000-0000-0000-0000-([0-9a-f]{12})\}", wid)
    return int(m[1], 16) if m else 0


def _testo(h):
    b = ctypes.create_unicode_buffer(300)
    u32.GetWindowTextW(W.HWND(h), b, 300)
    return b.value


def _rett(h):
    r = W.RECT()
    u32.GetWindowRect(W.HWND(h), ctypes.byref(r))
    return r


def _cornice(h):
    """Il rettangolo che si vede: GetWindowRect comprende i bordi invisibili per il ridimensionamento."""
    r = W.RECT()
    if dwm.DwmGetWindowAttribute(W.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r)):
        r = _rett(h)
    return r


def _monitor(h):
    i = MonitorInfo(cb=ctypes.sizeof(MonitorInfo))
    u32.GetMonitorInfoW(W.HMONITOR(h), ctypes.byref(i))
    return i


def _monitori():
    r = []
    u32.EnumDisplayMonitors(None, None, ENUM_MON(lambda m, *_: r.append(m) or True), 0)
    return r


def _davanti():
    return u32.GetForegroundWindow() or 0


class Finestre(finestre.Finestre):
    def __init__(self, cambiato=lambda: None, app_di=lambda h, pid: ("", "")):
        """app_di(hwnd, pid) -> (id dell'app, nome del programma)."""
        self.elenco, self.schermi, self.cambiato, self.viste, self.app_di = [], 1, cambiato, {}, app_di
        threading.Thread(target=self._gira, daemon=True).start()

    def _gira(self):
        while True:
            try:
                nuovo = self.leggi()
                senza = lambda l: [{**w, "geo": 0} for w in l]          # le finestre che si spostano non cambiano niente sul box
                cambia = senza(nuovo) != senza(self.elenco)
                self.elenco, self.schermi = nuovo, u32.GetSystemMetrics(80)
                if cambia:
                    self.cambiato()
            except Exception as e:
                print("finestre:", repr(e), flush=True)
            time.sleep(0.5)

    def leggi(self):
        trovate, davanti = [], _davanti()

        def una(h, _):
            if not u32.IsWindowVisible(W.HWND(h)):
                return True
            t = _testo(h)
            ex = u32.GetWindowLongPtrW(h, STILE_EX)
            velata = W.DWORD()
            dwm.DwmGetWindowAttribute(W.HWND(h), 14, ctypes.byref(velata), 4)        # app dello Store sospese, altri desktop
            if not t or PIP.match(t) or velata.value or ex & 0x80 or u32.GetWindow(W.HWND(h), 4) and not ex & 0x40000:      # il PiP su Windows e' spento apposta
                return True
            classe = ctypes.create_unicode_buffer(80)
            u32.GetClassNameW(W.HWND(h), classe, 80)
            if classe.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
                return True
            pid = W.DWORD()
            u32.GetWindowThreadProcessId(W.HWND(h), ctypes.byref(pid))
            app, prog = self.app_di(h, pid.value)
            r, ridotta = _cornice(h), bool(u32.IsIconic(W.HWND(h)))
            trovate.append({"id": "{00000000-0000-0000-0000-%012x}" % h, "app": app, "classe": prog, "pid": pid.value, "titolo": t, "attiva": h == davanti,
                            "pip": False, "ridotta": ridotta, "schermo": str(u32.MonitorFromWindow(W.HWND(h), 2)),
                            "geo": [r.left, r.top, r.right - r.left, r.bottom - r.top]})
            return True
        u32.EnumWindows(ENUM(una), 0)
        for w in trovate:
            self.viste.setdefault(w["id"], len(self.viste))
        return sorted(trovate, key=lambda w: self.viste[w["id"]])

    # ---------------------------------------------------------------- gesti
    def _porta(self, h):
        """In primo piano. Windows lo concede a chi ha appena ricevuto un input: basta un tasto che non esiste."""
        if u32.IsIconic(W.HWND(h)):
            u32.ShowWindowAsync(W.HWND(h), 9)
        for _ in range(3):
            _manda(Input(1, _U(k=Tasto(0xFF, 0, 0, 0, 0))), Input(1, _U(k=Tasto(0xFF, 0, 2, 0, 0))))
            u32.SetForegroundWindow(W.HWND(h))
            time.sleep(0.08)
            if _davanti() == h:
                return True
        return False

    def _metti(self, h, x, y, w, a):
        """x, y, w, a: il rettangolo che si deve vedere; i bordi invisibili si aggiungono qui."""
        if u32.IsZoomed(W.HWND(h)) or u32.IsIconic(W.HWND(h)):
            u32.ShowWindow(W.HWND(h), 9)
        f, r = _cornice(h), _rett(h)
        return bool(u32.SetWindowPos(h, None, x - (f.left - r.left), y - (f.top - r.top), w + (f.left - r.left) + (r.right - f.right),
                                     a + (f.top - r.top) + (r.bottom - f.bottom), 0x0014))       # senza attivarla ne' cambiare l'ordine

    def agisci(self, wid, cosa):
        h = hwnd(wid)
        if not h or cosa not in GESTI:
            return "Finestra non valida"
        if not u32.IsWindow(W.HWND(h)):
            return "La finestra non c'è più"
        if cosa == "chiudi":
            return None if u32.PostMessageW(h, WM_CLOSE, 0, 0) else ADMIN
        if cosa in ("riduci", "mostra"):
            u32.ShowWindowAsync(W.HWND(h), 6 if cosa == "riduci" else 4)
            return None
        if cosa == "schermo":
            m, qui = _monitori(), u32.MonitorFromWindow(W.HWND(h), 2)
            a, b = _monitor(qui).lavoro, _monitor(m[(m.index(qui) + 1) % len(m)]).lavoro
            piena, f = u32.IsZoomed(W.HWND(h)), _cornice(h)
            w, alt = min(f.right - f.left, b.right - b.left), min(f.bottom - f.top, b.bottom - b.top)
            ok = self._metti(h, max(b.left, min(b.left + f.left - a.left, b.right - w)), max(b.top, min(b.top + f.top - a.top, b.bottom - alt)), w, alt)
            if piena:
                u32.ShowWindowAsync(W.HWND(h), 3)
            return None if ok else ADMIN
        if not self._porta(h):
            return "Windows non porta la finestra in primo piano"
        if cosa == "ingrandisci":
            u32.ShowWindowAsync(W.HWND(h), 3)
        elif cosa in ("sinistra", "destra"):
            a = _monitor(u32.MonitorFromWindow(W.HWND(h), 2)).lavoro
            meta = (a.right - a.left) // 2
            return None if self._metti(h, a.left + (meta if cosa == "destra" else 0), a.top, meta, a.bottom - a.top) else ADMIN

    def adatta(self, wid):
        """Come su KWin: proporzioni del box, al centro del suo schermo. Solo finestre ridimensionabili (i giochi a tutto schermo no)."""
        h = hwnd(wid)
        if not h or not u32.GetWindowLongPtrW(h, STILE) & 0x40000:
            return None
        a, f, piena = _monitor(u32.MonitorFromWindow(W.HWND(h), 2)).lavoro, _cornice(h), bool(u32.IsZoomed(W.HWND(h)))
        aw, ah = a.right - a.left, a.bottom - a.top
        w = min(1280, aw)
        alt = round(w * 600 / 1024)
        if alt > ah:
            w, alt = round(ah * 1024 / 600), ah
        self._metti(h, a.left + (aw - w) // 2, a.top + (ah - alt) // 2, w, alt)
        return [f.left, f.top, f.right - f.left, f.bottom - f.top, piena]

    def rimetti(self, wid, g):
        h = hwnd(wid)
        if h and g and len(g) == 5 and u32.IsWindow(W.HWND(h)):
            u32.ShowWindowAsync(W.HWND(h), 3) if g[4] else self._metti(h, *g[:4])

    # ---------------------------------------------------------------- tocchi
    def tocco(self, wid, x, y, fase):
        """fase 0 giu', 1 muove, 2 su. Si clicca solo se la finestra guardata e' davvero quella davanti."""
        h = hwnd(wid)
        if fase == 0 and _davanti() != h and not self._porta(h):
            return "Windows non porta la finestra in primo piano"
        u32.SetCursorPos(round(x), round(y))
        if fase != 1 and not _manda(Input(0, _U(m=Mouse(0, 0, 0, 4 if fase else 2, 0, 0)))):
            return ADMIN

    # ---------------------------------------------------------------- menu classici (Win32)
    def menu(self, pid):
        """Come il menu globale di Plasma, per i programmi con un menu classico; gli altri (Chromium, app dello Store) non lo mostrano."""
        def voci(m, sezione, prof=0):
            for i in range(max(0, u32.GetMenuItemCount(m))):
                b = ctypes.create_unicode_buffer(200)
                u32.GetMenuStringW(m, i, b, 200, 0x400)
                t, sotto = b.value.split("\t")[0].replace("&&", "\0").replace("&", "").replace("\0", "&"), u32.GetSubMenu(m, i)
                if not t:
                    continue
                if sotto and prof < 3:
                    yield from voci(sotto, f"{sezione} › {t}" if sezione else t, prof + 1)
                elif not sotto:
                    s = u32.GetMenuState(m, i, 0x400)
                    yield u32.GetMenuItemID(m, i), t, not s & 3, 1 if s & 8 else -1, sezione
        for w in self.elenco:
            m = u32.GetMenu(W.HWND(hwnd(w["id"]))) if w["pid"] == pid else None
            r = []
            for i in range(max(0, u32.GetMenuItemCount(m))) if m else []:
                b = ctypes.create_unicode_buffer(100)
                u32.GetMenuStringW(m, i, b, 100, 0x400)
                if b.value and (s := u32.GetSubMenu(m, i)):
                    r.append((b.value.replace("&", ""), list(voci(s, ""))))
            if r:
                return hwnd(w["id"]), r
        return None, []

    def premi(self, dove, voce):
        return None if u32.PostMessageW(dove, WM_COMMAND, int(voce) & 0xFFFF, 0) else ADMIN


# -------------------------------------------------------------------- "Guarda sul deck"
class Cattura:
    """I fotogrammi di una finestra, gia' JPEG alla misura del box: la stessa interfaccia di app_web.Sessione."""

    def __init__(self, wid, misura, log=print):
        self.h, self.misura, self.log = hwnd(wid), misura, log
        self.ultimo, self.n, self.avvisi, self.vista, self.accesa = None, 0, [], 0, True
        threading.Thread(target=self._gira, daemon=True).start()

    def viva(self):
        return self.accesa

    def chiudi(self):
        self.accesa = False

    def _gira(self):
        try:
            asyncio.run(self._cattura())
        except Exception as e:
            self.log("cattura:", repr(e))
        self.accesa = False
        for ciclo, ev in list(self.avvisi):
            ciclo.call_soon_threadsafe(ev.set)

    async def _cattura(self):
        import app_web
        from PIL import Image
        from winsdk.windows.ai.machinelearning import LearningModelDevice, LearningModelDeviceKind   # la via senza codice nativo a un device Direct3D
        from winsdk.windows.graphics.capture import Direct3D11CaptureFramePool
        from winsdk.windows.graphics.capture.interop import create_for_window
        from winsdk.windows.graphics.directx import DirectXPixelFormat
        from winsdk.windows.graphics.imaging import BitmapBufferAccessMode, SoftwareBitmap
        dev = LearningModelDevice(LearningModelDeviceKind.DIRECT_X_HIGH_PERFORMANCE).direct3_d11_device
        cosa, formato = create_for_window(self.h), DirectXPixelFormat.B8_G8_R8_A8_UINT_NORMALIZED
        misura = cosa.size
        pool = Direct3D11CaptureFramePool.create_free_threaded(dev, formato, 2, misura)
        s = pool.create_capture_session(cosa)
        for nome in ("is_border_required", "is_cursor_capture_enabled"):
            try:
                setattr(s, nome, False)              # niente bordo giallo; su un Windows piu' vecchio resta
            except Exception:
                pass
        s.start_capture()
        try:
            while self.accesa and u32.IsWindow(W.HWND(self.h)) and not u32.IsIconic(W.HWND(self.h)):
                f = pool.try_get_next_frame()
                if f is None:
                    await asyncio.sleep(0.005)
                    continue
                t, c = time.monotonic(), f.content_size
                b = await SoftwareBitmap.create_copy_from_surface_async(f.surface)
                f.close()
                # winsdk non restituisce i fotogrammi chiusi: senza rifare il pool ne arrivano 2 e basta
                pool.recreate(dev, formato, 2, c)
                if (c.width, c.height) != (misura.width, misura.height):        # finestra ridimensionata: questo e' tagliato
                    misura = c
                    continue
                with b.lock_buffer(BitmapBufferAccessMode.READ) as buf, buf.create_reference() as r:
                    passo = buf.get_plane_description(0).stride
                    im = Image.frombytes("RGB", (b.pixel_width, b.pixel_height), bytes(memoryview(r)), "raw", "BGRX", passo, 1)
                self.ultimo = app_web.jpeg_box(im, self.misura)
                self.n += 1
                for ciclo, ev in list(self.avvisi):
                    ciclo.call_soon_threadsafe(ev.set)
                await asyncio.sleep(max(0, 1 / 30 - (time.monotonic() - t)))
        finally:
            s.close()
            pool.close()


if __name__ == "__main__":
    assert hwnd("{00000000-0000-0000-0000-0000000a0b0c}") == 0xA0B0C and not hwnd("{x}") and not hwnd("web:x")
    f = Finestre()
    time.sleep(0.8)
    assert f.agisci("{x}", "attiva") == "Finestra non valida" and f.agisci(f.elenco[0]["id"], "balla") == "Finestra non valida"
    for w in f.elenco:
        print(ascii((w["titolo"][:40], w["pid"], w["geo"], w["attiva"], w["ridotta"], [(t, len(v)) for t, v in f.menu(w["pid"])[1]])))
    c = Cattura(next(w for w in f.elenco if not w["ridotta"])["id"], (1024, 576))
    time.sleep(2)
    assert c.n and c.ultimo[:2] == b"\xff\xd8", "nessun fotogramma"
    print("ok,", c.n, "fotogrammi,", len(c.ultimo), "byte")
