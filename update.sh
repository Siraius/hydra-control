#!/usr/bin/env bash
# Get the latest code, test it, and install it only if the tests pass.
#   update.sh           download, test, install
#   update.sh --local   test and install what is in this folder, without downloading
#   update.sh --undo    switch back to the previously installed version
#   update.sh --auto    what the app runs by itself; see automatic() for its exit codes
set -euo pipefail
unset PYTHONPATH  # the app's own, when it started this

app="$HOME/.local/share/hydra-control"
config="${XDG_CONFIG_HOME:-$HOME/.config}/hydra-control"
skip="$config/skipped-update"  # a version that failed its tests or was undone

main() {
    cd "$(dirname "$(readlink -f "$0")")"
    if [[ $EUID -eq 0 ]]; then
        echo "Run this as your normal user, not with sudo." >&2
        exit 1
    fi
    mkdir -p "$config"
    exec 9>"$config/update.lock"
    if ! flock -n 9; then
        [[ "${1:-}" == --auto ]] && exit 0
        echo "Another update is running. Waiting for it…"
        flock 9
    fi
    case "${1:-}" in
        --auto) automatic; return ;;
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
    have_packages || sudo pacman -S --needed --noconfirm pyside6 qt6-svg python-pytest diffutils
    echo "Testing on a simulated mouse…"
    if ! run_tests .; then
        echo >&2
        echo "The tests failed, so nothing was installed. Your current version still works." >&2
        exit 1
    fi
    bash install.sh
    rm -f "$skip"
    echo "If the app is open, close and reopen it."
}

have_packages() {
    /usr/bin/python3 -c 'import pytest, PySide6.QtWidgets, PySide6.QtSvg' 2>/dev/null \
        && command -v cmp >/dev/null
}

run_tests() {
    (cd "$1" && QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m pytest -q -p no:cacheprovider tests)
}

# Exit codes: 0 nothing to do, 10 updated, 11 waiting because of your own changes,
# 12 the tests failed, 13 needs your password, 14 no access, 15 offline.
automatic() {
    local errors new
    export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes" LC_ALL=C.UTF-8
    if ! errors=$(timeout 60 git fetch --quiet 2>&1); then
        echo "$errors"
        if [[ -z "$errors" ]] || grep -qiE \
            'resolve host|connect to|network|unreachable|timed out|connection' <<<"$errors"; then
            exit 15
        fi
        exit 14
    fi
    new=$(git rev-parse '@{upstream}')
    if [[ "$new" == "$(cat "$app/commit" 2>/dev/null)" || "$new" == "$(cat "$skip" 2>/dev/null)" ]]; then
        exit 0
    fi
    if [[ -n "$(git status --porcelain --untracked-files=no)" ]] \
        || ! git merge-base --is-ancestor HEAD "$new"; then
        exit 11
    fi

    # Test a separate copy, so this folder only changes once the update is known to work.
    copy=$(mktemp -d)
    trap 'rm -rf "$copy"' EXIT
    git archive "$new" | tar x -C "$copy"
    if ! have_packages || ! cmp -s "$copy/packaging/70-hydra-control.rules" \
        /etc/udev/rules.d/70-hydra-control.rules; then
        exit 13
    fi
    if ! run_tests "$copy"; then
        echo "$new" > "$skip"
        exit 12
    fi
    git merge --quiet --ff-only "$new" || exit 11
    cp -R "$app/hydra_control" "$copy/before"
    bash install.sh
    diff -rq -x __pycache__ "$copy/before" "$app/hydra_control" >/dev/null || exit 10
}

undo() {
    if [[ ! -d "$app.previous" ]]; then
        echo "There is no previous version to go back to." >&2
        exit 1
    fi
    # Otherwise the app would install it again by itself.
    cat "$app/commit" > "$skip" 2>/dev/null || true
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
