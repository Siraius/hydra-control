#!/usr/bin/env bash
# Install Naga Tuner for the current user. Uses sudo only for pyside6 and the udev rule.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [[ $EUID -eq 0 ]]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
fi
app="$HOME/.local/share/naga-tuner"
bin="$HOME/.local/bin"

if ! /usr/bin/python3 -c 'import PySide6.QtWidgets' 2>/dev/null; then
    sudo pacman -S --needed pyside6
fi
sudo install -Dm644 packaging/70-naga-tuner.rules /etc/udev/rules.d/70-naga-tuner.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --action=add --subsystem-match=hidraw

mkdir -p "$app/naga_tuner" "$bin" "$HOME/.local/share/applications"
install -m644 naga_tuner/*.py "$app/naga_tuner/"
printf '#!/bin/sh\nPYTHONPATH="%s" exec /usr/bin/python3 -m naga_tuner "$@"\n' "$app" > "$bin/naga-tuner"
chmod 755 "$bin/naga-tuner"
sed "s|^Exec=.*|Exec=\"$bin/naga-tuner\"|" packaging/naga-tuner.desktop \
    > "$HOME/.local/share/applications/naga-tuner.desktop"
echo "Installed. Open Naga Tuner from your app menu, or run: $bin/naga-tuner"
