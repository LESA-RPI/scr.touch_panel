#!/bin/bash
# Diyanko Bhowmik. Private deployment values stay outside this checkout.
set -eu
config=${1:-"$HOME/.config/scr-panel/deployment.env"}
test -r "$config" || { echo "Missing private deployment configuration: $config" >&2; exit 1; }
. "$config"
umask 077
: "${SCR_CLASSIC_DIR:?Set the installed original checkout}"
: "${SCR_ROS_SETUP:?Set the installed ROS workspace setup}"
: "${SCR_PANEL_MASTER:?Set the approved remote ROS master}"
classic_python=${SCR_CLASSIC_PYTHON:-/usr/bin/python3}
panel_python=${SCR_PANEL_PYTHON:-/usr/bin/python3}
SCR_CLASSIC_DIR=$(cd "$SCR_CLASSIC_DIR" && pwd -P)
app_dir=$(cd "$(dirname "$0")" && pwd -P)
export DISPLAY=${DISPLAY:-:0}
export PYTHONDONTWRITEBYTECODE=1
cache="$HOME/.cache/scr-panel"
memory=${XDG_RUNTIME_DIR:-/tmp}
# A full or failing card must not keep the panel off, so nothing here depends on writing to it.
mkdir -p "$cache/ros" && chmod 700 "$cache" "$cache/ros" || echo 'The memory card cannot save.' >&2
exec 9>"$memory/scr-panel.lock"
flock -n 9 || { echo 'The panel is already running.' >&2; exit 0; }
"$panel_python" - "$cache" <<'PY' || echo 'Old logs were not tidied up.' >&2
from pathlib import Path
import shutil
import sys

cache = Path(sys.argv[1]).resolve()
legacy = cache / "original.log"
if legacy.is_file() and legacy.stat().st_size >= 5 * 1024 * 1024:
    legacy.replace(cache / "original.log.1")
runs = sorted((path for path in cache.glob("panel-????????") if path.is_dir() and not path.is_symlink()),
              key=lambda path: path.stat().st_mtime, reverse=True)
for path in runs[9:]:
    shutil.rmtree(path)
PY
# Validate before sourcing the room environment.
"$panel_python" -c 'import sys; sys.version_info >= (3, 11) or sys.exit("The touch panel requires Python 3.11 or later"); import tkinter; from PIL import Image' || {
    echo 'The touch panel needs Python 3.11+, Tk and Pillow. Check SCR_PANEL_PYTHON.' >&2
    exit 1
}
# Installed ROS setup scripts can reference unset variables.
set +u
. "$SCR_ROS_SETUP"
set -u
export ROS_MASTER_URI="$SCR_PANEL_MASTER"
export SCR_PANEL_MASTER
export ROS_IP ROS_HOSTNAME
export ROS_LOG_DIR="$cache/ros"
sleep "${SCR_START_DELAY:-8}"
run_dir=$(mktemp -d "$cache/panel-XXXXXXXX") || run_dir=$(mktemp -d "$memory/panel-XXXXXXXX")
set -- --preferences "${SCR_PANEL_PREFERENCES:-$HOME/.config/scr-panel/appearance.json}"
if test -n "${SCR_WEATHER_LATITUDE:-}" && test -n "${SCR_WEATHER_LONGITUDE:-}"; then
    set -- "$@" --weather-latitude "$SCR_WEATHER_LATITUDE" --weather-longitude "$SCR_WEATHER_LONGITUDE" \
        --weather-name "${SCR_WEATHER_NAME:-Local area}"
fi
if test -n "${SCR_CONTROL_SOCKET:-}"; then
    set -- "$@" --control-socket "$SCR_CONTROL_SOCKET"
fi
if test -n "${SCR_STATUS_URL:-}"; then
    set -- "$@" --status-url "$SCR_STATUS_URL"
fi
if test -n "${SCR_ROOM_ACTION_HOST:-}"; then
    set -- "$@" --room-action-host "$SCR_ROOM_ACTION_HOST"
fi
export SCR_ROOM_NETWORK_NAME SCR_ROOM_NETWORK_PASSWORD SCR_PANEL_POWER_WARNINGS
exec "$panel_python" -B "$app_dir/scr_touch_panel.py" \
    --live-lights \
    --classic-python "$classic_python" --classic-dir "$SCR_CLASSIC_DIR" \
    --journal "$run_dir/events.jsonl" "$@"
