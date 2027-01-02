#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
unset PYTHONPATH
if [[ ${1:-} == --local && -f install.sh ]]; then
    exec bash install.sh --local
fi
for exe in app/hydra-control previous/hydra-control; do
    if [[ -f "$exe" ]]; then
        exec /usr/bin/python3 -I "$exe" --internal-update "$@"
    fi
done
if [[ -f app/release.py ]]; then
    exec /usr/bin/python3 -I app/release.py "$@"
elif [[ -f previous/release.py ]]; then
    exec /usr/bin/python3 -I previous/release.py "$@"
fi
exec /usr/bin/python3 -I release.py "$@"
