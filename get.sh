#!/usr/bin/env bash
# Download and install Hydra Control, or update it if it's already here:
#   curl -fsSL https://raw.githubusercontent.com/Siraius/hydra-control/main/get.sh | bash
set -euo pipefail

main() {
    local url="${HYDRA_SOURCE:-https://github.com/Siraius/hydra-control.git}"
    local home="$HOME/.local/share/hydra-control-source" known
    if [[ $EUID -eq 0 ]]; then
        echo "Run this as your normal user, not with sudo." >&2
        exit 1
    fi
    if ! command -v pacman >/dev/null; then
        echo "Hydra Control needs CachyOS or another Arch-based system." >&2
        exit 1
    fi
    command -v git >/dev/null || sudo pacman -S --needed --noconfirm git

    # An app installed from another folder keeps using that one.
    known=$(cat "$HOME/.local/share/hydra-control/source" 2>/dev/null || true)
    if [[ -n "$known" && -e "$known/.git" ]]; then
        home="$known"
    fi
    if [[ -e "$home/.git" ]]; then
        echo "Hydra Control is already in $home. Updating it."
        bash "$home/update.sh"
    else
        git clone --quiet "$url" "$home"
        bash "$home/install.sh"
    fi
}

# In a function, so a download that gets cut off does nothing at all. The empty input
# keeps programs started here from reading the rest of this script.
main </dev/null
