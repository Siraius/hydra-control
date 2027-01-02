#!/usr/bin/env bash
# Install Hydra Control for the current user. Uses sudo only for packages and the udev rule.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [[ $EUID -eq 0 ]]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
fi
app="$HOME/.local/share/hydra-control"
bin="$HOME/.local/bin"

# The previous Git updater invokes install.sh after fetching main while holding fd 9.
if [[ -d .git && -f "$app/source" && -e /proc/self/fd/9 && ${1:-} != --local ]]; then
    exec /usr/bin/python3 -I release.py --bridge
fi
auto=false
[[ ${1:-} != --auto ]] || auto=true

# Dependencies: install what's missing, then make sure it really works.
needs='import sys, PySide6.QtWidgets, PySide6.QtSvg; assert sys.version_info >= (3, 11)'
if ! /usr/bin/python3 -c "$needs" 2>/dev/null || ! command -v cmp >/dev/null; then
    if "$auto"; then exit 13; fi
    if ! command -v pacman >/dev/null; then
        echo "Hydra Control needs CachyOS or another Arch-based system." >&2
        exit 1
    fi
    echo "Installing what the app needs…"
    sudo pacman -S --needed --noconfirm pyside6 qt6-svg diffutils
    if ! /usr/bin/python3 -c "$needs"; then
        echo "The packages are installed but don't work (see above). Update your system with" >&2
        echo "sudo pacman -Syu, then run this again. Nothing else was changed." >&2
        exit 1
    fi
fi

# Prepare the new copy beside the installed one and make sure it starts.
mkdir -p "$HOME/.local/share"
new=$(mktemp -d "$app.new.XXXXXXXX")
trap 'rm -rf "$new"' EXIT
mkdir "$new/hydra_control"
install -m644 hydra_control/*.py hydra_control/*.svg "$new/hydra_control/"
install -m644 update.sh release.py uninstall.sh "$new/"
PYTHONPATH="$new" /usr/bin/python3 -P -m hydra_control --version > "$new/version"
if ! QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$new" /usr/bin/python3 -P -c '
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from hydra_control import theme, tray
from hydra_control.window import MainWindow
from hydra_control.demo import DemoTransport
from hydra_control.mouse import Mouse
app = QApplication([])
theme.apply(app)
window = MainWindow(lambda: Mouse(DemoTransport(), sleep=lambda _: None))
loop = QEventLoop()
window.worker.idle.connect(loop.quit)
QTimer.singleShot(5000, loop.quit)
if window.busy:
    loop.exec()
window.close()
if not window.connected:
    raise SystemExit(1)'; then
    echo "The staged app failed its startup check." >&2
    exit 12
fi

rule=/etc/udev/rules.d/70-hydra-control.rules
if ! cmp -s packaging/70-hydra-control.rules "$rule"; then
    if "$auto"; then exit 13; fi
    sudo install -Dm644 packaging/70-hydra-control.rules "$rule"
    if ! { sudo udevadm control --reload-rules &&
        sudo udevadm trigger --action=add --subsystem-match=hidraw; }; then
        echo "Restart your computer so the app gets access to the mouse." >&2
    fi
fi

# Version 0.1 was called Naga Tuner: carry over its mapping backup, then remove it.
config="${XDG_CONFIG_HOME:-$HOME/.config}"
if [[ -f "$config/naga-tuner/original-buttons.json" && ! -e "$config/hydra-control/original-buttons.json" ]]; then
    install -Dm644 "$config/naga-tuner/original-buttons.json" "$config/hydra-control/original-buttons.json"
fi
rm -rf "$HOME/.local/share/naga-tuner"
rm -f "$HOME/.local/bin/naga-tuner" "$HOME/.local/share/applications/naga-tuner.desktop"
if [[ -e /etc/udev/rules.d/70-naga-tuner.rules ]]; then
    if "$auto"; then exit 13; fi
    sudo rm -f /etc/udev/rules.d/70-naga-tuner.rules
fi

# Keep the live copy recoverable until the staged directory is in place.
if [[ -d "$app" ]]; then
    old="$new.old"
    mv -T "$app" "$old"
    if ! mv -T "$new" "$app"; then
        mv -T "$old" "$app"
        exit 1
    fi
    if diff -rq -x __pycache__ "$old/hydra_control" "$app/hydra_control" >/dev/null; then
        rm -rf "$old"
    else
        rm -rf "$app.previous"
        mv -T "$old" "$app.previous"
    fi
else
    mv -T "$new" "$app"
fi

mkdir -p "$bin" "$HOME/.local/share/applications"
install -Dm644 hydra_control/hydra-control.svg \
    "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
# -P: run the installed copy even when started from inside the project folder.
printf '#!/bin/sh\nPYTHONPATH="%s" exec /usr/bin/python3 -P -m hydra_control "$@"\n' "$app" > "$bin/hydra-control"
chmod 755 "$bin/hydra-control"
# The icon by its full path, so a stale icon cache can't leave it blank.
sed -e "s|^Exec=.*|Exec=\"$bin/hydra-control\"|" \
    -e "s|^Icon=.*|Icon=$app/hydra_control/hydra-control.svg|" packaging/hydra-control.desktop \
    > "$HOME/.local/share/applications/hydra-control.desktop"
echo "Installed. Open Hydra Control from your app menu, or run: $bin/hydra-control"
