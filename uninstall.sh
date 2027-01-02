#!/usr/bin/env bash
# Remove Hydra Control. Settings on the mouse, your mapping backup, profiles and macros are kept.
set -euo pipefail
main() {
    local root="$HOME/.local/share/hydra-control"
    rm -rf "$root/app" "$root/previous" "$root/logs"
    rm -f "$root/update.sh" "$root/uninstall.sh" "$root/config/update.lock" "$root/config/skipped-update"
    if [[ -L "$root/hydra_control" ]]; then rm -f "$root/hydra_control"; fi
    rmdir "$root/config" "$root/backups" "$root" 2>/dev/null || true
    rm -f "$HOME/.local/bin/hydra-control" "$HOME/.local/share/applications/hydra-control.desktop" \
        "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
    sudo rm -f /etc/udev/rules.d/70-hydra-control.rules
    sudo udevadm control --reload-rules || true
    echo "Removed. Saved data, if any, remains in $root/config and $root/backups."
}

# In a function, because this file may be inside the folder it removes.
main
exit
