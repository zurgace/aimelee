#!/usr/bin/env python3
"""AI-Melee's launcher: a small window to start play.py without a terminal.

    python3 tools/agent/launcher.py              open the launcher
    python3 tools/agent/launcher.py --install    add AI-Melee to the app menu and the desktop
    python3 tools/agent/launcher.py --uninstall  remove those shortcuts again

On Windows, double-click AI-Melee.exe in the AI-Melee folder (no console
window); the launcher's "Add desktop shortcut" button, or --install, puts
AI-Melee on the desktop and in the Start menu.

The window offers play.py's common options (which AI, P2's random character,
tournament random stages, the disc) and remembers them in settings.json.
Play runs play.py and shows its progress -- first-run setup, "AI ready", who
plays P2 -- while the game is open; the full log is one click away and in
ai-melee.log beside this file. Closing the game brings the launcher back.

Needs Tk (the downloads' own Python has it; from source on Arch/CachyOS:
sudo pacman -S tk). play.py keeps working from a terminal as before.
"""

import argparse
import importlib.util
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAY = HERE / "play.py"
LOG = HERE / "ai-melee.log"
WINDOWS = os.name == "nt"
# The icon: beside this file in the Windows download, in platforms/ in a checkout.
ICON = next((p for p in (HERE / "melee.png", ROOT / "platforms" / "linux" / "melee.png") if p.exists()),
            ROOT / "platforms" / "linux" / "melee.png")
ICO = next((p for p in (HERE / "melee.ico", ROOT / "platforms" / "windows" / "melee.ico") if p.exists()),
           HERE / "melee.ico")
APP_ID = "ai-melee"
BUNDLE = HERE.parent  # the AI-Melee folder, in the Windows download
EXE = BUNDLE / "AI-Melee.exe"
CREATE_NO_WINDOW = 0x08000000  # Windows: run play.py (and what it starts) without a console window
sys.path.insert(0, str(HERE))

import controller  # noqa: E402
import play  # noqa: E402  (no numpy needed at import)
import tmce  # noqa: E402

TMCE = HERE / "tmce.py"
PPLUS_TRAIN = HERE / "pplus_train.py"

BRAINS = [
    ("auto", "Best available (newer Phillip, 2017 agents for the rest)"),
    ("slippi", "Newer Phillip only (slippi-ai)"),
    ("classic", "2017 agents only"),
]
GAMES = [("melee", "Melee"), ("pplus", "Project+ (in Brawl Online's Dolphin)")]
PPLUS_CHARACTERS = list(play.PPLUS_CHARACTERS.items())
DEFAULTS = {"brain": "auto", "p2_pick": True, "legal_stages": True, "gomi": False, "box": False,
            "game": "melee", "pplus_character": "random"}


# ---------------------------------------------------------------- pure parts

def load_options(settings, environ=os.environ, windows=WINDOWS):
    """The launcher's choices from settings.json, plus the disc: the one
    remembered there, else $MELEE_DISC (a desktop launch does not see a
    shell's variables, so it is remembered from then on), else Slippi Launcher's."""
    opts = dict(DEFAULTS)
    opts.update({k: v for k, v in settings.get("launcher", {}).items() if k in DEFAULTS})
    for key, choices in (("brain", BRAINS), ("game", GAMES), ("pplus_character", PPLUS_CHARACTERS)):
        if opts[key] not in {value for value, _ in choices}:
            opts[key] = DEFAULTS[key]
    if windows:  # no Project+ there: Windows builds of Dolphin lack MemoryWatcher (PPLUS.md)
        opts["game"] = "melee"
    discs = (settings.get("disc"), environ.get("MELEE_DISC"), play.slippi_disc(environ, windows))
    opts["disc"] = next((d for d in discs if d and Path(d).is_file()), None)
    replays = settings.get("gomi_replays")
    opts["replays"] = replays if replays and Path(replays).exists() else None
    pplus = (settings.get("pplus_replays"), Path.home() / "Brawl Online")    # where Brawl Online keeps them
    opts["pplus_replays"] = next((str(d) for d in pplus if d and Path(d).is_dir()), None)
    return opts


def store_options(settings, opts):
    settings["launcher"] = {k: opts[k] for k in DEFAULTS}
    if opts.get("disc"):
        settings["disc"] = str(Path(opts["disc"]).resolve())
    if opts.get("replays"):
        settings["gomi_replays"] = str(Path(opts["replays"]).resolve())
    if opts.get("pplus_replays"):
        settings["pplus_replays"] = str(Path(opts["pplus_replays"]).resolve())
    return settings


def play_args(opts):
    """play.py's command-line arguments for the launcher's choices."""
    if opts.get("game") == "pplus":  # its own disc and Dolphin come from Brawl Online's launcher
        return ["--game", "pplus", "--character", opts["pplus_character"]] + (["--gomi"] if opts["gomi"] else [])
    args = ["--brain", opts["brain"],
            "--p2-pick", "on" if opts["p2_pick"] else "off",
            "--random-stages", "legal" if opts["legal_stages"] else "all"]
    if opts.get("gomi"):
        args.append("--gomi")
    args += ["--box-controller", "on" if opts.get("box") else "off"]
    if opts.get("disc"):
        args = ["--iso", str(opts["disc"])] + args
    return args


def gomi_text(pplus, can_play):
    """The Gomihyu checkbox's text: who she plays in the chosen game, or why she can't."""
    if not pplus:
        return "Gomihyu takes over P2, as Mario, Fox or Falco (needs Ollama with gemma4:e4b)"
    if can_play:
        return "Gomihyu takes over P2, as Falco (her network trained on your P+ replays)"
    return "Gomihyu can't play Project+ until you train her P+ Falco below. The newer Phillip plays"


_STAMP = re.compile(r"^\[\s*[\d.]+\]\s*")  # the game's own log lines carry a timestamp


def status_for(line, brain="auto"):
    """(slot, text) for a log line worth showing in the status list, else
    None. A later line replaces an earlier one in the same slot."""
    line = _STAMP.sub("", line.strip())
    rules = [
        ("play: downloading Phillip", "setup", "Downloading Phillip's 2017 agents (first time only)..."),
        ("play: exporting", "setup", "Converting the 2017 agents (first time only: a few minutes)..."),
        ("play: setting up the newer Phillip", "setup",
         "Setting up the newer Phillip (first time only: several minutes, about 2.5 GB)..."),
        ("play: downloading slippi-ai", "setup", "Downloading the newer Phillip's model (first time only)..."),
        ("play: Gomi's P+ Falco isn't trained yet", "gomi",
         "Gomihyu can't play Project+ yet (her P+ Falco isn't trained), so the newer Phillip plays"),
        ("play: timing", "setup", "Timing the model on this computer (first time only)..."),
        ("play: slippi-ai is not available", "model",
         "The newer Phillip couldn't be set up, so the 2017 agents play (Show log says why)"),
        ("slippi: model ready", "ai", "AI ready: pick your characters and play"),
        ("slippi: Gomihyu's Falco ready", "ai", "AI ready: pick your characters and play"),
        ("agent: client dropped", "ai", "The AI disconnected; it restarts by itself..."),
        ("play: agent exited", "ai", "The AI stopped; restarting it..."),
    ]
    for prefix, slot, text in rules:
        if line.startswith(prefix):
            return slot, text
    gomi = brain == "pplus-gomi"
    m = re.match(r"pplus: model (\S+) ready .*; the AI plays (\w+) on P(\d)", line)
    if m:
        who = "Gomihyu" if gomi else f"The newer Phillip ({m.group(1)})"
        return "model", f"{who} plays {m.group(2)} on P{m.group(3)}"
    m = re.match(r"pplus: the AI now plays (\w+) on P(\d)", line)
    if m:
        return "model", f"{'Gomihyu' if gomi else 'The newer Phillip'} plays {m.group(1)} on P{m.group(2)}"
    if line.startswith("pplus: run folder"):
        return "game", "Project+ is starting in Brawl Online's Dolphin. Close its window to stop."
    if line.startswith("pplus: AI ready"):
        return "ai", ("AI ready: pick your character on P1 and a stage, then play. To change the AI's character, "
                      "press A on its token, then on another fighter")
    m = re.match(r"pplus: (\w[\w .]*): slippi-ai plays (P\d) vs (.+)$", line)
    if m:
        who = "Gomihyu" if gomi else "the newer Phillip"
        return "match", f"This match: {who} plays {m.group(1)} ({m.group(2)}) vs {m.group(3)}"
    m = re.match(r"pplus: match over: (.+?); ", line)
    if m:
        return "result", "Last match: " + m.group(1)
    m = re.match(r"pplus: (no AI plays .+|P\+ stage .+)$", line)
    if m:
        return "match", m.group(1)
    if line.startswith("tmce: applying the TM-CE patch"):
        return "setup", "Applying TM-CE's patch to your disc (first time only)..."
    if line.startswith("tmce: TM-CE in "):
        return "game", "Training Mode (TM-CE) is running in Dolphin. Close Dolphin to come back."
    if line.startswith("play: agents: "):
        return "agents", "2017 agents: " + line[len("play: agents: "):]
    m = re.match(r"play: slippi-ai type: .*?characters: (.*)$", line)
    if m:
        return "model", "Newer Phillip plays: " + m.group(1)
    if line.startswith("play: ") and " with " in line and "; disc " in line:
        return "game", "Game running. Press Esc or close the game window to stop."
    if line.startswith("agent: client connected"):
        if brain in ("classic", "gomi"):
            return "ai", "AI ready: pick your characters and play"
        return "ai", "Loading the AI model..."
    m = re.match(r"gomi: Gomihyu plays (\w+) vs (.+?) \(", line)
    if m:
        return "match", f"This match: Gomihyu plays {m.group(1)} vs {m.group(2)}"
    m = re.match(r"gomi: Gomihyu's (\w+) vs (.+?) is the network trained on (.+?)'s replays", line)
    if m:
        return "match", f"This match: {m.group(1)} vs {m.group(2)}, played like {m.group(3)}; Gomi watches"
    m = re.match(r"play: her Falco is the network trained on (.+?)'s replays \((.+?)\)", line)
    if m:
        return "gomi", f"Her Falco plays like {m.group(1)} (trained on {m.group(2)})"
    m = re.match(r"agent: (Gomihyu doesn't play .+?);", line)
    if m:
        return "match", "This match: " + m.group(1) + " (pick Mario, Fox or Falco for P2)"
    m = re.match(r'gomi: (?:Gomi|after the match): "(.+)"$', line)
    if m:
        return "gomi", f'Gomi: "{m.group(1)}"'
    if line.startswith("play: Gomihyu plays Mario, Fox and Falco on her rules"):
        return "gomi", "Gomihyu: Ollama isn't answering, so she plays on her rules (see log)"
    m = re.match(r"gomi: (\d+) of her Discord posts are still waiting", line)
    if m:
        return "discord", f"Discord: {m.group(1)} of her posts are waiting. Is her gomihyu bot running?"
    if line.startswith("gomi: sent the match to her Discord bot"):
        return "discord", "Discord: match sent to her bot (she posts when the session is over, or on GG)"
    if line.startswith("play: Gomihyu is finishing her thoughts"):
        return "game", "Game closed; Gomi is finishing her thoughts about the session..."
    m = re.match(r"gomi: session over: (\d+) match", line)
    if m:
        return "discord", f"Discord: session over ({m.group(1)} played); her bot posts about it now"
    m = re.match(r"gomi: match over: (.+)$", line)
    if m:
        return "result", "Gomihyu " + m.group(1)
    m = re.match(r'gomi: (?:next match she works on|practising this match): "(.+?)" \(', line)
    if m:
        return "goal", f'Gomi is working on: "{m.group(1)}"'
    m = re.match(r"gomi: her practice: (.+)$", line)
    if m:
        return "goal", "Her practice: " + m.group(1)
    m = re.match(r"agent: P(\d) opens as (.+?) \(", line)
    if m:
        return "match", f"P{m.group(1)} opens as {m.group(2)}"
    m = re.match(r"slippi: (.+: slippi-ai plays P\d)$", line)
    if m:
        return "match", "This match: " + m.group(1).replace("slippi-ai", "the newer Phillip")
    m = re.match(r"(?:agent|slippi): (no (?:Phillip agent|AI) plays .+?);", line)
    if m:
        return "match", "This match: " + m.group(1)
    m = re.match(r"agent: ([A-Z][\w .&]+): (?:no Phillip agent, .+ stands in|[\w/]+)$", line)
    if m and "slippi-ai" not in line:
        return "match", "This match: the 2017 agent plays " + m.group(1)
    return None


def gomi_dir(environ=os.environ):
    return Path(environ.get("GOMI_DIR") or HERE / "gomi")


def duration(minutes):
    """'45 min', or '6 h 20 min' past an hour."""
    minutes = max(0, round(minutes))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def paused_training(gomi, pplus=False):
    """gomi_train.py's saved progress when a run can be picked up (paused, or cut off), else None. For
    Project+ (pplus_train.py), its two parts': her Falco's, else the P+ base's; "part" says which."""
    import gomi_train

    if not pplus:
        return gomi_train.read_progress(gomi)
    for part, name in ((2, "falco-pplus"), (1, "pplus")):
        progress = gomi_train.read_progress(gomi, name)
        if progress:
            return dict(progress, part=part)
    return None


def train_button_text(gomi, pplus=False):
    return "Resume training" if paused_training(gomi, pplus) else "Train on my replays"


def model_info(gomi, name):
    """A trained network's model.json (whose, how many games, the error before and now), {} without one."""
    import json

    try:
        return json.loads((Path(gomi) / name / "model.json").read_text())
    except (OSError, ValueError):
        return {}


def trained_text(gomi, pplus=False):
    """The launcher's line on her Falco trained on the user's replays (gomi_train.py, pplus_train.py)."""
    progress = paused_training(gomi, pplus)
    if progress:
        step, steps = progress["step"], progress["steps"]
        left = (steps - step) * progress.get("seconds_per_step", 0) / 60
        part = f"part {progress['part']} of 2 " if pplus else ""
        return (f"{part}paused at {step / steps:.0%} (step {step}/{steps}), about {duration(left)} left: "
                "Resume training picks up there")
    info = model_info(gomi, "falco-pplus" if pplus else "falco")
    if not info:
        return ("not trained yet, so she can't play Project+ (it takes hours, and you can pause it)" if pplus
                else "not trained yet: she plays Falco on her own rules")
    who = info.get("name") or info.get("player") or "you"
    text = f"plays like {who} ({info.get('games', '?')} games"
    if info.get("base_loss") and info.get("loss") is not None:
        text += f", {1 - info['loss'] / info['base_loss']:.0%} closer"
    return text + ")" + ("" if info.get("done") else "; more training helps")


TRAIN_QUIET_S = 120      # no line from the trainer for this long: the launcher says so


def train_progress(line):
    """(step, steps, minutes left) from one of gomi_train.py's progress lines, else None."""
    m = re.match(r"gomi-train: step (\d+)/(\d+)\b.*?about (\d+) min to go", line)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


# TensorFlow's start-up lines, printed before anything can quiet them: information only (its info level,
# the note before its logger starts, and its deprecation notes), never an error.
TF_CHATTER = re.compile(r"^(I\d{4} \d+:\d+:\d+\.\d+ +\d+ \S+\] |WARNING: All log messages before absl::InitializeLog"
                        r"|WARNING:tensorflow:From |$)")


def clock(seconds):
    seconds = int(seconds)
    h, m, s = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def training_text(progress, last, running_s, quiet_s, pausing=False, part=None):
    """The live line while she trains: how far, how long it has run, and whether it has gone quiet.
    `progress`: train_progress's latest, or None; `last`: the trainer's latest message; `part`: "part 1
    of 2" in Project+."""
    if pausing:
        where = f" at {progress[0] / progress[1]:.0%}" if progress else ""
        return f"Pausing{where}: saving where it is, running {clock(running_s)}"
    text = f"Training, {part}: " if part else "Training: "
    if progress is not None:
        step, steps, left = progress
        text += f"{step / steps:.0%} (step {step}/{steps}), about {duration(left)} left"
    else:
        text += last
    text += f", running {clock(running_s)}"
    if quiet_s > TRAIN_QUIET_S:
        text += f" (no word from it for {int(quiet_s // 60)} min)"
    return text


def train_command(python, replays, gomi):
    return [str(python), "-u", str(HERE / "gomi_train.py"), "--replays", str(replays), "--gomi-dir", str(gomi)]


def pplus_train_parts(python, replays, gomi):
    """Her P+ Falco's training: (folder in gomi/, what it says, command) for the P+ base, then her Falco.
    shortcut: the base is trained once, then only her Falco learns new games; run pplus_train.py by hand
    to teach the base many more."""
    cmd = [str(python), "-u", str(PPLUS_TRAIN), "--replays", str(replays), "--gomi-dir", str(gomi)]
    falco = ("falco-pplus", "part 2 of 2: her Falco, from your Falco games", cmd + ["--falco"])
    paused = paused_training(gomi, pplus=True)
    if paused["part"] == 2 if paused else model_info(gomi, "pplus").get("done"):
        return [falco]
    return [("pplus", "part 1 of 2: Project+ itself, from everyone in your replays", cmd + ["--falco-next"]), falco]


def failure_text(lines):
    """play.py's (or tmce.py's) own explanation of why it stopped (its fail() line)."""
    for line in reversed(lines):
        for prefix in ("play: ", "tmce: "):
            if line.startswith(prefix):
                return line[len(prefix):]
    return None


def _quote_exec(arg):
    s = str(arg)
    if re.search(r'[\s"\'\\$`]', s):
        s = '"' + re.sub(r'(["`$\\])', r"\\\1", s) + '"'
    return s


def desktop_entry(python, script, icon):
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=AI-Melee",
        "GenericName=Melee vs Phillip",
        "Comment=Play Super Smash Bros. Melee against the Phillip AI",
        f"Exec={_quote_exec(python)} {_quote_exec(script)}",
        f"Icon={icon}",
        f"Path={Path(script).parent}",
        "Terminal=false",
        "Categories=Game;ActionGame;",
        f"StartupWMClass={APP_ID}",
        "StartupNotify=true",
        "",
    ])


def desktop_dir(home):
    try:
        out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5)
        d = Path(out.stdout.strip())
        if out.returncode == 0 and d.is_dir() and d != Path(home):
            return d
    except (OSError, subprocess.SubprocessError):
        pass
    d = Path(home) / "Desktop"
    return d if d.is_dir() else None


def shortcut_paths(home):
    data = Path(os.environ.get("XDG_DATA_HOME") or Path(home) / ".local" / "share")
    paths = [data / "applications" / f"{APP_ID}.desktop"]
    desk = desktop_dir(home)
    if desk is not None:
        paths.append(desk / f"{APP_ID}.desktop")
    return paths


def install(home, python=sys.executable):
    if WINDOWS:
        return windows_install(python)
    entry = desktop_entry(python, Path(__file__).resolve(), ICON)
    written = []
    for p in shortcut_paths(home):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(entry)
        p.chmod(0o755)  # Plasma and GNOME only run desktop-folder shortcuts marked executable
        if shutil.which("gio") and p.parent.name != "applications":
            subprocess.run(["gio", "set", str(p), "metadata::trusted", "true"], capture_output=True)
        written.append(p)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(written[0].parent)], capture_output=True)
    return written


def uninstall(home):
    if WINDOWS:
        return windows_uninstall()
    removed = []
    for p in shortcut_paths(home):
        if p.exists():
            p.unlink()
            removed.append(p)
    return removed


# ---------------------------------------------------------------- Windows

def windowless_python(python):
    """pythonw.exe beside python.exe: the launcher without a console window."""
    p = Path(python)
    w = p.with_name("pythonw.exe")
    return w if p.name.lower() == "python.exe" and w.exists() else p


def console_python(python):
    """python.exe beside pythonw.exe: play.py's output needs a real stdout."""
    p = Path(python)
    c = p.with_name("python.exe")
    return c if p.name.lower() == "pythonw.exe" and c.exists() else p


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def windows_shortcut_script(target, arguments, workdir, icon, remove=False):
    """PowerShell that puts AI-Melee.lnk on the desktop and in the Start menu
    (or removes them), printing each path; WScript.Shell makes the .lnk."""
    lines = ["$places = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))",
             "foreach ($d in $places) {",
             "  $lnk = Join-Path $d 'AI-Melee.lnk'"]
    if remove:
        lines += ["  if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk; Write-Output $lnk }"]
    else:
        lines += ["  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)",
                  f"  $s.TargetPath = {_ps_quote(target)}",
                  f"  $s.Arguments = {_ps_quote(arguments)}",
                  f"  $s.WorkingDirectory = {_ps_quote(workdir)}",
                  f"  $s.IconLocation = {_ps_quote(icon)}",
                  "  $s.Description = 'Play Super Smash Bros. Melee against the Phillip AI'",
                  "  $s.Save()",
                  "  Write-Output $lnk"]
    lines.append("}")
    return "\n".join(lines)


def _powershell(script):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise OSError(r.stderr.strip() or "PowerShell failed")
    return [Path(ln) for ln in r.stdout.splitlines() if ln.strip()]


def shortcut_target(python=sys.executable):
    """(target, arguments, working folder, icon) for the Windows shortcut: AI-Melee.exe when
    it's there, else the windowless Python running this file."""
    if EXE.exists():
        return EXE, "", BUNDLE, EXE
    launcher = Path(__file__).resolve()
    return windowless_python(python), f'"{launcher}"', launcher.parent, ICO


def windows_install(python=sys.executable):
    return _powershell(windows_shortcut_script(*shortcut_target(python)))


def old_top_level(bundle=BUNDLE):
    """Game files a new zip extracted over an old folder left at the top: the names in
    game/old-top-level.txt (where they used to be) that are still there. Only those."""
    try:
        text = (Path(bundle) / "game" / "old-top-level.txt").read_text(encoding="utf-8")
    except OSError:
        return []
    names = [line.strip() for line in text.splitlines() if line.strip()]  # one name per line
    keep = {"game", "ai-melee", "python", "ai-melee.exe", "play ai-melee.bat", "readme-ai-melee.txt"}
    return [Path(bundle) / n for n in names
            if n.lower() not in keep and "/" not in n and "\\" not in n and n not in (".", "..")
            and (Path(bundle) / n).exists()]


def remove_paths(paths):
    for p in paths:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)


def windows_uninstall():
    return _powershell(windows_shortcut_script("", "", "", "", remove=True))


def windows_shortcut_exists():
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop" / "AI-Melee.lnk"
    appdata = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return desktop.exists() or (appdata / "AI-Melee.lnk").exists()


def stop_command(pid, force=True):
    """Windows can't ask play.py to stop (no SIGTERM). Without `force`, taskkill asks every window in its
    tree to close, as clicking the game window's X does: the game closes, and play.py and the AI end
    after it the way they do then (Gomihyu ends her session, her Discord post). With it, they all end
    at once."""
    return ["taskkill", "/PID", str(pid), "/T"] + (["/F"] if force else [])


def quit_grace_s(gomi):
    """How long Quit waits for the game's own close before ending everything: with Gomihyu, play.py's
    own wait for her last thoughts (then it ends by itself), plus a margin."""
    return play.GOMI_WRAP_UP_S + play.GAME_CLOSING_S + 15 if gomi else 15


# ---------------------------------------------------------------- the window

def no_tk_message():
    if WINDOWS:
        msg = ("AI-Melee's launcher needs Tk, which this Python doesn't have.\n"
               "AI-Melee's own Python has it: extract the whole zip again and open AI-Melee.exe. "
               "(Play AI-Melee.bat works without it.)")
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "AI-Melee", 0x10)
        except (ImportError, AttributeError, OSError):
            pass
        print(msg, file=sys.stderr)
        return
    msg = ("AI-Melee's launcher needs Tk for its window.\n"
           "Install it (CachyOS/Arch: sudo pacman -S tk) and open AI-Melee again.")
    for cmd in (["kdialog", "--title", "AI-Melee", "--error", msg],
                ["zenity", "--error", "--title=AI-Melee", f"--text={msg}"],
                ["notify-send", "AI-Melee", msg]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd)
            break
    print(msg, file=sys.stderr)


def native_file_dialog(start):
    """KDE's or GNOME's own file picker when there is one (Tk's is the native one on Windows)."""
    start = str(start or Path.home())
    if WINDOWS:
        return False, None
    if shutil.which("kdialog"):
        cmd = ["kdialog", "--title", "Choose your Melee disc image (NTSC-U 1.02)", "--getopenfilename",
               start, "Disc images (*.iso *.gcm *.ciso *.rvz)|All files (*)"]
    elif shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", "--title=Choose your Melee disc image (NTSC-U 1.02)",
               "--file-filter=Disc images | *.iso *.gcm *.ciso *.rvz", "--file-filter=All files | *"]
    else:
        return False, None
    r = subprocess.run(cmd, capture_output=True, text=True)
    return True, (r.stdout.strip() or None) if r.returncode == 0 else None


class Launcher:
    def __init__(self, tk, ttk, filedialog, messagebox, scrolledtext):
        self.tk, self.ttk = tk, ttk
        self.filedialog, self.messagebox = filedialog, messagebox
        self.settings = play.load_settings()
        self.opts = load_options(self.settings)
        self.proc = None
        self.trainer = None      # gomi_train.py, while it runs
        self.training = None     # while a training run is on: its start, last word, progress and message
        self.train_stop = threading.Event()
        self.logfile = None      # ai-melee.log, while play.py runs
        self.mode = None         # what runs: the AI choice, "gomi", or "tmce" (Training Mode)
        self.tmce_pending = None  # tmce.py's arguments for a TM-CE patch picked with Change...
        self.controller = None   # the Controller window, while it is open
        self.stopping = False
        self.lines = []
        self.lines_q = queue.Queue()
        self.status = {}

        if WINDOWS:
            try:  # sharp text on scaled displays
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except (ImportError, AttributeError, OSError):
                pass
        root = self.root = tk.Tk(className=APP_ID)
        root.title("AI-Melee")
        root.resizable(True, True)
        root.minsize(460, 0)
        try:
            if WINDOWS and ICO.exists():
                root.iconbitmap(default=str(ICO))
            elif ICON.exists():
                root.iconphoto(True, tk.PhotoImage(file=str(ICON)))
        except tk.TclError:
            pass
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("TkDefaultFont", 16, "bold"))
        style.configure("Sub.TLabel", foreground="#666")
        style.configure("Play.TButton", font=("TkDefaultFont", 12, "bold"), padding=(24, 8))

        outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="AI-Melee", style="Title.TLabel").pack(anchor="w")
        ttk.Label(outer, text="Super Smash Bros. Melee against the Phillip AI. You are P1; the AI plays P2.",
                  style="Sub.TLabel").pack(anchor="w", pady=(0, 12))

        body = ttk.Frame(outer)  # the options, or the status while playing
        body.pack(fill="x")

        # Options
        self.options = ttk.Frame(body)
        self.options.pack(fill="x")
        which = ttk.LabelFrame(self.options, text="Play", padding=8)
        if not WINDOWS:  # Melee is the only choice there (load_options)
            which.pack(fill="x")
        self.game = tk.StringVar(value=self.opts["game"])
        for value, text in GAMES:
            ttk.Radiobutton(which, text=text, value=value, variable=self.game,
                            command=self.game_changed).pack(anchor="w")
        pick = ttk.Frame(which)
        pick.pack(fill="x", pady=(4, 0))
        ttk.Label(pick, text="In Project+, the newer Phillip plays:").pack(side="left")
        self.pplus_character = tk.StringVar(value=dict(PPLUS_CHARACTERS)[self.opts["pplus_character"]])
        self.pplus_box = ttk.Combobox(pick, state="readonly", width=14, textvariable=self.pplus_character,
                                      values=[text for _, text in PPLUS_CHARACTERS])
        self.pplus_box.pack(side="left", padx=6)
        ai = ttk.LabelFrame(self.options, text="AI", padding=8)
        ai.pack(fill="x", pady=(8, 0))
        self.brain = tk.StringVar(value=self.opts["brain"])
        self.brain_buttons = [ttk.Radiobutton(ai, text=text, value=value, variable=self.brain)
                              for value, text in BRAINS]
        for button in self.brain_buttons:
            button.pack(anchor="w")
        self.gomi = tk.BooleanVar(value=self.opts["gomi"])
        self.gomi_button = ttk.Checkbutton(ai, variable=self.gomi, command=self.gomi_changed)
        self.gomi_button.pack(anchor="w", pady=(6, 0))
        replays = ttk.Frame(ai)
        replays.pack(fill="x", pady=(4, 0))
        self.replays_head = ttk.Label(replays)
        self.replays_head.pack(side="left")
        self.replays_label = ttk.Label(replays, text="")
        self.replays_label.pack(side="left", padx=6)
        self.replays_button = ttk.Button(replays, command=self.choose_replays)
        self.replays_button.pack(side="right")
        trained = self.trained_row = ttk.Frame(ai)
        trained.pack(fill="x", pady=(4, 0))
        self.trained_head = ttk.Label(trained)
        self.trained_head.pack(side="left")
        self.trained_label = ttk.Label(trained, wraplength=330, justify="left")
        self.trained_label.pack(side="left", padx=6)
        self.train_button = ttk.Button(trained, command=self.train)
        self.train_button.pack(side="right")
        self.train_bar = ttk.Progressbar(ai, mode="indeterminate", maximum=100)   # shown while she trains
        game = ttk.LabelFrame(self.options, text="Melee", padding=8)
        game.pack(fill="x", pady=(8, 0))
        self.p2_pick = tk.BooleanVar(value=self.opts["p2_pick"])
        ttk.Checkbutton(game, text="Opening P2's door gives it a random character the AI plays",
                        variable=self.p2_pick).pack(anchor="w")
        self.legal = tk.BooleanVar(value=self.opts["legal_stages"])
        ttk.Checkbutton(game, text="Random stage picks tournament stages only", variable=self.legal).pack(anchor="w")
        self.box = tk.BooleanVar(value=self.opts["box"])
        ttk.Checkbutton(game, text="I play on a box controller (HayBox, B0XX, Frame1)",
                        variable=self.box).pack(anchor="w")
        disc = ttk.Frame(game)
        disc.pack(fill="x", pady=(6, 0))
        ttk.Label(disc, text="Disc:").pack(side="left")
        self.disc_label = ttk.Label(disc, text="")
        self.disc_label.pack(side="left", padx=6)
        ttk.Button(disc, text="Change...", command=self.choose_disc).pack(side="right")
        self.show_disc()
        tm = ttk.Frame(game)
        tm.pack(fill="x", pady=(6, 0))
        ttk.Label(tm, text="Training Mode (TM-CE):").pack(side="left")
        self.tmce_label = ttk.Label(tm, text="")
        self.tmce_label.pack(side="left", padx=6)
        ttk.Button(tm, text="Change...", command=self.choose_tmce).pack(side="right")
        self.show_tmce()
        self.game_changed()

        # Status (while playing)
        self.running = ttk.Frame(body)
        self.status_box = ttk.Frame(self.running)
        self.status_box.pack(fill="x")

        # Buttons
        bar = ttk.Frame(outer)
        bar.pack(fill="x", pady=(12, 0))
        self.log_button = ttk.Button(bar, text="Show log", command=self.toggle_log)
        self.log_button.pack(side="left")
        if WINDOWS and not windows_shortcut_exists():
            self.shortcut_button = ttk.Button(bar, text="Add desktop shortcut", command=self.add_shortcut)
            self.shortcut_button.pack(side="left", padx=(8, 0))
        self.play_button = ttk.Button(bar, text="Play", style="Play.TButton", command=self.play)
        self.play_button.pack(side="right")
        self.tmce_button = ttk.Button(bar, text="Training Mode", command=self.play_tmce)
        self.tmce_button.pack(side="right", padx=(0, 8))
        self.controller_button = ttk.Button(bar, text="Controller", command=self.open_controller)
        self.controller_button.pack(side="right", padx=(0, 8))
        self.stop_button = ttk.Button(bar, text="Quit game", command=self.stop)

        self.log_view = scrolledtext.ScrolledText(outer, height=14, width=90, wrap="word",
                                                  font=("TkFixedFont", 9), state="disabled")
        self.log_shown = False
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.pump)
        if WINDOWS:
            root.after(300, self.offer_tidy_up)

    # ---- options ---------------------------------------------------------

    def gomi_changed(self):
        """With Gomihyu on, the other AIs are off: their choice doesn't apply. The checkbox says what she
        plays in the chosen game, and is off in Project+ until her P+ Falco is trained."""
        pplus = self.game.get() == "pplus"
        can_play = not pplus or play.pplus_falco() is not None
        gomi = self.gomi.get() and can_play
        self.gomi_button.configure(text=gomi_text(pplus, can_play))
        self.gomi_button.state(["!disabled" if can_play else "disabled"])
        for button in self.brain_buttons:
            button.state(["disabled" if gomi or pplus else "!disabled"])
        self.pplus_box.state(["!disabled" if pplus and not gomi else "disabled"])

    def game_changed(self):
        """Project+ is the newer Phillip's, or Gomi's P+ Falco network once trained, on Brawl Online's
        disc: Melee's other choices don't apply. Her replays and training are the chosen game's too."""
        self.gomi_changed()
        self.show_replays()
        self.show_trained()

    def offer_tidy_up(self):
        """Extracted over an old folder: the old melee.exe at the top starts the game without
        the AI. Offer once to remove the old game files there (the game lives in game\\ now)."""
        old = old_top_level()
        if not old or self.settings.get("tidy_up_declined"):
            return
        names = ", ".join(p.name for p in old[:6]) + (" ..." if len(old) > 6 else "")
        if self.messagebox.askyesno(
                "AI-Melee", "The game now lives in the game folder, and the old game files are still at the "
                f"top of the AI-Melee folder ({names}). Double-clicking that old melee.exe starts the game "
                "without the AI.\n\nRemove the old game files from the top of the folder?", parent=self.root):
            remove_paths(old)
        else:
            self.settings["tidy_up_declined"] = True
            play.save_settings(self.settings)

    def add_shortcut(self):
        try:
            made = install(Path.home())
        except OSError as e:
            self.messagebox.showerror("AI-Melee", f"Couldn't make the shortcut:\n\n{e}", parent=self.root)
            return
        self.shortcut_button.pack_forget()
        self.messagebox.showinfo("AI-Melee", "AI-Melee is on your desktop and in the Start menu now:\n\n"
                                 + "\n".join(str(p) for p in made), parent=self.root)

    def show_disc(self):
        d = self.opts.get("disc")
        self.disc_label.configure(text=Path(d).name if d else "(none chosen yet)")

    def choose_disc(self):
        start = Path(self.opts["disc"]).parent if self.opts.get("disc") else None
        had_native, path = native_file_dialog(start)
        if not had_native:
            path = self.filedialog.askopenfilename(
                parent=self.root, title="Choose your Melee disc image (NTSC-U 1.02)",
                initialdir=str(start or Path.home()),
                filetypes=[("Disc images", "*.iso *.gcm *.ciso *.rvz"), ("All files", "*")]) or None
        if path and Path(path).is_file():
            self.opts["disc"] = path
            self.show_disc()
            self.show_tmce()  # a TM-CE image beside it is found by itself
            self.save()
        return bool(self.opts.get("disc"))

    # ---- Training Mode (TM-CE, in Dolphin) -------------------------------

    def show_tmce(self):
        tm = self.settings.get("tmce", {})
        iso = tmce.find_iso(tm, self.opts.get("disc"))
        if self.tmce_pending:
            text = f"{Path(self.tmce_pending[1]).name} (patched when you press Training Mode)"
        elif iso is not None:
            text = iso.name
        else:
            text = "(not set up: press Training Mode)"
        self.tmce_label.configure(text=text)

    def ask_dolphin(self):
        """The Dolphin program, picked by hand; None if cancelled."""
        self.messagebox.showinfo(
            "AI-Melee", "Training Mode is TM-CE (TrainingMode-CommunityEdition), and it runs in Dolphin, "
            "not in AI-Melee's game. No Dolphin was found: install Dolphin (dolphin-emu.org) or Slippi "
            "Launcher (slippi.gg), or pick the Dolphin program next.", parent=self.root)
        path = self.filedialog.askopenfilename(
            parent=self.root, title="The Dolphin program (Dolphin, or Slippi Dolphin)",
            initialdir=str(Path.home()),
            filetypes=[("Programs", "*.exe" if WINDOWS else "*"), ("All files", "*")]) or None
        return path if path and Path(path).is_file() else None

    def ask_tmce_file(self):
        """TM-CE's patch or a patched TM-CE disc image, picked by hand; None if cancelled."""
        if self.messagebox.askyesno(
                "AI-Melee", "Training Mode needs TM-CE, which AI-Melee doesn't include. Its release is a "
                "patch for your Melee disc (an .xdelta file); AI-Melee applies it for you.\n\n"
                "Open TM-CE's download page now? Then pick the patch you downloaded (or a TM-CE .iso you "
                "already have).", parent=self.root):
            import webbrowser
            webbrowser.open(tmce.RELEASES)
        path = self.filedialog.askopenfilename(
            parent=self.root, title="TM-CE's patch (.xdelta) or a TM-CE disc image",
            initialdir=str(Path.home() / "Downloads"),
            filetypes=[("TM-CE patch or disc image", "*.xdelta *.vcdiff *.xdelta3 *.iso *.gcm"),
                       ("All files", "*")]) or None
        return path if path and Path(path).is_file() else None

    def tmce_file_args(self, path):
        """tmce.py's arguments for a picked file: a patch is applied to your disc (picked if need be)."""
        if not tmce.is_patch(path):
            return ["--iso", path]
        if not self.opts.get("disc") and not self.choose_disc():
            return None
        return ["--patch", path, "--disc", str(self.opts["disc"])]

    def choose_tmce(self):
        path = self.ask_tmce_file()
        if path is None:
            return
        args = self.tmce_file_args(path)
        if args is None:
            return
        self.tmce_pending = None
        if args[0] == "--iso":
            self.settings.setdefault("tmce", {})["iso"] = str(Path(path).resolve())
        else:
            self.tmce_pending = args
        if (tmce.find_dolphin(self.settings.get("tmce", {})) is not None
                and self.messagebox.askyesno("AI-Melee", "Pick a different Dolphin program too?",
                                             parent=self.root)):
            dolphin = self.ask_dolphin()
            if dolphin:
                self.settings.setdefault("tmce", {})["dolphin"] = str(Path(dolphin).resolve())
        self.save()
        self.show_tmce()

    def play_tmce(self):
        """Training Mode: TM-CE in Dolphin (tmce.py), set up on the first press."""
        tm = self.settings.get("tmce", {})
        args = []
        if tmce.find_dolphin(tm) is None:
            dolphin = self.ask_dolphin()
            if dolphin is None:
                return
            args += ["--dolphin", dolphin]
        if self.tmce_pending:
            args += self.tmce_pending
        elif tmce.find_iso(tm, self.opts.get("disc")) is None:
            path = self.ask_tmce_file()
            picked = self.tmce_file_args(path) if path else None
            if picked is None:
                return
            args += picked
        self.tmce_pending = None
        self.play(tmce_args=args)

    def show_replays(self):
        pplus = self.game.get() == "pplus"
        folder = self.opts.get("pplus_replays" if pplus else "replays")
        self.replays_head.configure(text=f"Her {'P+ ' if pplus else ''}Falco learns from replays:")
        self.replays_label.configure(text=Path(folder).name if folder else
                                     f"(none: pick your {'Brawl Online' if pplus else 'Slippi'} replay folder)")
        self.replays_button.configure(text="Change..." if pplus else "Teach Gomi from replays...")

    def show_trained(self):
        """Her Falco's row, for the game chosen (while she trains, the one she trains for)."""
        pplus = self.training["pplus"] if self.training else self.game.get() == "pplus"
        self.trained_head.configure(text="Her P+ Falco:" if pplus else "Her Falco:")
        if self.training is None:
            self.train_button.configure(text=train_button_text(gomi_dir(), pplus), state="normal")
            self.trained_label.configure(text=trained_text(gomi_dir(), pplus))

    def choose_replays(self):
        """Her Falco imitates every Falco player in these replays (gomi_replays.py): read them now,
        and new ones each time she starts. Project+'s are only trained on (train)."""
        pplus = self.game.get() == "pplus"
        key, app = ("pplus_replays", "Brawl Online") if pplus else ("replays", "Slippi")
        start = self.opts.get(key) or str(Path.home() / app)
        folder = self.filedialog.askdirectory(parent=self.root, title=f"Your {app} replay folder",
                                              initialdir=start if Path(start).is_dir() else str(Path.home()))
        if not folder:
            return
        self.opts[key] = folder
        self.show_replays()
        self.save()
        if pplus:
            return
        if not self.log_shown:
            self.toggle_log()

        def learn():
            import gomi_replays
            lines = []

            def log(msg):
                lines.append(msg)
                self.lines_q.put(f"gomi: {msg}")
            falco = gomi_dir() / "falco"
            gomi_replays.learn(folder, falco.parent, log=log)
            taught = (gomi_replays.Teacher(falco / "teacher.json").lines()
                      + gomi_replays.gomi_clips.Clips(falco / "clips.json").lines())
            self.lines_q.put(("replays", "\n".join(lines + taught) or "No new replays with a Falco in them."))
        threading.Thread(target=learn, daemon=True).start()

    def train(self):
        """Train her Falco on the replays' owner (gomi_train.py, in slippi-ai's environment; for Project+
        pplus_train.py's two parts), picking up where a paused run left off; while it runs, pause it."""
        if self.training is not None:
            self.pause_training()
            return
        pplus = self.game.get() == "pplus"
        folder = self.opts.get("pplus_replays" if pplus else "replays")
        if not folder:
            where = ("Brawl Online replay folder (\"Change...\")" if pplus
                     else "Slippi replay folder (\"Teach Gomi from replays...\")")
            self.messagebox.showinfo("AI-Melee", f"First pick your {where}: her Falco trains on your games in it.",
                                     parent=self.root)
            return
        if not self.log_shown:
            self.toggle_log()
        self.train_button.configure(text="Pause training", state="normal")
        now = time.monotonic()
        self.training = {"start": now, "heard": now, "progress": None, "last": "getting ready", "pplus": pplus}
        self.train_stop.clear()
        self.train_bar.configure(mode="indeterminate")
        self.train_bar.pack(fill="x", pady=(4, 0), after=self.trained_row)
        self.train_bar.start(15)
        self.show_training()

        def say(line):
            if not TF_CHATTER.match(line):
                self.lines_q.put(("train", line))

        def run():
            import contextlib
            import io

            import gomi_train

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                python = play.ensure_slippi_env()
                base = None if pplus else gomi_train.find_base(gomi_dir())
                if base is None and python:
                    base = play.ensure_slippi_model(None)
            for line in out.getvalue().splitlines():
                say(line)
            if python is None:
                self.lines_q.put(("trained", "Training needs the newer Phillip's environment (slippi-ai), "
                                  "which couldn't be set up: see the log."))
                return
            if base is None and not (gomi_dir() / ("falco-pplus" if pplus else "falco") / "model").is_file():
                self.lines_q.put(("trained", "Training starts from one of slippi-ai's networks, and none could "
                                  "be downloaded: see the log."))
                return
            if self.train_stop.is_set():
                self.lines_q.put(("paused", "Paused before it began."))
                return
            for name, part, cmd in (pplus_train_parts(python, folder, gomi_dir()) if pplus
                                    else [("falco", None, train_command(python, folder, gomi_dir()))]):
                self.train_pause = gomi_train.paths(gomi_dir(), name)["pause"]
                self.train_pause.unlink(missing_ok=True)    # an old request: this run is wanted
                if part:
                    say(f"gomi-train: {part}")
                lines = []
                proc = self.trainer = subprocess.Popen(
                    cmd, cwd=str(HERE), stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                    errors="replace", bufsize=1, creationflags=CREATE_NO_WINDOW if WINDOWS else 0,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8", TF_CPP_MIN_LOG_LEVEL="3"))
                if self.train_stop.is_set():      # pressed while it was being started: no trainer to ask yet
                    self.ask_trainer_to_pause()
                for line in proc.stdout:
                    line = line.rstrip("\n")
                    say(line)
                    if line.startswith("gomi-train: "):
                        lines.append(line[len("gomi-train: "):])
                proc.wait()
                paused = [ln for ln in lines if ln.startswith(("paused at", "paused before", "out of time"))]
                if paused:
                    self.lines_q.put(("paused", paused[-1]))
                    return
                if proc.returncode != 0:          # nothing to learn from (2), or it broke: no next part
                    break
            stopped = proc.returncode not in (0, 2)
            done = [ln for ln in lines if "learned from your games" in ln or "already learned" in ln
                    or "no better" in ln or "no Slippi" in ln or "no slippi-ai network" in ln]
            text = done[-1] if done else (lines[-1] if lines else "it stopped before it began (see the log)")
            self.lines_q.put(("trained", ("Training stopped; the best so far is kept.\n\n" if stopped else "")
                              + text))
        threading.Thread(target=run, daemon=True).start()

    def pause_training(self):
        """Ask the run to save where it is and stop (gomi_train.py's pause file: the same on Windows);
        Resume training picks up there. Before the trainer has started, it just won't start."""
        if self.training is None:
            return
        self.train_stop.set()
        if self.trainer is not None and self.trainer.poll() is None:
            self.ask_trainer_to_pause()
        self.training["pausing"] = True
        self.train_button.configure(text="Pausing...", state="disabled")
        self.show_training()

    def ask_trainer_to_pause(self):
        self.train_pause.parent.mkdir(parents=True, exist_ok=True)
        self.train_pause.write_text("")

    def heard_from_training(self, line):
        """One of the trainer's lines: what it says now, and how far it is."""
        t = self.training
        if t is None:
            return
        t["heard"] = time.monotonic()
        progress = train_progress(line)
        if progress is not None:
            t["progress"] = progress
            if str(self.train_bar.cget("mode")) != "determinate":
                self.train_bar.stop()
                self.train_bar.configure(mode="determinate")
            self.train_bar.configure(value=100 * progress[0] / progress[1])
        elif line.startswith("gomi-train: "):
            t["last"] = line[len("gomi-train: "):].rstrip(".")[:80]
            part = re.match(r"(part \d of \d): (.+)", t["last"])
            if part:      # Project+'s next part: its own steps from 0
                t["part"], t["last"], t["progress"] = part.group(1), part.group(2), None
                self.train_bar.configure(mode="indeterminate")
                self.train_bar.start(15)
        self.show_training()

    def show_training(self):
        """The live line and the window title; again every second while she trains."""
        t = self.training
        if t is None:
            return
        now = time.monotonic()
        self.trained_label.configure(text=training_text(t["progress"], t["last"], now - t["start"],
                                                        now - t["heard"], t.get("pausing", False),
                                                        t.get("part")))
        done = f" {t['progress'][0] / t['progress'][1]:.0%}" if t["progress"] else ""
        self.root.title(f"AI-Melee: training Gomi's {'P+ ' if t['pplus'] else ''}Falco{done}")
        if t.get("tick"):
            self.root.after_cancel(t["tick"])
        t["tick"] = self.root.after(1000, self.show_training)

    def training_over(self, text, paused=False):
        """The run ended: finished (a message says how it went), or paused (the line says where)."""
        if self.training and self.training.get("tick"):
            self.root.after_cancel(self.training["tick"])
        her = "Gomi's P+ Falco" if self.training and self.training["pplus"] else "Gomi's Falco"
        self.training = None
        self.trainer = None
        self.train_bar.stop()
        self.train_bar.pack_forget()
        self.root.title("AI-Melee")
        self.game_changed()      # her row again, and her checkbox: in Project+ she can play once trained
        if not paused:
            self.messagebox.showinfo("AI-Melee", f"{her}: {text}", parent=self.root)

    def open_controller(self):
        """The Controller window: the sticks as Melee reads them, and a PhobGCC calibration walk-through."""
        if self.controller is not None:
            self.controller.top.lift()
            return
        self.controller = controller.Window(self.tk, self.ttk, parent=self.root,
                                            on_close=lambda: setattr(self, "controller", None))

    def save(self):
        self.opts.update(brain=self.brain.get(), p2_pick=self.p2_pick.get(), legal_stages=self.legal.get(),
                         gomi=self.gomi.get(), box=self.box.get(), game=self.game.get(),
                         pplus_character=next(v for v, text in PPLUS_CHARACTERS if text == self.pplus_character.get()))
        play.save_settings(store_options(self.settings, self.opts))

    # ---- running play.py ------------------------------------------------

    def play(self, tmce_args=None):
        pplus = tmce_args is None and self.game.get() == "pplus"
        if tmce_args is None and not pplus and not self.opts.get("disc") and not self.choose_disc():
            return
        if self.training is not None:
            if not self.messagebox.askyesno("AI-Melee", "Gomi's Falco is still training, and the game would "
                                            "compete with it for the CPU. Pause training and play? Resume "
                                            "training picks up where it left off.", parent=self.root):
                return
            self.pause_training()
        if self.controller is not None:  # its reader holds the adapter the game (or Dolphin) needs
            self.controller.close()
        self.save()
        self.lines = []
        self.status = {}
        for w in self.status_box.winfo_children():
            w.destroy()
        self.set_log("")
        self.set_status("start", "Starting...")
        if tmce_args is not None:
            self.mode = "tmce"
            cmd = [str(console_python(sys.executable)), "-u", str(TMCE), *tmce_args]
        else:
            self.mode = "pplus" if pplus else "gomi" if self.opts["gomi"] else self.opts["brain"]
            cmd = [str(console_python(sys.executable)), "-u", str(PLAY), *play_args(self.opts)]
        try:
            self.logfile = open(LOG, "w", encoding="utf-8", errors="replace")
        except OSError:
            self.logfile = None
        self.append(f"$ {' '.join(cmd)}")
        self.stopping = False
        self.proc = subprocess.Popen(cmd, cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                     bufsize=1, creationflags=CREATE_NO_WINDOW if WINDOWS else 0,
                                     env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
        self.options.pack_forget()
        self.running.pack(fill="x")
        self.play_button.pack_forget()
        self.tmce_button.pack_forget()
        self.controller_button.pack_forget()
        self.stop_button.pack(side="right")

    def read(self, proc):
        for line in proc.stdout:
            self.lines_q.put(line.rstrip("\n"))
        proc.wait()
        self.lines_q.put(None)

    def pump(self):
        try:
            while True:
                line = self.lines_q.get_nowait()
                if line is None:
                    self.finished()
                    continue
                if isinstance(line, tuple) and line[0] == "train":    # gomi_train.py's progress
                    self.append(line[1])
                    self.heard_from_training(line[1])
                    continue
                if isinstance(line, tuple) and line[0] in ("trained", "paused"):
                    self.training_over(line[1], paused=line[0] == "paused")
                    continue
                if isinstance(line, tuple):              # the replays are read (choose_replays)
                    self.messagebox.showinfo("AI-Melee", "Gomi's Falco, from your replays:\n\n" + line[1],
                                             parent=self.root)
                    continue
                self.lines.append(line)
                self.append(line)
                if line.startswith("play: slippi-ai is not available"):
                    self.mode = "classic"      # agent.py alone: ready once it connects
                elif line.startswith("play: Gomi plays Falco with the network trained on your P+"):
                    self.mode = "pplus-gomi"
                elif line.startswith("play: her Falco is the network"):
                    self.mode = "slippi"       # her network loads after it connects, as the newer Phillip's
                st = status_for(line, self.mode)
                if st is not None:
                    self.set_status(*st)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def finished(self):
        code = self.proc.returncode if self.proc else 0
        self.proc = None
        if self.logfile:
            self.logfile.close()
            self.logfile = None
        self.running.pack_forget()
        self.options.pack(fill="x")
        self.stop_button.pack_forget()
        self.play_button.pack(side="right")
        self.tmce_button.pack(side="right", padx=(0, 8))
        self.controller_button.pack(side="right", padx=(0, 8))
        self.settings["tmce"] = play.load_settings().get("tmce", {})    # tmce.py keeps what it set up there
        self.show_tmce()
        if code not in (0, -signal.SIGTERM) and not self.stopping:
            why = failure_text(self.lines) or f"it stopped with code {code}"
            if not self.log_shown:
                self.toggle_log()
            self.messagebox.showerror("AI-Melee", f"AI-Melee could not keep going:\n\n{why}\n\n"
                                      f"The full log is below and in {LOG}.", parent=self.root)

    def end_play(self):
        """play.py closes the game and the AI on SIGTERM. Windows has none: the game's window is asked to
        close (as its X does), and only if they're still running a while later is everything ended."""
        self.stopping = True
        if WINDOWS:
            subprocess.run(stop_command(self.proc.pid, force=False), capture_output=True,
                           creationflags=CREATE_NO_WINDOW)
            proc = self.proc
            gomi = self.opts.get("gomi") and self.mode != "tmce"
            self.root.after(int(quit_grace_s(gomi) * 1000), lambda: self.force_end(proc))
        else:
            self.proc.terminate()

    def force_end(self, proc):
        if proc.poll() is None:
            subprocess.run(stop_command(proc.pid), capture_output=True, creationflags=CREATE_NO_WINDOW)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.end_play()

    def close(self):
        self.train_stop.set()
        if self.trainer is not None and self.trainer.poll() is None:
            self.pause_training()            # it saves where it is: the next Resume picks up there
            try:
                self.trainer.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.trainer.terminate()     # it also saved itself every few minutes
        if self.proc and self.proc.poll() is None:
            self.end_play()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                if WINDOWS:
                    self.force_end(self.proc)        # the game and the AI too, not only play.py
                else:
                    self.proc.kill()
        self.root.destroy()

    # ---- display ----------------------------------------------------------

    def set_status(self, slot, text):
        if slot != "start":
            self.status.pop("start", None)
        if slot == "game":
            self.status.pop("setup", None)  # the game runs: setup is done
        self.status[slot] = text
        for w in self.status_box.winfo_children():
            w.destroy()
        for key in ("start", "setup", "agents", "model", "game", "ai", "match", "gomi", "result", "goal", "discord"):
            if key in self.status:
                mark = "✓" if key in ("agents", "model") or self.status[key].startswith("AI ready") else "•"
                self.ttk.Label(self.status_box, text=f"{mark}  {self.status[key]}", wraplength=520,
                               justify="left").pack(anchor="w", pady=1)

    def append(self, line):
        if self.logfile:
            self.logfile.write(line + "\n")
            self.logfile.flush()
        self.log_view.configure(state="normal")
        self.log_view.insert("end", line + "\n")
        self.log_view.see("end")
        self.log_view.configure(state="disabled")

    def set_log(self, text):
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        self.log_view.insert("end", text)
        self.log_view.configure(state="disabled")

    def toggle_log(self):
        self.log_shown = not self.log_shown
        if self.log_shown:
            self.log_view.pack(fill="both", expand=True, pady=(12, 0))
            self.log_button.configure(text="Hide log")
        else:
            self.log_view.pack_forget()
            self.log_button.configure(text="Show log")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", action="store_true", help="add AI-Melee to the app menu and the desktop")
    ap.add_argument("--uninstall", action="store_true", help="remove those shortcuts")
    args = ap.parse_args()
    home = Path.home()
    if args.install:
        for p in install(home):
            print(f"launcher: added {p}")
        print("launcher: open AI-Melee from the " + ("Start menu" if WINDOWS else "app menu (Games)")
              + " or the desktop")
        if importlib.util.find_spec("tkinter") is None:
            print("launcher: this Python has no Tk yet, which the window needs"
                  + ("" if WINDOWS else ": sudo pacman -S tk"))
        return
    if args.uninstall:
        removed = uninstall(home)
        for p in removed:
            print(f"launcher: removed {p}")
        if not removed:
            print("launcher: no AI-Melee shortcuts to remove")
        return
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, scrolledtext, ttk
    except ImportError:
        no_tk_message()
        sys.exit(1)
    try:
        launcher = Launcher(tk, ttk, filedialog, messagebox, scrolledtext)
    except tk.TclError as e:  # no display
        sys.exit(f"launcher: cannot open a window ({e}); run play.py from a terminal instead")
    launcher.root.mainloop()


if __name__ == "__main__":
    main()
