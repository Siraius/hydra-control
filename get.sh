#!/usr/bin/env bash
set -euo pipefail
main() {
    if [[ $EUID -eq 0 ]] || ! command -v pacman >/dev/null; then
        echo "Run as a normal user on CachyOS or another Arch-based system." >&2
        exit 1
    fi
    [[ -x /usr/bin/python3 ]] || sudo pacman -S --needed --noconfirm python
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    curl --proto '=https' --proto-redir '=https' -fsSL --max-time 60 \
        https://raw.githubusercontent.com/Siraius/hydra-control/main/release.py -o "$tmp/release.py"
    /usr/bin/python3 -I "$tmp/release.py"
}
main </dev/null
