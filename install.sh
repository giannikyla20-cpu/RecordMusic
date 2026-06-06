#!/usr/bin/env bash
# Install RecordMusic into the user's application menu (no root required).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

mkdir -p "$APPS_DIR" "$ICON_DIR"

# --- dependency check ---------------------------------------------------
missing=()
command -v playerctl >/dev/null 2>&1 || missing+=("playerctl")
python3 - <<'PY' 2>/dev/null || missing+=("python-gobject + webkit2gtk (WebKit2 4.1)")
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2
PY
if [ "${#missing[@]}" -gt 0 ]; then
  echo "!! Missing dependencies: ${missing[*]}"
  echo "   Install with:  sudo pacman -S playerctl python-gobject webkit2gtk-4.1"
  echo "   (Continuing with install anyway.)"
fi

# --- install icon -------------------------------------------------------
cp "$DIR/assets/icon.svg" "$ICON_DIR/recordmusic.svg"

# --- write desktop entry ------------------------------------------------
cat > "$APPS_DIR/recordmusic.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=RecordMusic
GenericName=Record Player
Comment=A colorful cartoon record player synced to your music
Exec=python3 $DIR/recordmusic.py
Icon=recordmusic
Terminal=false
Categories=AudioVideo;Audio;Player;
Keywords=music;record;vinyl;player;mpris;
StartupNotify=true
EOF

chmod +x "$DIR/recordmusic.py" "$DIR/run.sh" 2>/dev/null || true

# --- refresh caches (best effort) --------------------------------------
update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" >/dev/null 2>&1 || true

echo "✓ Installed."
echo "  Launcher: $APPS_DIR/recordmusic.desktop"
echo "  Icon:     $ICON_DIR/recordmusic.svg"
echo "  Search 'RecordMusic' in your app menu, or run: $DIR/run.sh"
