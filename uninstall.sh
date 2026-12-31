#!/usr/bin/env bash
# Remove Naga Tuner. Settings stored on the mouse and your mapping backup are kept.
set -euo pipefail
rm -rf "$HOME/.local/share/naga-tuner"
rm -f "$HOME/.local/bin/naga-tuner" "$HOME/.local/share/applications/naga-tuner.desktop"
sudo rm -f /etc/udev/rules.d/70-naga-tuner.rules
sudo udevadm control --reload-rules
echo "Removed. Mapping backup kept in ${XDG_CONFIG_HOME:-$HOME/.config}/naga-tuner"
