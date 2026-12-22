#!/usr/bin/env bash
# Puts a Python of AI-Melee's own into <folder>/python, so the downloads need no Python installed:
# python-build-standalone's CPython 3.12 (it has Tk, for the launcher window), numpy (the 2017
# agents) and uv (play.py sets up slippi-ai and exports the 2017 agents with it, and finds it
# beside this Python). AI-Melee.exe and install.sh run it.
#
#   tools/agent/bundle_python.sh windows|linux <folder>
#
# Needs curl, tar, sha256sum and python3 with pip (for "pip download"; $PYTHON to use another).
set -euo pipefail

PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20261210"
NUMPY="numpy==2.5.3"  # slippi-requirements.txt's
UV="uv==0.13.14"

case "${1:-}" in
    windows)
        tgz="cpython-3.12.16+20261210-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
        sha="5039be67784d9dbe0f4b91bca9a7031d1b0ad3b79cf36ce5798553fbdc3b41bb"
        platforms=(--platform win_amd64)
        site="Lib/site-packages"
        bin="."
        ;;
    linux)
        tgz="cpython-3.12.16+20261210-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
        sha="05c0406598a6c779949accd76e08e45a324791d461a3770c6966c07030b5718d"
        platforms=(--platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64)
        site="lib/python3.12/site-packages"
        bin="bin"
        ;;
    *)
        echo "usage: $0 windows|linux <folder>" >&2
        exit 2
        ;;
esac
dest="${2:?usage: $0 windows|linux <folder>}"

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
curl -fsSL "${PBS}/${tgz}" -o "${work}/python.tar.gz"
echo "${sha}  ${work}/python.tar.gz" | sha256sum -c --quiet -
rm -rf "${dest}/python"
tar -xzf "${work}/python.tar.gz" -C "${dest}"  # makes python/
py="${PYTHON:-python3}"
"${py}" -m pip download -q --only-binary=:all: --no-deps --python-version 3.12 "${platforms[@]}" \
    "${NUMPY}" "${UV}" -d "${work}/wheels"
# Python's own unzip: GitHub's Windows runners no longer have the command.
"${py}" -m zipfile -e "${work}"/wheels/numpy-*.whl "${dest}/python/${site}"
# uv's wheel carries the uv binaries as scripts: they go beside python(.exe).
"${py}" -m zipfile -e "${work}"/wheels/uv-*.whl "${work}/uv"
cp "${work}"/uv/uv-*.data/scripts/* "${dest}/python/${bin}/"
chmod +x "${dest}/python/${bin}"/uv*
echo "bundle_python: ${dest}/python ($(du -sh "${dest}/python" | cut -f1))"
