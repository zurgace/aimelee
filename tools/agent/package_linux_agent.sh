#!/usr/bin/env bash
# Turns upstream's Linux tarball (tools/package_linux.sh -> dist/melee-linux-x86_64.tar.gz) into
# dist/AI-Melee-Linux-x86_64.tar.gz, the download install.sh unpacks: the game in game/, the Python
# agent in ai-melee/ and AI-Melee's own Python in python/ (bundle_python.sh). The Windows zip's
# layout, so play.py and the launcher find everything the same way. No weights, disc images or
# Phillip files go in: play.py downloads Phillip and exports the weights on first run.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
BASE_TGZ="${1:-${DIST_DIR}/melee-linux-x86_64.tar.gz}"
OUT="${DIST_DIR}/AI-Melee-Linux-x86_64.tar.gz"
STAGE="${DIST_DIR}/ai-melee-linux-x86_64"
APP="${STAGE}/AI-Melee"

if [[ ! -f "${BASE_TGZ}" ]]; then
    echo "error: ${BASE_TGZ} not found; run tools/package_linux.sh first" >&2
    exit 1
fi

rm -rf "${STAGE}" "${OUT}"
mkdir -p "${APP}/game" "${APP}/ai-melee"
tar -xzf "${BASE_TGZ}" -C "${APP}/game" --strip-components=1
cp "${SCRIPT_DIR}"/*.py "${SCRIPT_DIR}/requirements.txt" "${SCRIPT_DIR}/slippi-requirements.txt" \
    "${ROOT_DIR}/platforms/linux/melee.png" "${APP}/ai-melee/"
"${SCRIPT_DIR}/bundle_python.sh" linux "${APP}"

# What install.sh will run: the game starts, and the launcher's Python has Tk and numpy.
LD_LIBRARY_PATH="${APP}/game/lib" "${APP}/game/melee" --version
"${APP}/python/bin/python3" -c "import tkinter, numpy"

tar -czf "${OUT}" -C "${STAGE}" AI-Melee
echo "=== ${OUT} ($(du -h "${OUT}" | cut -f1)) ==="
