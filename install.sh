#!/bin/sh
# Installs DockView for the current user. Run again to update; your key and settings are kept.
#   ./install.sh            install
#   ./install.sh --remove   take it out again (asks nothing, keeps your key and settings)
set -eu
cd "$(dirname "$0")"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/dockview"; BIN="$HOME/.local/bin/dockview"
DESKTOP="$DATA/applications/local.dockview.desktop"; ICON="$DATA/icons/hicolor/scalable/apps/dockview.svg"

if [ "${1:-}" = "--remove" ]; then
    rm -f "$BIN" "$DESKTOP" "$ICON" "$APP"/*.py "$APP"/upscaler/upscale "$APP"/upscaler/upscale.c "$APP"/upscaler/*.glsl "$APP"/macshell/install.py
    echo "Removed. Your key and settings are still in $APP"
    exit 0
fi

python3 -c 'import gi, cairo, numpy, PIL
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk' || { echo "Something is missing, see \"What you need\" in README.md" >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing" >&2; exit 1; }

mkdir -p "$APP/upscaler" "$APP/macshell" "$HOME/.local/bin" "$DATA/applications" "${ICON%/*}"
cp ./*.py "$APP/"
cp upscaler/upscale.c upscaler/*.glsl "$APP/upscaler/"
cp macshell/install.py "$APP/macshell/"
# The helper is optional: without it ffmpeg enlarges the video, which costs more processor time.
if command -v cc >/dev/null && FLAGS=$(pkg-config --cflags --libs libplacebo vulkan libturbojpeg 2>/dev/null) &&
   cc -O3 -march=native upscaler/upscale.c -o "$APP/upscaler/upscale.new" $FLAGS; then
    mv "$APP/upscaler/upscale.new" "$APP/upscaler/upscale"
else
    echo "Note: installed without AI upscaling (needs a C compiler, libplacebo, Vulkan headers and libjpeg-turbo)"
fi
cp icons/dockview.svg "$ICON"
printf '#!/bin/sh\nexec python3 -B "%s/app.py" "$@"\n' "$APP" > "$BIN"; chmod 755 "$BIN"
cat > "$DESKTOP" <<END
[Desktop Entry]
Type=Application
Name=DockView
Comment=Shows your docked console in a window
Exec="$BIN"
Icon=dockview
Terminal=false
Categories=Game;
Keywords=dock;stream;console;
StartupWMClass=local.dockview
StartupNotify=true
END
echo "Installed. Start DockView from your app menu, or run: $BIN"
