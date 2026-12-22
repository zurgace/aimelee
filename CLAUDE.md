# AI-Melee: notes for Claude Code

AI-Melee is a fork of [melee-pc](https://github.com/999sian/melee-pc) (Melee's decompiled C, built
natively for PC) where you play against AIs: the newer Phillip (slippi-ai), the 2017 Phillip
agents, or Gomihyu (an LLM, the owner's persona). Plus a launcher, and a Training Mode button that
opens TM-CE in Dolphin. The player guide is [README.md](README.md); decisions, verified facts and
known gaps are in [tools/agent/NOTES.md](tools/agent/NOTES.md).

## Rules (from the owner)

- Never commit game data, ISOs, extracted assets or the owner's replays: the repo is public.
- Don't change game logic under `src/melee` or `src/sysdolphin`. Hooks live in `src/pc` and stay
  inactive unless an env var (e.g. `MELEE_AGENT_SOCKET`) is set. NOTES lists the three approved
  `#ifdef TARGET_PC` exceptions.
- Small commits, each building and passing tests. Work on `main`, or on short-lived branches
  merged into `main`.
- If something is ambiguous or a design choice is expensive to reverse, stop and ask.
- No AI model IDs in repo content (commit trailers aside).
- Don't package Gomihyu further into the Windows installer (her repo is private to the owner).

## Map

- `src/pc/agent_bridge.c`: the game side (state out, one port's pad in, CSS helpers, random legal
  stages). `agent_link.c`: socket transport. `agent_proto.h`: the wire format. `slp.c`: the Slippi
  event stream slippi-ai reads.
- `tools/agent/`: everything else, in Python.
  - **Entry points:** `play.py` (game + AI) and `launcher.py` (Tk window); `tmce.py` (TM-CE in
    Dolphin); `controller.py` (the Controller window: the sticks as Melee reads them, from
    `melee --pad-monitor`, and a PhobGCC calibration walk-through).
  - **Bridge and its checks:** `bridge.py` (client); `harness.py` and `check_phase*.py` (on-machine
    checks); `dump_state.py`, `inject_script.py`.
  - **2017 Phillip:** `agent.py` runs it; `phillip_obs.py`, `phillip_model.py`, `phillip_agent.py`
    and `roster.py` are the numpy port; `export_weights.py`, `verify_model.py` and `list_agents.py`
    are the TF-side tools.
  - **slippi-ai:** `slippi_agent.py` (also hosts Gomi and her Falco network).
  - **Gomihyu:** `gomi_brain.py` (planner); `mario_moves.py`, `fox_moves.py`, `falco_moves.py`
    (moves); `gomi_options.py`, `gomi_reads.py`, `gomi_review.py`, `gomi_timing.py`,
    `gomi_handbook.py` (learning); `gomi_replays.py`, `gomi_clips.py`, `gomi_train.py` (from
    replays).
  - **Packaging:** `windows/`, `package_windows_agent.sh`, `package_linux_agent.sh` and
    `bundle_python.sh` (each download's own Python, numpy and uv); `/install.sh` is the Linux
    `curl | sh` installer. Tests are in `tools/agent/tests/`.
- Runtime files, all git-ignored: `tools/agent/{weights,slippi-env,gomi}/`, `settings.json`,
  `ai-melee.log`.

## Build and test

```sh
cmake -B build -G Ninja && ninja -C build melee unit_tests && (cd build && ctest -L melee -j8)
python3 tools/check_style.py                      # clang-format + portability, C side
cd tools/agent && python3 -m unittest discover -s tests
ruff check --select F,E9 --exclude slippi-env,weights,gomi tools/agent
```

- **Tk window tests** (skipped without them) need xvfb-run and a Python with Tk, e.g.
  `tools/agent/slippi-env/bin/python -m unittest tests.test_launcher` (slippi-env is made by
  `python3 -c "import play; play.ensure_slippi_env()"`).
- **slippi-ai tests with a real model** read `SLIPPI_TEST_MODEL` / `SLIPPI_BASE_MODEL` (medium-v2).
  Windows CI runs them.
- **Claude's container:** there's no disc or GPU, so the game never runs here; the `check_*.py`
  scripts and real play are the owner's (CachyOS + Windows testers). GitHub archive tarballs return
  403 here: if CMake's FetchContent fails, git-clone the pinned dependency and pass
  `-DFETCHCONTENT_SOURCE_DIR_<NAME>=<clone>` (done before for SDL, fmt, imgui, rmlui, tracy,
  xxhash, googletest, abseil-cpp). SDL needs the X11 and audio dev packages build.yml installs, and
  the C tests need `MELEE_TEST_BUILD=<build dir>` when the build isn't in `./build`.

## CI and releases

- `ai-melee-windows-check.yml` ("AI-Melee agent on Windows") runs on pushes to `tools/agent/**`,
  with the zip's own Python (`bundle_python.sh`): its Tk window, slippi-env without Git, the
  medium-v2 probe, the live loops, a few training steps, then all the agent tests.
- `ai-melee-windows.yml` ("AI-Melee release"): dispatch with `release_tag` (e.g.
  `ai-melee-v0.12`) to build and publish the Windows zip and the Linux tarball that `install.sh`
  (the `curl | sh` line) downloads from the newest release, once the Windows check above passes too
  (it runs as part of the release). Both carry their own Python
  (`bundle_python.sh`). The release text is `tools/agent/RELEASE_NOTES.md`. v0.3 to v0.11 are
  published. Keep other releases (`models`) from being marked Latest.

## Where we left off (2026-12-22)

- **Now:** Project+ (P+): slippi-ai and Gomi playing P+ offline in Brawl Online's Dolphin. The plan,
  its sessions and their notes are in [tools/agent/PPLUS.md](tools/agent/PPLUS.md); what is left is
  in [tools/agent/PPLUS_TODO.md](tools/agent/PPLUS_TODO.md).
- **Last work:** P+ plays match after match (from the second one the AI stood still: the last match's
  fighter entries read as this one's), and the player changes the AI's character on P+'s character
  select by moving its token (PPLUS.md section 10). Tested on a simulated P+, not in the game yet.
- **Also 2026-12-22:** a review of the whole repo and its fixes (`git log`). Still to try on the
  owner's machine: Sudden Death against Gomi, and `check_phase2.py`.
- **Before that:** P+ sessions 6 to 9.
  - The training data's shield and jumps follow P+'s live rules, and intangibility is read from the
    replays.
  - The live hit status is fixed: before, only Fox and Falco ever read as intangible.
  - One frame of console delay, and the AI restarts in place after a crash.
  - 11 AI fighters instead of 3.
  - 37 of 61 stages measured.
  - Closed-loop menus.
- **Earlier:** the launcher's **Controller** window (`controller.py`, `melee --pad-monitor`):
  both sticks in Melee's units with no Dolphin or test disc, a PhobGCC's calibration steps, each
  main notch's target, and a line that follows the calibration along. Checked on the owner's real
  adapter (idle) and with a scripted calibration. Before that: v0.11, installing for players who
  just want to play. Linux: one `curl | sh` line
  (`install.sh`) installs a prebuilt download into `~/.local/share/ai-melee` without sudo, adds
  the app-menu and desktop shortcut and opens the launcher; running it again updates. Windows:
  extract the zip and double-click `AI-Melee.exe`, with no Python install. Both downloads carry
  python-build-standalone's 3.12 with Tk, numpy and uv, and `play.py` downloads Phillip on first
  run. Checked so far: the public line installs into a throwaway home on CachyOS and the CI-built
  game starts (`--version`); the Windows check passes with the bundled Python. Before that: the
  Dawn cache prune freeze fix (`gpu_cache.cpp` counters are atomics) and v0.10.
- **Open items for the owner:**
  - **P+:** the smoke check, then several matches in one go against slippi-ai from the launcher,
    changing its character in between; and the training runs on today's `main`
    (PPLUS_TODO.md "For the owner").
  - **The Controller window on a real PhobGCC:** calibrate with it open. Does the line under the
    sticks match each step, and do X and Y turn the notch the way it says? On Windows too (does
    the adapter need Zadig?).
  - **v0.11 on real machines:** a match from the Windows zip on a real Windows PC, and from the
    Linux line on a machine that never had AI-Melee (first-run setup, Phillip download, AI ready).
  - **The freeze fix:** play past the end of the pipeline warm-up (about 2 minutes) and confirm
    the game keeps running. "Pruned N stale Dawn cache entries" in the log means the prune finished.
  - **TM-CE:** confirm that its release is an `.xdelta` and that `dolphin -b -e` boots the patched
    ISO (plain and Slippi Dolphin); v0.10 shipped before this was checked. If not, plan again.
  - **Gomi's Falco network:** the owner's ~8 h training run. Does it play like them? The move
    libraries' timings still want tuning from real play.
  - **Older:**
    - the delay18 agents (Google Drive) are unverified;
    - report the prewarm boot crash and the Dawn cache freeze to melee-pc.
