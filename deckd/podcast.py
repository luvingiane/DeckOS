"""Podcasts for the box: GNOME Podcasts' subscriptions (read, never written), episodes from the RSS feeds, playback with
mpv as the user (it goes out of the chosen audio output, AirPlay included) and the listening point, to resume.
On Windows the system player plays (win.Player) and the subscriptions come from the hub, which has kept them since
the Linux deckd published them."""
import email.utils
import hashlib
import shutil
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DB = Path.home() / ".var/app/org.gnome.Podcasts/data/gnome-podcasts/podcasts.db"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def _duration(t):
    """'1:02:03', '45:10' or seconds -> seconds."""
    try:
        p = [int(x) for x in str(t).split(":")]
    except ValueError:
        return 0
    s = 0
    for x in p:
        s = s * 60 + x
    return s


def key(url):
    return hashlib.sha1(url.encode()).hexdigest()[:12]


class Podcast:
    def __init__(self, file_points, log=print):
        self.file, self.log = Path(file_points), log
        self.feed = {}        # show id -> (when, [episodes])
        self.map = {}       # episode key -> episode
        self.proc, self.now = None, None
        self.sock = str(Path(file_points).with_suffix(".sock"))
        self.external = []     # Windows: the subscriptions come from the hub
        self.lock = threading.Lock()
        try:
            self.points = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.points = {}

    # ------------------------------------------------------------ subscriptions and episodes
    def subscriptions(self):
        """[{id, title, image, feed}] from GNOME Podcasts."""
        if not DB.exists():
            return list(self.external)
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            return [{"id": str(i), "title": t, "image": im or "", "feed": u}
                    for i, t, im, u in c.execute("select shows.id, title, image_uri, source.uri from shows join source on source.id = shows.source_id order by title")]
        finally:
            c.close()

    def episodes(self, show):
        """[{k, title, url, date, duration, show, image}] most recent first: from the feed (every hour), otherwise from the database."""
        t, l = self.feed.get(show["id"], (0, None))
        if l is None or time.time() - t > 3600:
            try:
                l = self._since_feed(show)
            except Exception as e:
                self.log("podcast: feed", show["title"], e)
                l = l or self._since_db(show)
            self.feed[show["id"]] = (time.time(), l)
        for p in l:
            self.map[p["k"]] = p
        return l

    def _since_feed(self, show):
        with urllib.request.urlopen(urllib.request.Request(show["feed"], headers={"User-Agent": "casa-deck"}), timeout=15) as r:
            root = ET.fromstring(r.read())
        out = []
        for it in root.iter("item"):
            enc = it.find("enclosure")
            if enc is None or not enc.get("url"):
                continue
            try:
                data = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").timestamp()
            except (TypeError, ValueError):
                data = 0
            img = it.find(ITUNES + "image")
            out.append({"k": key(enc.get("url")), "title": (it.findtext("title") or "").strip(), "url": enc.get("url"), "data": data,
                        "duration": _duration(it.findtext(ITUNES + "duration") or 0), "show": show["title"],
                        "image": img.get("href") if img is not None and img.get("href") else show["image"]})
            if len(out) >= 40:
                break
        return out

    def _since_db(self, show):
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            return [{"k": key(u), "title": t, "url": u, "data": e or 0, "duration": d or 0, "show": show["title"], "image": im or show["image"]}
                    for t, u, e, d, im in c.execute("select title, uri, epoch, duration, image_uri from episodes where show_id = ? and uri is not null "
                                                    "order by epoch desc limit 40", (show["id"],))]
        finally:
            c.close()

    # ------------------------------------------------------------ playback
    def _ipc(self, *cmd):
        if sys.platform == "win32":          # no mpv: the Windows player (win.Player)
            return self.proc.ipc(*cmd)
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(1)
        try:
            s.connect(self.sock)
            s.sendall(json.dumps({"command": list(cmd)}).encode() + b"\n")
            data = b""
            while not data.endswith(b"\n"):
                data += s.recv(4096)
            for row in data.decode().splitlines():
                m = json.loads(row)
                if "error" in m:
                    return m.get("data")
        finally:
            s.close()

    def plays(self, k):
        p = self.map.get(k)
        if not p:
            raise ValueError("episode not found")
        self.stop()
        since = int(self.points.get(p["url"], 0))
        if sys.platform == "win32":
            import win
            self.proc, self.now, self.in_pause = win.Player(p["url"], since), p, False
            return
        if not shutil.which("mpv"):
            raise OSError("mpv is needed")
        self.proc = subprocess.Popen(["mpv", "--no-video", "--no-terminal", "--idle=no", f"--input-ipc-server={self.sock}",
                                      f"--start={since}", f"--force-media-title={p['title']}", p["url"]],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.now, self.in_pause = p, False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.save_point()
            self.proc.terminate()
        self.proc, self.now = None, None

    def active(self):
        if self.proc and self.proc.poll() is not None:     # ended by itself: next time it starts from the beginning
            if self.now:
                self.points.pop(self.now["url"], None)
                self._write()
            self.proc, self.now = None, None
        return self.now is not None

    def save_point(self):
        try:
            t = self._ipc("get_property", "time-pos")
        except OSError:
            return
        if t and self.now:
            self.points[self.now["url"]] = int(t)
            self._write()

    def _write(self):
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.points))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.file)
        except OSError:
            pass

    def state(self):
        """Like a media.py player, for the Home player; None if there is no episode."""
        if not self.active():
            return None
        try:
            pos, dur, pause = (self._ipc("get_property", x) for x in ("time-pos", "duration", "pause"))
        except OSError:
            return None
        p = self.now
        if pos and int(time.time()) % 10 == 0:
            self.points[p["url"]] = int(pos)
            self._write()
        return {"bus": "podcast", "name": "Podcast", "plays": int(not pause), "title": p["title"], "artist": p["show"], "album": "",
                "art": p["image"], "url": "", "duration": int((dur or p["duration"] or 0) * 1000), "pos": int((pos or 0) * 1000),
                "mixed": -1, "repeat": -1, "forward": 1, "back": 1, "commands": 1}

    def command(self, c):
        """play_pause; previous and next: 15 s back and 30 forward, like podcast apps."""
        if c == "play_pause":
            self._ipc("cycle", "pause")
        elif c == "precedente":
            self._ipc("seek", -15)
        elif c == "successivo":
            self._ipc("seek", 30)
        self.save_point()


if __name__ == "__main__":
    p = Podcast("/tmp/podcast-test.json")
    s = p.subscriptions()
    print([x["title"] for x in s])
    if s:
        l = p.episodes(s[0])
        print(len(l), l[:2])
