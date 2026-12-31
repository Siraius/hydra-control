#!/usr/bin/env bash
# Install Hydra Control for the current user. Uses sudo only for pyside6 and the udev rule.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [[ $EUID -eq 0 ]]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
fi
app="$HOME/.local/share/hydra-control"
bin="$HOME/.local/bin"

if ! /usr/bin/python3 -c 'import PySide6.QtWidgets, PySide6.QtSvg' 2>/dev/null; then
    sudo pacman -S --needed pyside6 qt6-svg
fi
sudo install -Dm644 packaging/70-hydra-control.rules /etc/udev/rules.d/70-hydra-control.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --action=add --subsystem-match=hidraw

# Version 0.1 was called Naga Tuner: carry over its mapping backup, then remove it.
config="${XDG_CONFIG_HOME:-$HOME/.config}"
if [[ -f "$config/naga-tuner/original-buttons.json" && ! -e "$config/hydra-control/original-buttons.json" ]]; then
    install -Dm644 "$config/naga-tuner/original-buttons.json" "$config/hydra-control/original-buttons.json"
fi
rm -rf "$HOME/.local/share/naga-tuner"
rm -f "$HOME/.local/bin/naga-tuner" "$HOME/.local/share/applications/naga-tuner.desktop"
sudo rm -f /etc/udev/rules.d/70-naga-tuner.rules

mkdir -p "$app/hydra_control" "$bin" "$HOME/.local/share/applications"
install -m644 hydra_control/*.py hydra_control/*.svg "$app/hydra_control/"
install -Dm644 hydra_control/hydra-control.svg \
    "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
printf '#!/bin/sh\nPYTHONPATH="%s" exec /usr/bin/python3 -m hydra_control "$@"\n' "$app" > "$bin/hydra-control"
chmod 755 "$bin/hydra-control"
sed "s|^Exec=.*|Exec=\"$bin/hydra-control\"|" packaging/hydra-control.desktop \
    > "$HOME/.local/share/applications/hydra-control.desktop"
echo "Installed. Open Hydra Control from your app menu, or run: $bin/hydra-control"
