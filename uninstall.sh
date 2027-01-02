#!/usr/bin/env bash
# Remove Hydra Control. Settings on the mouse, your mapping backup, profiles and macros are kept.
set -euo pipefail
main() {
    rm -rf "$HOME/.local/share/hydra-control" "$HOME/.local/share/hydra-control.previous"
    rm -f "$HOME/.local/bin/hydra-control" "$HOME/.local/share/applications/hydra-control.desktop" \
        "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
    sudo rm -f /etc/udev/rules.d/70-hydra-control.rules
    sudo udevadm control --reload-rules || true
    echo "Removed. Mapping backup, profiles and macros kept in ${XDG_CONFIG_HOME:-$HOME/.config}/hydra-control"
}

# In a function, because this file may be inside the folder it removes.
main
exit
