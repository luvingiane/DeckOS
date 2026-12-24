"""Windows on Windows, with the same interface as windows.py (KWin): list, gestures, menus, "Watch on the deck" and touches.
All as the user: Win32 for the windows, Windows.Graphics.Capture for the image, SendInput for the touches.
A Windows limit: windows of programs started as administrator are seen but cannot be controlled."""
import asyncio
import ctypes
import re
import threading
import time
from ctypes import wintypes as W

import windows

u32, dwm, k32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.windll.dwmapi, ctypes.windll.kernel32
u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # real coordinates on every monitor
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
PIP = re.compile(r"^(picture.in.picture|immagine (nell'|in )immagine)$", re.I)     # the browsers' window titles, Italian included
WM_CLOSE, WM_COMMAND, STYLE, STYLE_EX = 0x10, 0x111, -16, -20
GESTURES = ("active", "show", "close", "minimize", "maximize", "left", "right", "screen")
ADMIN = "Windows does not allow it: the program runs as administrator"


class MonitorInfo(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("all", W.RECT), ("job", W.RECT), ("flag", W.DWORD), ("name", W.WCHAR * 32)]


class Button(ctypes.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flag", W.DWORD), ("t", W.DWORD), ("extra", ctypes.c_size_t)]


class Mouse(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("data", W.DWORD), ("flag", W.DWORD), ("t", W.DWORD), ("extra", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("k", Button), ("m", Mouse)]


class Input(ctypes.Structure):
    _fields_ = [("kind", W.DWORD), ("u", _U)]


def _send(*events):
    v = (Input * len(events))(*events)
    return u32.SendInput(len(events), v, ctypes.sizeof(Input)) == len(events)


def hwnd(wid):
    """Ids look like KWin's ({uuid}): protocol and checks are the same on both systems."""
    m = re.fullmatch(r"\{00000000-0000-0000-0000-([0-9a-f]{12})\}", wid)
    return int(m[1], 16) if m else 0


def _text(h):
    b = ctypes.create_unicode_buffer(300)
    u32.GetWindowTextW(W.HWND(h), b, 300)
    return b.value


def _rect(h):
    r = W.RECT()
    u32.GetWindowRect(W.HWND(h), ctypes.byref(r))
    return r


def _frame(h):
    """The visible rectangle: GetWindowRect includes the invisible resize borders."""
    r = W.RECT()
    if dwm.DwmGetWindowAttribute(W.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r)):
        r = _rect(h)
    return r


def _monitor(h):
    i = MonitorInfo(cb=ctypes.sizeof(MonitorInfo))
    u32.GetMonitorInfoW(W.HMONITOR(h), ctypes.byref(i))
    return i


def _monitors():
    r = []
    u32.EnumDisplayMonitors(None, None, ENUM_MON(lambda m, *_: r.append(m) or True), 0)
    return r


def _front():
    return u32.GetForegroundWindow() or 0


class Windows(windows.Windows):
    def __init__(self, changed=lambda: None, app_di=lambda h, pid: ("", "")):
        """app_of(hwnd, pid) -> (app id, program name)."""
        self.listing, self.screens, self.changed, self.views, self.app_di = [], 1, changed, {}, app_di
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                new = self.read()
                senza = lambda l: [{**w, "geo": 0} for w in l]          # windows that move do not change anything on the box
                change = senza(new) != senza(self.listing)
                self.listing, self.screens = new, u32.GetSystemMetrics(80)
                if change:
                    self.changed()
            except Exception as e:
                print("windows:", repr(e), flush=True)
            time.sleep(0.5)

    def read(self):
        found, front = [], _front()

        def una(h, _):
            if not u32.IsWindowVisible(W.HWND(h)):
                return True
            t = _text(h)
            ex = u32.GetWindowLongPtrW(h, STYLE_EX)
            veiled = W.DWORD()
            dwm.DwmGetWindowAttribute(W.HWND(h), 14, ctypes.byref(veiled), 4)        # suspended Store apps, other desktops
            if not t or PIP.match(t) or veiled.value or ex & 0x80 or u32.GetWindow(W.HWND(h), 4) and not ex & 0x40000:      # the PiP on Windows is off on purpose
                return True
            class_ = ctypes.create_unicode_buffer(80)
            u32.GetClassNameW(W.HWND(h), class_, 80)
            if class_.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
                return True
            pid = W.DWORD()
            u32.GetWindowThreadProcessId(W.HWND(h), ctypes.byref(pid))
            app, prog = self.app_di(h, pid.value)
            r, minimized = _frame(h), bool(u32.IsIconic(W.HWND(h)))
            found.append({"id": "{00000000-0000-0000-0000-%012x}" % h, "app": app, "class": prog, "pid": pid.value, "title": t, "active": h == front,
                            "pip": False, "minimized": minimized, "screen": str(u32.MonitorFromWindow(W.HWND(h), 2)),
                            "geo": [r.left, r.top, r.right - r.left, r.bottom - r.top]})
            return True
        u32.EnumWindows(ENUM(una), 0)
        for w in found:
            self.views.setdefault(w["id"], len(self.views))
        return sorted(found, key=lambda w: self.views[w["id"]])

    # ---------------------------------------------------------------- gestures
    def _port(self, h):
        """In front. Windows grants it to whoever just received input: a key that does not exist is enough."""
        if u32.IsIconic(W.HWND(h)):
            u32.ShowWindowAsync(W.HWND(h), 9)
        for _ in range(3):
            _send(Input(1, _U(k=Button(0xFF, 0, 0, 0, 0))), Input(1, _U(k=Button(0xFF, 0, 2, 0, 0))))
            u32.SetForegroundWindow(W.HWND(h))
            time.sleep(0.08)
            if _front() == h:
                return True
        return False

    def _put(self, h, x, y, w, a):
        """x, y, w, a: the rectangle that must be visible; the invisible borders are added here."""
        if u32.IsZoomed(W.HWND(h)) or u32.IsIconic(W.HWND(h)):
            u32.ShowWindow(W.HWND(h), 9)
        f, r = _frame(h), _rect(h)
        return bool(u32.SetWindowPos(h, None, x - (f.left - r.left), y - (f.top - r.top), w + (f.left - r.left) + (r.right - f.right),
                                     a + (f.top - r.top) + (r.bottom - f.bottom), 0x0014))       # without activating it or changing the order

    def act(self, wid, what):
        h = hwnd(wid)
        if not h or what not in GESTURES:
            return "Invalid window"
        if not u32.IsWindow(W.HWND(h)):
            return "The window is gone"
        if what == "close":
            return None if u32.PostMessageW(h, WM_CLOSE, 0, 0) else ADMIN
        if what in ("minimize", "show"):
            u32.ShowWindowAsync(W.HWND(h), 6 if what == "minimize" else 4)
            return None
        if what == "screen":
            m, here = _monitors(), u32.MonitorFromWindow(W.HWND(h), 2)
            a, b = _monitor(here).job, _monitor(m[(m.index(here) + 1) % len(m)]).job
            full, f = u32.IsZoomed(W.HWND(h)), _frame(h)
            w, alt = min(f.right - f.left, b.right - b.left), min(f.bottom - f.top, b.bottom - b.top)
            ok = self._put(h, max(b.left, min(b.left + f.left - a.left, b.right - w)), max(b.top, min(b.top + f.top - a.top, b.bottom - alt)), w, alt)
            if full:
                u32.ShowWindowAsync(W.HWND(h), 3)
            return None if ok else ADMIN
        if not self._port(h):
            return "Windows does not bring the window to the front"
        if what == "maximize":
            u32.ShowWindowAsync(W.HWND(h), 3)
        elif what in ("left", "right"):
            a = _monitor(u32.MonitorFromWindow(W.HWND(h), 2)).job
            meta = (a.right - a.left) // 2
            return None if self._put(h, a.left + (meta if what == "right" else 0), a.top, meta, a.bottom - a.top) else ADMIN

    def fit(self, wid):
        """As on KWin: the box's proportions, in the center of its screen. Only resizable windows (not full-screen games)."""
        h = hwnd(wid)
        if not h or not u32.GetWindowLongPtrW(h, STYLE) & 0x40000:
            return None
        a, f, full = _monitor(u32.MonitorFromWindow(W.HWND(h), 2)).job, _frame(h), bool(u32.IsZoomed(W.HWND(h)))
        aw, ah = a.right - a.left, a.bottom - a.top
        w = min(1280, aw)
        alt = round(w * 600 / 1024)
        if alt > ah:
            w, alt = round(ah * 1024 / 600), ah
        self._put(h, a.left + (aw - w) // 2, a.top + (ah - alt) // 2, w, alt)
        return [f.left, f.top, f.right - f.left, f.bottom - f.top, full]

    def restore(self, wid, g):
        h = hwnd(wid)
        if h and g and len(g) == 5 and u32.IsWindow(W.HWND(h)):
            u32.ShowWindowAsync(W.HWND(h), 3) if g[4] else self._put(h, *g[:4])

    # ---------------------------------------------------------------- touches
    def touch(self, wid, x, y, phase):
        """phase 0 down, 1 move, 2 up. Clicks only if the watched window really is the one in front."""
        h = hwnd(wid)
        if phase == 0 and _front() != h and not self._port(h):
            return "Windows does not bring the window to the front"
        u32.SetCursorPos(round(x), round(y))
        if phase != 1 and not _send(Input(0, _U(m=Mouse(0, 0, 0, 4 if phase else 2, 0, 0)))):
            return ADMIN

    # ---------------------------------------------------------------- classic menus (Win32)
    def menu(self, pid):
        """Like Plasma's global menu, for programs with a classic menu; the others (Chromium, Store apps) do not show it."""
        def entries(m, section, prof=0):
            for i in range(max(0, u32.GetMenuItemCount(m))):
                b = ctypes.create_unicode_buffer(200)
                u32.GetMenuStringW(m, i, b, 200, 0x400)
                t, below = b.value.split("\t")[0].replace("&&", "\0").replace("&", "").replace("\0", "&"), u32.GetSubMenu(m, i)
                if not t:
                    continue
                if below and prof < 3:
                    yield from entries(below, f"{section} › {t}" if section else t, prof + 1)
                elif not below:
                    s = u32.GetMenuState(m, i, 0x400)
                    yield u32.GetMenuItemID(m, i), t, not s & 3, 1 if s & 8 else -1, section
        for w in self.listing:
            m = u32.GetMenu(W.HWND(hwnd(w["id"]))) if w["pid"] == pid else None
            r = []
            for i in range(max(0, u32.GetMenuItemCount(m))) if m else []:
                b = ctypes.create_unicode_buffer(100)
                u32.GetMenuStringW(m, i, b, 100, 0x400)
                if b.value and (s := u32.GetSubMenu(m, i)):
                    r.append((b.value.replace("&", ""), list(entries(s, ""))))
            if r:
                return hwnd(w["id"]), r
        return None, []

    def press(self, where, voice):
        return None if u32.PostMessageW(where, WM_COMMAND, int(voice) & 0xFFFF, 0) else ADMIN


# -------------------------------------------------------------------- "Watch on the deck"
class Capture:
    """A window's frames, already JPEG at the box's size: the same interface as app_web.Session."""

    def __init__(self, wid, size, log=print):
        self.h, self.size, self.log = hwnd(wid), size, log
        self.last, self.n, self.alerts, self.view, self.on = None, 0, [], 0, True
        threading.Thread(target=self._run, daemon=True).start()

    def alive(self):
        return self.on

    def close(self):
        self.on = False

    def _run(self):
        try:
            asyncio.run(self._capture())
        except Exception as e:
            self.log("capture:", repr(e))
        self.on = False
        for loop, ev in list(self.alerts):
            loop.call_soon_threadsafe(ev.set)

    async def _capture(self):
        import app_web
        from PIL import Image
        from winsdk.windows.ai.machinelearning import LearningModelDevice, LearningModelDeviceKind   # the way to a Direct3D device without native code
        from winsdk.windows.graphics.capture import Direct3D11CaptureFramePool
        from winsdk.windows.graphics.capture.interop import create_for_window
        from winsdk.windows.graphics.directx import DirectXPixelFormat
        from winsdk.windows.graphics.imaging import BitmapBufferAccessMode, SoftwareBitmap
        dev = LearningModelDevice(LearningModelDeviceKind.DIRECT_X_HIGH_PERFORMANCE).direct3_d11_device
        what, formato = create_for_window(self.h), DirectXPixelFormat.B8_G8_R8_A8_UINT_NORMALIZED
        size = what.size
        pool = Direct3D11CaptureFramePool.create_free_threaded(dev, formato, 2, size)
        s = pool.create_capture_session(what)
        for name in ("is_border_required", "is_cursor_capture_enabled"):
            try:
                setattr(s, name, False)              # no yellow border; on an older Windows it stays
            except Exception:
                pass
        s.start_capture()
        try:
            while self.on and u32.IsWindow(W.HWND(self.h)) and not u32.IsIconic(W.HWND(self.h)):
                f = pool.try_get_next_frame()
                if f is None:
                    await asyncio.sleep(0.005)
                    continue
                t, c = time.monotonic(), f.content_size
                b = await SoftwareBitmap.create_copy_from_surface_async(f.surface)
                f.close()
                # winsdk does not return closed frames: without recreating the pool only 2 arrive
                pool.recreate(dev, formato, 2, c)
                if (c.width, c.height) != (size.width, size.height):        # window resized: this one is cropped
                    size = c
                    continue
                with b.lock_buffer(BitmapBufferAccessMode.READ) as buf, buf.create_reference() as r:
                    step = buf.get_plane_description(0).stride
                    im = Image.frombytes("RGB", (b.pixel_width, b.pixel_height), bytes(memoryview(r)), "raw", "BGRX", step, 1)
                self.last = app_web.jpeg_box(im, self.size)
                self.n += 1
                for loop, ev in list(self.alerts):
                    loop.call_soon_threadsafe(ev.set)
                await asyncio.sleep(max(0, 1 / 30 - (time.monotonic() - t)))
        finally:
            s.close()
            pool.close()


if __name__ == "__main__":
    assert hwnd("{00000000-0000-0000-0000-0000000a0b0c}") == 0xA0B0C and not hwnd("{x}") and not hwnd("web:x")
    f = Windows()
    time.sleep(0.8)
    assert f.act("{x}", "active") == "Invalid window" and f.act(f.listing[0]["id"], "balla") == "Invalid window"
    for w in f.listing:
        print(ascii((w["title"][:40], w["pid"], w["geo"], w["active"], w["minimized"], [(t, len(v)) for t, v in f.menu(w["pid"])[1]])))
    c = Capture(next(w for w in f.listing if not w["minimized"])["id"], (1024, 576))
    time.sleep(2)
    assert c.n and c.last[:2] == b"\xff\xd8", "no frames"
    print("ok,", c.n, "frames,", len(c.last), "byte")
