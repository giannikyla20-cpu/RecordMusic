#!/usr/bin/env bash
# Launch RecordMusic in its native window.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$DIR/recordmusic.py" "$@"
