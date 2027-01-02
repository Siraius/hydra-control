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

# Dependencies: install what's missing, then make sure it really works.
needs='import sys, pytest, PySide6.QtWidgets, PySide6.QtSvg; assert sys.version_info >= (3, 11)'
if ! /usr/bin/python3 -c "$needs" 2>/dev/null || ! command -v cmp >/dev/null; then
    if ! command -v pacman >/dev/null; then
        echo "Hydra Control needs CachyOS or another Arch-based system." >&2
        exit 1
    fi
    echo "Installing what the app needs…"
    sudo pacman -S --needed --noconfirm pyside6 qt6-svg python-pytest diffutils
    if ! /usr/bin/python3 -c "$needs"; then
        echo "The packages are installed but don't work (see above). Update your system with" >&2
        echo "sudo pacman -Syu, then run this again. Nothing else was changed." >&2
        exit 1
    fi
fi

# Prepare the new copy beside the installed one and make sure it starts.
new="$app.new"
rm -rf "$new"
mkdir -p "$new/hydra_control"
install -m644 hydra_control/*.py hydra_control/*.svg "$new/hydra_control/"
if ! QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$new" /usr/bin/python3 -P -c \
    'import hydra_control.window, hydra_control.tray, hydra_control.demo as d, hydra_control.mouse as m; m.Mouse(d.DemoTransport()).firmware()'; then
    rm -rf "$new"
    echo "The new version doesn't start (see above), so nothing was changed." >&2
    exit 1
fi

# Where automatic updates come from, and which version this is.
if [[ -e .git ]]; then
    pwd > "$new/source"
    if [[ -z "$(git status --porcelain --untracked-files=no)" ]]; then
        git rev-parse HEAD > "$new/commit"
    fi
fi

rule=/etc/udev/rules.d/70-hydra-control.rules
if ! cmp -s packaging/70-hydra-control.rules "$rule"; then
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
    sudo rm -f /etc/udev/rules.d/70-naga-tuner.rules
fi

# Swap it in. The old copy stays for "update.sh --undo", unless nothing changed.
if [[ -d "$app" ]] && ! diff -rq -x __pycache__ "$app/hydra_control" "$new/hydra_control" >/dev/null; then
    rm -rf "$app.previous"
    mv "$app" "$app.previous"
else
    rm -rf "$app"
fi
mv "$new" "$app"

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
