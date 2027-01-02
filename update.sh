#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
unset PYTHONPATH
if [[ ${1:-} == --local && -f install.sh ]]; then
    exec bash install.sh --local
fi
exec /usr/bin/python3 -I release.py "$@"
