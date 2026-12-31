#!/usr/bin/env bash
# Get the latest code, test it, and install it only if the tests pass.
#   update.sh           download, test, install
#   update.sh --local   test and install what is in this folder, without downloading
#   update.sh --undo    switch back to the previously installed version
set -euo pipefail

main() {
    cd "$(dirname "$(readlink -f "$0")")"
    if [[ $EUID -eq 0 ]]; then
        echo "Run this as your normal user, not with sudo." >&2
        exit 1
    fi
    case "${1:-}" in
        --undo) undo; return ;;
        ""|--local) ;;
        *) echo "Usage: update.sh [--local | --undo]" >&2; exit 2 ;;
    esac

    if [[ "${1:-}" != --local ]]; then
        echo "Getting the latest version…"
        if ! git pull --ff-only; then
            echo >&2
            echo "Could not download the update (see above). Nothing was installed, and your" >&2
            echo "files are untouched. To install this folder as it is: bash update.sh --local" >&2
            exit 1
        fi
    fi

    /usr/bin/python3 -c 'import pytest' 2>/dev/null || sudo pacman -S --needed python-pytest
    /usr/bin/python3 -c 'import PySide6.QtWidgets, PySide6.QtSvg' 2>/dev/null \
        || sudo pacman -S --needed pyside6 qt6-svg
    echo "Testing on a simulated mouse (up to a minute)…"
    if ! QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m pytest -q -p no:cacheprovider tests; then
        echo >&2
        echo "The tests failed, so nothing was installed. Your current version still works." >&2
        exit 1
    fi
    bash install.sh
    echo "If the app is open, close and reopen it."
}

undo() {
    local app="$HOME/.local/share/hydra-control"
    if [[ ! -d "$app.previous" ]]; then
        echo "There is no previous version to go back to." >&2
        exit 1
    fi
    rm -rf "$app.swap"
    mv "$app" "$app.swap"
    mv "$app.previous" "$app"
    mv "$app.swap" "$app.previous"
    echo "Switched to version $("$HOME/.local/bin/hydra-control" --version). Run this again to switch back."
    echo "If the app is open, close and reopen it."
}

# In a function, so the download can replace this file while it runs.
main "$@"
exit
