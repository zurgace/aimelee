#!/usr/bin/env python3
"""Project+ live link: Brawl Online's Dolphin, booted offline, driven through its harness.

    python3 tools/agent/pplus_link.py               # boot P+ offline, print what was found, wait
    python3 tools/agent/pplus_link.py --iso brawl.iso --dolphin /path/to/project-plus-dolphin

P+ runs in Brawl Online's Dolphin (https://github.com/sarahkittyy/brawlonline.net), which its
launcher installs. That Dolphin has a control server (--harness-port: JSON lines over TCP on
127.0.0.1, protocol v1) to read memory, set pads and step frames; this is AI-Melee's own client
for it. AI-Melee ships none of Brawl Online, P+ or the disc.

What it finds by itself, reading the launcher's settings (never writing them):
  Dolphin   <Brawl Online>/netplay/usr/bin/project-plus-dolphin (Linux) or Dolphin.exe (Windows),
            or the launcher's own choice (Settings > Dolphin, PPO_DOLPHIN_PATH)
  card      P+'s SD card (the launcher's P+ build: <netplay>/User/Wii/sd.raw, without its plugin)
  boot      P+'s Netplay Launcher .dol beside it (the codeset Brawl Online's games run)
  disc      the launcher's Brawl disc (--iso to pick another; remembered in settings.json, "pplus")

Each run gets a throwaway Dolphin user folder: the launcher's Config and Wii NAND (the Brawl
save), never its Online folder (no account, nothing logs in), a reflink or copy of the card, port 2
as a Standard Controller only the harness drives, no replays written. Dolphin is killed when we
exit; the folder is deleted (--keep keeps it).
"""

import argparse
import configparser
import json
import os
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import play  # noqa: E402  (settings.json helpers; no numpy needed at import)
import pplus_state  # noqa: E402

WINDOWS = os.name == "nt"
PROTOCOL = 1
BUTTONS = ("A", "B", "X", "Y", "Z", "L", "R", "START", "DUP", "DDOWN", "DLEFT", "DRIGHT")
SIDEVICE_NONE, SIDEVICE_STANDARD = 0, 6
NEUTRAL = (128, 128)

Install = namedtuple("Install", "dolphin user card boot disc pplus_version")


class HarnessError(RuntimeError):
    pass


def say(msg):
    print(f"pplus: {msg}", flush=True)


def fail(msg):
    print(f"\npplus: {msg}\n", file=sys.stderr, flush=True)
    sys.exit(1)


# ---------------------------------------------------------------- finding Brawl Online


def brawl_online_dir(environ=os.environ, home=None, windows=WINDOWS):
    """The launcher's folder (Electron's userData for "Brawl Online")."""
    home = Path(home or Path.home())
    if windows:
        return Path(environ.get("APPDATA") or home / "AppData" / "Roaming") / "Brawl Online"
    return Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "Brawl Online"


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def find_install(saved, environ=os.environ, home=None, windows=WINDOWS):
    """Where Brawl Online's Dolphin, P+'s card and boot file and the disc are. `saved` is
    settings.json's "pplus" (--iso / --dolphin picked before), which wins. Paths may not exist:
    check_install says what's missing."""
    bo = brawl_online_dir(environ, home, windows)
    launcher = read_json(bo / "Settings")
    opts = launcher.get("settings") or {}
    netplay = Path(opts.get("gameFilesFolder") or bo / "netplay")
    exe = netplay / ("Dolphin.exe" if windows else "usr/bin/project-plus-dolphin")
    dolphin = (saved.get("dolphin") or (environ.get("PPO_DOLPHIN_PATH") or "").strip()
               or opts.get("netplayDolphinPath") or exe)
    # The launcher's P+ build: the plain P+ card (its online plugin goes on another copy).
    build = next((b for b in launcher.get("modBuilds") or []
                  if b.get("sdPath") and "Project+" in (b.get("name") or "")), {})
    user = netplay / "User"
    card = build.get("sdPath") or user / "Wii" / "sd.raw"
    boot = build.get("launcherPath") or user / "Launcher" / "Project+ Netplay Launcher.dol"
    disc = saved.get("iso") or opts.get("isoPath") or build.get("discPath")
    version = read_json(netplay / "pplus" / "pplus.json").get("version")
    return Install(Path(dolphin), user, Path(card), Path(boot), Path(disc) if disc else None, version)


def check_install(inst):
    """What's missing, as a sentence, or None."""
    for what, path, hint in (
            ("Brawl Online's Dolphin", inst.dolphin, "install Brawl Online (brawlonline.net) or pass --dolphin"),
            ("P+'s SD card", inst.card, "open Brawl Online once so it sets up P+"),
            ("P+'s boot file", inst.boot, "open Brawl Online once so it sets up P+"),
            ("the Brawl disc", inst.disc, "pass --iso with your NTSC-U Brawl disc image")):
        if path is None or not Path(path).is_file():
            return f"no {what}{f' at {path}' if path else ''}: {hint}"
    return None


# ---------------------------------------------------------------- the throwaway user folder


def runs_root(environ=os.environ, home=None, windows=WINDOWS):
    home = Path(home or Path.home())
    if windows:
        return Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "ai-melee" / "pplus"
    return Path(environ.get("XDG_CACHE_HOME") or home / ".cache") / "ai-melee" / "pplus"


def clone_file(src, dst):
    """A reflink (copy-on-write, instant on btrfs/XFS) where the filesystem has them, else a copy."""
    try:
        import fcntl
        with open(src, "rb") as s, open(dst, "wb") as d:
            fcntl.ioctl(d.fileno(), 0x40049409, s.fileno())  # FICLONE
        return "reflink"
    except (ImportError, OSError):
        shutil.copyfile(src, dst)
        return "copy"


def isolate_pads(ini_path, ports=(1, 2, 3)):
    """GCPadNew.ini with those ports bound to no device, so only the harness drives them."""
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    ini.read(ini_path, encoding="utf-8")
    for p in ports:
        ini[f"GCPad{p + 1}"] = {"Device": "Harness/0/None"}
    with open(ini_path, "w", encoding="utf-8") as f:
        ini.write(f)


def pid_alive(pid):
    if WINDOWS:  # os.kill(pid, 0) is no check there: 0 is CTRL_C_EVENT, sent to the whole console
        tasks = subprocess.run(["tasklist", "/NH", "/FI", f"PID eq {pid}"], capture_output=True).stdout
        return str(pid).encode() in tasks.split()
    try:
        os.kill(pid, 0)
    except (OSError, ValueError):
        return False
    return True


def clean_stale(root):
    """Remove run folders left by a run that died without cleaning up (its Dolphin is gone)."""
    for d in root.glob("pplus-*"):
        try:
            pid = int((d / "dolphin.pid").read_text())
        except (OSError, ValueError):
            pid = None
        if pid is None and time.time() - d.stat().st_mtime < 600:
            continue  # being set up right now by another run
        if pid is None or not pid_alive(pid):
            shutil.rmtree(d, ignore_errors=True)


def make_user(inst, root):
    """A fresh run folder with User/ in it: the launcher's Config and Wii NAND (Brawl's save),
    its card cloned, no Online folder (no user.json: nothing logs in). Returns (run, user, how)."""
    root.mkdir(parents=True, exist_ok=True)
    clean_stale(root)
    run = Path(tempfile.mkdtemp(prefix="pplus-", dir=root))
    user = run / "User"
    (user / "Config").mkdir(parents=True)
    if (inst.user / "Config").is_dir():
        shutil.copytree(inst.user / "Config", user / "Config", dirs_exist_ok=True)
    if (inst.user / "Wii").is_dir():
        shutil.copytree(inst.user / "Wii", user / "Wii",
                        ignore=lambda d, names: [n for n in names if n == "sd.raw"])
    (user / "Wii").mkdir(exist_ok=True)
    how = clone_file(inst.card, user / "Wii" / "sd.raw")
    isolate_pads(user / "Config" / "GCPadNew.ini")
    return run, user, how


def dolphin_command(inst, user, port, batch=True):
    """Brawl Online's Dolphin booting P+ offline from `user`, with the harness on `port`.
    -C sets this run's config layer only (nothing is saved)."""
    card = user / "Wii" / "sd.raw"
    config = {
        "Dolphin.Core.DefaultISO": inst.disc,  # the disc P+'s launcher .dol boots
        "Dolphin.General.WiiSDCardPath": card,
        "Dolphin.Core.WiiSDCard": "True",
        "Dolphin.Core.WiiSDCardEnableFolderSync": "False",
        "Dolphin.Core.SIDevice1": SIDEVICE_STANDARD,  # P2: the harness's pad
        "Dolphin.Core.SIDevice2": SIDEVICE_NONE,
        "Dolphin.Core.SIDevice3": SIDEVICE_NONE,
        "Dolphin.Online.SaveReplays": "False",       # else into the player's replay folder
        "Dolphin.Online.StreamGames": "False",
        "Dolphin.Online.OfflineInputDelay": "0",     # pads reach the game on the next read
        "Dolphin.Analytics.Enabled": "False",
        "Dolphin.Analytics.PermissionAsked": "True",
    }
    args = [str(inst.dolphin), "-u", str(user)]
    if batch:
        args.append("-b")  # no main window: the game's window only, closed when the game stops
    args += ["-e", str(inst.boot)]
    for key, value in config.items():
        if "=" in str(value):
            raise ValueError(f"Dolphin's -C cannot take a path with '=': {value}")
        args += ["-C", f"{key}={value}"]
    return args + ["--harness-port", str(port)]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _die_with_parent():
    """Linux: Dolphin gets SIGKILL if this process dies without closing it."""
    try:
        import ctypes
        ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass


# ---------------------------------------------------------------- the harness client


class Harness:
    """A client for the harness's JSON-lines protocol (v1). Requests in one batch() are sent
    together and answered in order: one round trip for all of them."""

    def __init__(self, port, host="127.0.0.1", timeout=30.0, proc=None):
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.sock = socket.create_connection((host, port), timeout=2)
                break
            except OSError as e:
                if proc is not None and proc.poll() is not None:
                    raise HarnessError(f"Dolphin exited (code {proc.returncode}) before its harness answered")
                if time.monotonic() > deadline:
                    raise HarnessError(f"no harness on {host}:{port} after {timeout:.0f} s ({e})")
                time.sleep(0.2)
        self.sock.settimeout(30)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.rfile = self.sock.makefile("rb")
        self.next_id = 0
        # A second client gets one error line and is closed: look before sending anything.
        if select.select([self.sock], [], [], 0.1)[0]:
            msg = self._read()
            self.close()
            raise HarnessError(f"the harness refused us: {msg.get('error') or msg}")
        version = self.call("ping").get("version")
        if version != PROTOCOL:
            self.close()
            raise HarnessError(f"harness protocol {version}, this client speaks {PROTOCOL}")

    def close(self):
        try:
            self.rfile.close()
            self.sock.close()
        except OSError:
            pass

    def _read(self):
        try:
            line = self.rfile.readline()
        except (OSError, socket.timeout) as e:
            raise HarnessError(f"harness connection: {e}") from e
        if not line:
            raise HarnessError("the harness closed the connection")
        try:
            return json.loads(line)
        except ValueError as e:
            raise HarnessError(f"not JSON from the harness: {line[:200]!r}") from e

    def batch(self, calls):
        """[(cmd, {args})] -> [result], one write and one read pass. All answers are read before
        an error is raised, so the stream stays in step."""
        ids, out = [], []
        for cmd, args in calls:
            self.next_id += 1
            ids.append((self.next_id, cmd))
            out.append(json.dumps({"id": self.next_id, "cmd": cmd, **args}))
        try:
            self.sock.sendall(("\n".join(out) + "\n").encode())
        except OSError as e:
            raise HarnessError(f"harness connection: {e}") from e
        results, errors = [], []
        for want, cmd in ids:
            msg = self._read()
            if msg.get("id") != want:
                raise HarnessError(f"answer {msg.get('id')} for request {want} ({cmd}): {msg}")
            if msg.get("ok"):
                results.append(msg.get("result") or {})
            else:
                results.append(None)
                errors.append(f"{cmd}: {msg.get('error')}")
        if errors:
            raise HarnessError("; ".join(errors))
        return results

    def call(self, cmd, **args):
        return self.batch([(cmd, args)])[0]

    def read_mem(self, addr, length):
        return bytes.fromhex(self.call("read_mem", addr=addr, len=length)["hex"])

    def read_many(self, ranges, then=()):
        """[(addr, len)] -> [bytes], plus the results of `then` (more (cmd, args)), in one trip."""
        res = self.batch([("read_mem", {"addr": a, "len": n}) for a, n in ranges] + list(then))
        return [bytes.fromhex(r["hex"]) for r in res[:len(ranges)]], res[len(ranges):]

    def status(self):
        return self.call("status")


def pad_args(port, buttons=(), main=NEUTRAL, c=NEUTRAL, l=0, r=0):  # noqa: E741
    """pad_set's arguments: buttons by name, sticks and triggers in raw 0-255 (128 = neutral)."""
    bad = [b for b in buttons if b not in BUTTONS]
    if bad:
        raise ValueError(f"unknown buttons {bad}")
    clamp = lambda v: max(0, min(255, int(v)))  # noqa: E731
    return {"port": port, "buttons": list(buttons), "main": [clamp(main[0]), clamp(main[1])],
            "c": [clamp(c[0]), clamp(c[1])], "l": clamp(l), "r": clamp(r)}


# P+ v3.2.1's stick, measured live on port 2 (x and y alike): value = offset * 0.010325 where
# offset = raw - 128, 0 for |offset| <= 27, +-1.0 from 97, the vector clamped to length 99.
# Melee's value is m / 80 with nothing below 23. The C-stick goes through the same law (it
# fires a one-frame smash from offset 52).
PPLUS_STICK_UNIT = 0.010325
MELEE_STICK_DEADZONE = 23
# P+ shields from analog L or R 45 (raw), and how deep changes nothing: there is no light
# shield. slippi-ai's shoulder is 0 or 43..140 (its TRIGGER_DEADZONE), so anything it means as
# a shield must reach 45.
PPLUS_TRIGGER_ON = 45
MELEE_TRIGGER_ON = 43


def melee_stick(m):
    """A Melee stick axis (-80..80, slippi-ai's units) as the raw 0-255 that gives P+ the same value."""
    mag = abs(int(m))
    if mag < MELEE_STICK_DEADZONE:
        return 128
    offset = min(97, max(28, round(mag / 80 / PPLUS_STICK_UNIT)))
    return 128 + offset if m > 0 else 128 - offset


def melee_trigger(m):
    """A Melee analog trigger (0..140) as P+'s raw 0-255: off, or a press that shields."""
    return 0 if m < MELEE_TRIGGER_ON else max(int(m), PPLUS_TRIGGER_ON)


# ---------------------------------------------------------------- the run


class Link:
    """P+ booted offline with the harness connected: `with Link(install) as link: link.h.call(...)`."""

    def __init__(self, inst, keep=False, batch=True, audio=True, root=None):
        self.inst, self.keep, self.batch, self.audio = inst, keep, batch, audio
        self.root = Path(root) if root else runs_root()
        self.proc = self.h = self.run = self.watch = None

    def __enter__(self):
        self.run, self.user, how = make_user(self.inst, self.root)
        say(f"run folder {self.run} (card: {how})")
        if not WINDOWS:  # Dolphin's MemoryWatcher is built on Linux and macOS only
            self.watch = pplus_state.Watcher(pplus_state.write_locations(self.user))
        port = free_port()
        env = dict(os.environ)
        env.pop("PPR_HARNESS_PORT", None)
        # Dolphin runs on X11 (xcb) even in a Wayland session; EGL_PLATFORM=wayland (set by some
        # desktop apps for their children) makes its OpenGL backend crash in NVIDIA's EGL.
        env.pop("EGL_PLATFORM", None)
        if self.audio:
            env["PPR_HARNESS_AUDIO"] = "1"  # the harness mutes the game unless told not to
        self.log = open(self.run / "dolphin.out", "wb")
        self.proc = subprocess.Popen(dolphin_command(self.inst, self.user, port, self.batch), env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     preexec_fn=None if WINDOWS else _die_with_parent)
        (self.run / "dolphin.pid").write_text(str(self.proc.pid))
        try:
            self.h = Harness(port, proc=self.proc, timeout=60)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.watch is not None:
            self.watch.close()
            self.watch = None
        if self.h is not None:
            try:
                self.h.call("quit")
            except HarnessError:
                pass
            self.h.close()
            self.h = None
        if self.proc is not None:
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
            self.proc = None
            self.log.close()
        if self.run is not None and not self.keep:
            shutil.rmtree(self.run, ignore_errors=True)
            self.run = None

    def dolphin_log(self, tail=4000):
        try:
            return (self.run / "dolphin.out").read_text(errors="replace")[-tail:]
        except (OSError, TypeError):
            return ""


def resolve(args):
    """settings.json's "pplus" updated from --iso / --dolphin, then the install found."""
    settings = play.load_settings()
    saved = settings.setdefault("pplus", {})
    for key, value in (("iso", args.iso), ("dolphin", args.dolphin)):
        if value:
            if not Path(value).is_file():
                fail(f"no file at {value}")
            saved[key] = str(Path(value).resolve())
    if args.iso or args.dolphin:
        play.save_settings(settings)
    inst = find_install(saved)
    missing = check_install(inst)
    if missing:
        fail(missing)
    return inst


def add_args(ap):
    ap.add_argument("--iso", help="your Brawl disc image (default: Brawl Online's; remembered)")
    ap.add_argument("--dolphin", help="Brawl Online's Dolphin (default: the launcher's; remembered)")
    ap.add_argument("--keep", action="store_true", help="keep the run folder (logs, NAND) afterwards")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_args(ap)
    args = ap.parse_args(argv)
    inst = resolve(args)
    for k, v in inst._asdict().items():
        say(f"{k:13} {v}")
    with Link(inst, keep=args.keep) as link:
        st = link.h.status()
        say(f"harness up: {st.get('state')}, game {st.get('game_id') or '-'}; close the game window to stop")
        while link.proc.poll() is None:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
