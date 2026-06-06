#!/usr/bin/env python3
"""RecordMusic backend.

A tiny HTTP server that bridges the cartoon record-player UI to whatever
music player is currently active on the system, using MPRIS via `playerctl`.

Endpoints
---------
GET  /                 -> the UI (static/index.html)
GET  /static/<file>    -> static assets
GET  /api/status       -> JSON: current track + playback state
GET  /api/art?v=<tag>  -> raw album-art image bytes for the current track
POST /api/playpause    -> toggle play/pause
POST /api/next         -> skip to next track
POST /api/previous     -> previous track
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = int(os.environ.get("RECORDMUSIC_PORT", "8771"))
ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")

mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("application/javascript", ".js")

# Cache the most recently fetched art so /api/art is cheap and the UI can
# version it with a cache-busting tag (?v=<hash>).
_art_lock = threading.Lock()
_art_cache: dict[str, tuple[bytes, str]] = {}  # url -> (bytes, content-type)


def _playerctl(*args: str, timeout: float = 2.0) -> tuple[bool, str]:
    """Run a playerctl command. Returns (ok, stripped stdout)."""
    try:
        out = subprocess.run(
            ["playerctl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False, ""
    if out.returncode != 0:
        return False, ""
    return True, out.stdout.strip()


def _to_seconds(value: str, *, micro: bool = False) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 0.0
    return n / 1_000_000 if micro else n


_FMT_SEP = "\x1f"  # unit separator – safe against titles containing tabs
_META_FMT = _FMT_SEP.join(
    [
        "{{status}}",
        "{{title}}",
        "{{artist}}",
        "{{album}}",
        "{{mpris:artUrl}}",
        "{{mpris:length}}",
    ]
)


def _list_players() -> list[str]:
    ok, out = _playerctl("-l")
    if not ok or not out:
        return []
    return [p for p in out.splitlines() if p.strip()]


def _query_player(name: str) -> dict | None:
    """Read one player's metadata, or None if it has nothing useful."""
    ok, meta = _playerctl("-p", name, "metadata", "--format", _META_FMT)
    if not ok or not meta:
        return None
    parts = meta.split(_FMT_SEP)
    parts += [""] * (6 - len(parts))
    status, title, artist, album, art_url, length_raw = parts[:6]
    return {
        "player": name,
        "status": status or "Stopped",
        "title": title,
        "artist": artist,
        "album": album,
        "artUrl": art_url,
        "length": _to_seconds(length_raw, micro=True),
    }


def _score(p: dict) -> tuple:
    """Rank players so the one with the richest metadata wins.

    Browsers expose TWO MPRIS players for the same song: a bare tab-title
    instance (no art) and a media-integration instance carrying the real
    artist + cover art. Both report "Playing", so ranking play-status first
    made us pick the artless one — the cover only appeared once pausing broke
    the tie. So rank art/artist FIRST, with play-status as the tiebreaker."""
    has_art = bool(p["artUrl"])
    playing = p["status"] == "Playing"
    return (
        playing and has_art,        # actively playing AND has art = ideal
        has_art,                    # otherwise prefer whoever has the cover
        bool(p["artist"]),
        playing,
        bool(p["title"]),
        p["status"] != "Stopped",
    )


def _is_browser_player(name: str) -> bool:
    """Browser-backed players don't refresh artwork on track change."""
    n = name.lower()
    return any(k in n for k in ("plasma-browser", "chromium", "chrome",
                                "firefox", "mozilla"))


def _refresh_browser_art(player: str, prev_art: str) -> None:
    """Browsers leave the cover stale after next/previous until the playback
    status toggles. If the art is still stale shortly after a skip, nudge it
    with a quick pause→play so the new cover gets written. Runs in a thread.

    We were called only when playback was running before the skip, so it is safe
    to end on 'play'. Note: during a track change the player briefly reports a
    non-Playing status, so we must NOT gate on the current status here."""
    time.sleep(0.5)  # let the new track settle first
    cur = _query_player(player)
    if cur is not None and cur["artUrl"] and cur["artUrl"] != prev_art:
        return  # cover already updated on its own — leave playback alone
    _playerctl("-p", player, "pause")
    time.sleep(0.2)
    _playerctl("-p", player, "play")


def pick_player() -> dict | None:
    """Choose the best player to display/control, or None if nothing is up."""
    best = None
    best_key = None
    for name in _list_players():
        info = _query_player(name)
        if info is None:
            continue
        key = _score(info)
        if best is None or key > best_key:
            best, best_key = info, key
    return best


def get_status() -> dict:
    """Collect the current playback state into a JSON-friendly dict."""
    info = pick_player()
    if info is None:
        return {"active": False, "status": "Stopped"}

    status = info["status"]
    title = info["title"]
    artist = info["artist"]

    # Web players (e.g. Spotify in the browser) often leave the artist field
    # empty and pack it into the title as "Song • Artist". Recover it.
    if not artist and title:
        for sep in (" • ", " — ", " – ", " - "):
            if sep in title:
                left, _, right = title.partition(sep)
                left, right = left.strip(), right.strip()
                if left and right:
                    title, artist = left, right
                break

    ok_pos, pos_raw = _playerctl("-p", info["player"], "position")
    position = _to_seconds(pos_raw) if ok_pos else 0.0

    ok_vol, vol_raw = _playerctl("-p", info["player"], "volume")
    volume = None
    if ok_vol and vol_raw:
        try:
            volume = max(0.0, min(1.0, float(vol_raw)))
        except ValueError:
            volume = None

    art_url = info["artUrl"]
    art_tag = ""
    if art_url:
        art_tag = hashlib.sha1(art_url.encode("utf-8", "ignore")).hexdigest()[:12]

    return {
        "active": True,
        "player": info["player"],
        "status": status,            # Playing / Paused / Stopped
        "playing": status == "Playing",
        "title": title or "Unknown Track",
        "artist": artist,
        "album": info["album"],
        "length": round(info["length"], 3),
        "position": round(position, 3),
        "volume": round(volume, 3) if volume is not None else None,
        "artUrl": art_url,
        "artTag": art_tag,
    }


def fetch_art() -> tuple[bytes, str] | None:
    """Return (bytes, content_type) for the current track's art, or None."""
    info = pick_player()
    if info is None:
        return None
    art_url = info["artUrl"]
    if not art_url:
        return None

    with _art_lock:
        if art_url in _art_cache:
            return _art_cache[art_url]

    data: bytes | None = None
    ctype = "image/jpeg"
    try:
        parsed = urllib.parse.urlparse(art_url)
        if parsed.scheme == "file":
            path = urllib.parse.unquote(parsed.path)
            with open(path, "rb") as fh:
                data = fh.read()
            guess, _ = mimetypes.guess_type(path)
            ctype = guess or ctype
        elif parsed.scheme in ("http", "https"):
            req = urllib.request.Request(art_url, headers={"User-Agent": "RecordMusic"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = resp.read()
                ctype = resp.headers.get("Content-Type", ctype)
        elif parsed.scheme == "data":
            # data:[<mediatype>][;base64],<data>
            header, _, payload = art_url.partition(",")
            import base64

            if ";base64" in header:
                data = base64.b64decode(payload)
            else:
                data = urllib.parse.unquote_to_bytes(payload)
            if header.startswith("data:"):
                ctype = header[5:].split(";")[0] or ctype
    except Exception:
        return None

    if not data:
        return None

    result = (data, ctype)
    with _art_lock:
        # Keep the cache small – only the latest few covers matter.
        if len(_art_cache) > 8:
            _art_cache.clear()
        _art_cache[art_url] = result
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "RecordMusic/1.0"

    def log_message(self, *args):  # silence default request logging
        pass

    # ---- helpers -------------------------------------------------------
    def _send_json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, ctype: str, code: int = 200,
                    cache: str = "no-store") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _serve_static(self, rel: str) -> None:
        rel = rel.lstrip("/")
        if rel in ("", "index.html"):
            rel = "index.html"
        # prevent path traversal
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(STATIC) or not os.path.isfile(full):
            self.send_error(404, "Not found")
            return
        ctype, _ = mimetypes.guess_type(full)
        with open(full, "rb") as fh:
            self._send_bytes(fh.read(), ctype or "application/octet-stream")

    # ---- routes --------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/status":
            self._send_json(get_status())
            return
        if path == "/api/art":
            art = fetch_art()
            if art is None:
                self.send_error(404, "No art")
                return
            # Art is versioned via ?v=<tag>, so it is safe to cache.
            self._send_bytes(art[0], art[1], cache="public, max-age=3600")
            return
        if path == "/" or path == "/index.html":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return
        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        # ---- volume ----------------------------------------------------
        if path == "/api/volume":
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                level = max(0.0, min(1.0, float(qs.get("level", ["1"])[0])))
            except (ValueError, IndexError):
                self.send_error(400, "Bad level")
                return
            info = pick_player()
            if info is not None:
                ok, _ = _playerctl("-p", info["player"], "volume", f"{level:.3f}")
            else:
                ok, _ = _playerctl("volume", f"{level:.3f}")
            self._send_json({"ok": ok})
            return

        # ---- transport -------------------------------------------------
        actions = {
            "/api/playpause": ("play-pause",),
            "/api/next": ("next",),
            "/api/previous": ("previous",),
        }
        action = actions.get(path)
        if action is None:
            self.send_error(404, "Not found")
            return

        # Target the same player the UI is showing, not playerctl's default.
        info = pick_player()
        player = info["player"] if info else None
        prev_art = info["artUrl"] if info else ""
        was_playing = bool(info) and info["status"] == "Playing"

        if player is not None:
            ok, _ = _playerctl("-p", player, *action)
        else:
            ok, _ = _playerctl(*action)

        # Browser players keep the old cover after a skip until playback state
        # toggles — refresh it in the background so the icon updates promptly.
        if (ok and player and was_playing
                and path in ("/api/next", "/api/previous")
                and _is_browser_player(player)):
            threading.Thread(
                target=_refresh_browser_art, args=(player, prev_art), daemon=True
            ).start()

        self._send_json({"ok": ok, "state": get_status()})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"RecordMusic backend running at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
