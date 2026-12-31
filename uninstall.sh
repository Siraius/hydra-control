#!/usr/bin/env bash
# Remove Hydra Control. Settings stored on the mouse and your mapping backup are kept.
set -euo pipefail
rm -rf "$HOME/.local/share/hydra-control"
rm -f "$HOME/.local/bin/hydra-control" "$HOME/.local/share/applications/hydra-control.desktop" \
    "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
sudo rm -f /etc/udev/rules.d/70-hydra-control.rules
sudo udevadm control --reload-rules
echo "Removed. Mapping backup kept in ${XDG_CONFIG_HOME:-$HOME/.config}/hydra-control"
