# RecordMusic 🎵

A realistic **3D record player** for Arch Linux that stays in sync with whatever
music is playing on your device. A real wooden-plinth turntable: the vinyl spins
while a song plays, the album art sits in the center of the record as the label,
the tonearm drops onto the record, and metal control buttons let you play/pause
and skip — with the song title right above them.

It works with any media player that speaks **MPRIS** (Spotify, Firefox/Chromium
playing YouTube, VLC, mpv, Rhythmbox, etc.) by talking to it through
`playerctl`.

## Features

- 🪵 Wood-grain plinth, brushed-metal platter, strobe dots — looks like a real deck
- ⚫ Spinning vinyl (≈33⅓ rpm) with a fixed light reflection; pauses with the music
- 🖼️ Album art shown as the record's center label
- 🦾 Realistic tonearm (pivot, counterweight, headshell) that drops onto the record
- ⏯️ Metal play/pause + skip buttons with a real press action
- 🎚️ Live progress bar and song title / artist
- 💡 Power LED subtly tinted from the album-art color
- 🪟 Runs in its own square native GTK window (no browser tab)
- ⌨️ Keyboard: `Space` = play/pause, `←` / `→` = previous / next

## Requirements (Arch Linux)

```bash
sudo pacman -S playerctl python-gobject webkit2gtk-4.1
```

(All three were already present on the dev machine — the installer checks for
them and tells you if any are missing.)

## Run it

```bash
./run.sh
```

## Install into your app menu

```bash
./install.sh
```

This drops a `recordmusic.desktop` launcher and an SVG icon into your user
`~/.local/share` directories, so **RecordMusic** shows up in your application
menu and is searchable. No root required. To uninstall:

```bash
rm ~/.local/share/applications/recordmusic.desktop
rm ~/.local/share/icons/hicolor/scalable/apps/recordmusic.svg
```

## How it works

| File | Role |
|------|------|
| `backend.py` | Tiny HTTP server bridging the UI to `playerctl` (status, metadata, album-art proxy, play/pause/next/previous). |
| `recordmusic.py` | Native launcher — starts the backend in a thread and opens the UI in a GTK3 + WebKit2 window. |
| `static/` | The cartoon UI (`index.html`, `style.css`, `app.js`). The page polls `/api/status` once per second. |
| `assets/icon.svg` | App icon. |
| `install.sh` / `run.sh` | Installer and launcher. |

The album art is served through the backend (`/api/art`) so that `file://`,
`http(s)://` and `data:` art URLs all load reliably inside the webview.

## Notes

- "Nothing playing" with a gentle bob is shown when no MPRIS player is active —
  just start a song and it will pick it up automatically.
- It follows `playerctl`'s default active-player selection, so it tracks
  whichever player you're currently using.
- The backend listens only on `127.0.0.1` (default port `8771`, override with
  `RECORDMUSIC_PORT`).
