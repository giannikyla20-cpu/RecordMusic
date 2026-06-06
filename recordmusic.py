#!/usr/bin/env python3
"""RecordMusic — native launcher.

Starts the local backend (MPRIS bridge) in a background thread and opens the
cartoon record-player UI in a native GTK3 + WebKit2 window.
"""

from __future__ import annotations

import os
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2, GLib, Gdk  # noqa: E402

# Import the backend that lives next to this file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backend  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402


def start_backend() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((backend.HOST, backend.PORT), backend.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


class RecordMusicWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="RecordMusic")
        self.set_default_size(620, 620)
        self.set_resizable(True)
        self.set_position(Gtk.WindowPosition.CENTER)

        # Keep the window square no matter how it is resized.
        geo = Gdk.Geometry()
        geo.min_width = geo.min_height = 360
        geo.min_aspect = geo.max_aspect = 1.0
        self.set_geometry_hints(
            None, geo, Gdk.WindowHints.MIN_SIZE | Gdk.WindowHints.ASPECT
        )

        icon_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "assets", "icon.svg"
        )
        if os.path.exists(icon_path):
            try:
                self.set_icon_from_file(icon_path)
            except GLib.Error:
                pass

        self.webview = WebKit2.WebView()
        self.webview.set_background_color(Gdk.RGBA(0.10, 0.07, 0.16, 1.0))

        # Never serve stale UI assets: clear and disable WebKit's resource cache
        # so edits to the HTML/CSS/JS always show up on launch.
        ctx = self.webview.get_context()
        ctx.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        ctx.clear_cache()
        self.webview.get_settings().set_enable_page_cache(False)

        self.webview.load_uri(f"http://{backend.HOST}:{backend.PORT}/")
        self.add(self.webview)

        self.connect("destroy", Gtk.main_quit)


def main() -> None:
    start_backend()
    win = RecordMusicWindow()
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
