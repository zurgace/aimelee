#!/bin/sh
# AI-Melee for Linux (64-bit PCs), in one line:
#
#   curl -fsSL https://raw.githubusercontent.com/zurgace/aimelee/main/install.sh | sh
#
# Downloads the newest AI-Melee release into ~/.local/share/ai-melee: the game, the AI and a Python
# of its own, so nothing is installed system-wide and no password is asked. Adds AI-Melee to the app
# menu and the desktop, then opens it. Run the same line again to update: your settings, your disc
# and everything the AI downloaded on its first run are kept.
set -eu

URL="https://github.com/zurgace/aimelee/releases/latest/download/AI-Melee-Linux-x86_64.tar.gz"
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ai-melee"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\nAI-Melee: %s\n' "$*" >&2; exit 1; }

[ "$(uname -m)" = x86_64 ] || die "this download is for 64-bit Intel/AMD PCs (x86_64) only."

say "Downloading AI-Melee into $DIR ..."
mkdir -p "$DIR"
curl -fL --progress-bar "$URL" | tar -xz -C "$DIR" --strip-components=1 ||
    die "the download failed. Check your internet connection, then run the same line again."

if ! err=$(LD_LIBRARY_PATH="$DIR/game/lib" "$DIR/game/melee" --version 2>&1); then
    die "the game can't start on this system:
    $err
It needs a Linux from 2024 or newer (glibc 2.39), such as CachyOS, Arch, Fedora 40+, Ubuntu 24.04+
or Linux Mint 22+. If the message above names a missing library, install it and run the line again."
fi

PY="$DIR/python/bin/python3"
"$PY" "$DIR/ai-melee/launcher.py" --install >/dev/null
say "AI-Melee is installed: open it from your app menu (Games) or the desktop."
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    say "Opening it now. Choose your Melee disc with Change..., then press Play."
    nohup "$PY" "$DIR/ai-melee/launcher.py" >/dev/null 2>&1 &
fi
