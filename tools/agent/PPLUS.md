# Project+ (P+): the newer Phillip and Gomi in Brawl's Project+

The plan for bringing slippi-ai (the newer Phillip) and Gomihyu to Project+, offline, beside Melee.
Agreed with the owner on 2026-12-11. Each session writes what it verified in its own section at the
end. CLAUDE.md's rules apply unchanged: nothing under `src/` changes for this.

## Shape

- **The game:** P+ in Brawl Online's Dolphin
  ([sarahkittyy/brawlonline.net](https://github.com/sarahkittyy/brawlonline.net): P+ rollback and
  servers, a fork of Brawlback), found on the player's PC the way `tmce.py` finds Dolphin. AI-Melee
  ships none of it, nor the disc or P+. It boots offline from a throwaway Dolphin user folder: no
  login, no servers.
- **The link:** that Dolphin's control harness (`--harness-port`), in place of melee-pc's bridge.
- **The AI:** P+ state → translation tables → a Melee-shaped `melee.GameState` →
  `slippi_agent.SlippiBrain`, unchanged → its pad → `pad_set`. slippi-ai's network only knows
  Melee's ids, so the tables are what make it play at all; fine-tuning on P+ replays is what makes
  it play well.
- **Gomi:** her Falco network retrained on the owner's P+ Falco replays (`gomi_train.py`'s recipe);
  her persona, lessons and Discord lines kept. Her move libraries (Melee frame data) are not ported.
  Mario later: medium-v2 has no Mario.
- **Not now:** vanilla Brawl; RL self-play (slippi-ai's now runs in its own Melee simulator, and in
  Dolphin it would be slow); EmissaryRecomp (Brawl Online's native recompiled Brawl, ~21 ms a P+
  frame, not real time yet); renaming the project (decided once P+ plays).

## What it rests on (checked 2026-12-11)

- **Harness** (Brawl Online `docs/harness-protocol.md`, protocol v1): on with `--harness-port <port>`
  or `PPR_HARNESS_PORT`, off and free otherwise. TCP on 127.0.0.1, one client at a time, one JSON
  object per line: `{"id", "cmd", ...args}` answered by `{"id", "ok": true, "result"}` or
  `{"id", "ok": false, "error"}`. What we need: `ping` (`version`), `status`, `read_mem` (`addr`,
  `len` → `hex`), `pad_set` (`port` 0-3, `buttons` by name, `main`/`c` `[x, y]` 0-255, `l`/`r`
  0-255), `pad_clear`, `wait_frame` (`frame` or `input_polls`), `pause`/`resume`/`frame_advance`.
  `input_polls` counts the game's own pad reads, one per game frame. The launcher's installed
  Dolphin (v0.2.42; on Linux `~/.config/Brawl Online/netplay/usr/bin/project-plus-dolphin`)
  contains it; not run yet.
- **Memory** (Brawl Online `docs/brawl-memory-map.md`, verified live on an NTSC-U Rev 1 disc with P+
  v3.2; Rev 2 has the same layout; the launcher now ships P+ v3.2.1, so re-check): fighters through
  the ftEntryManager at `0x80624780`. Documented: damage, stocks, position and the previous one,
  facing, action (status kind), motion kind and frame, fighter kind. Not yet: ground or air, jumps
  left, shield, invulnerability, projectiles.
- **Replays** (Brawl Online `docs/design/replays.md`): `.brep`, a chunked container with the magic
  `89 42 52 50 0D 0A 1A 0A`. Chunks: `INFO` (JSON metadata), `SETP` (the match setup), `FTSP` (JSON:
  the fighter memory layout), `FRMS` (each frame's inputs and checksums, 60 frames a chunk), `FTRM`
  (each frame's raw fighter memory, per port), `ENDG`. The launcher keeps them under its config
  folder (`~/.config/Brawl Online` on Linux).
- **slippi-ai's inputs** (medium-v2's config): per player `percent`, `facing`, `x` and `y` (×0.05),
  `action` (a Melee action id, one-hot of 0x18F), `character` (a Melee internal id, one-hot of
  0x21), `invulnerable`, `jumps_left`, `shield_strength` (×0.01), `on_ground`, and Nana; the stage
  (one-hot of 64), Randall, Fountain's platforms and items (projectiles). The controller: buttons,
  both sticks, the shoulder. 21 frames of delay. 12 characters: Captain Falcon, Falco, Fox, Ice
  Climbers, Jigglypuff, Luigi, Marth, Peach, Pikachu, Samus, Sheik, Yoshi.
- **Licenses:** Brawl Online's `harness/` and `docs/` carry no license (its Dolphin is
  GPL-2.0-or-later, its game code MIT). We write our own code from its documented protocol and
  facts, and copy none of its code.

## Phases

| Phase | What | Done when |
|---|---|---|
| 0. Live link | Boot P+ offline; read both fighters every frame; drive one port | A scripted P2 moves while the owner plays; the values match the HUD |
| 1. First play | Translation tables; slippi-ai's agent plays through them | medium-v2 plays Falco, Fox and Marth in P+ |
| 2. Learn P+ | `.brep` → slippi-ai training data; fine-tune medium-v2 on P+ games; then Gomi's Falco on the owner's | Lower error on held-out P+ games |
| 3. Later | RL self-play, Mario, the rename | The owner's call after phase 2 |

## Sessions

1. **P+ live link** (phase 0): `pplus_link.py` (finding Brawl Online's Dolphin, card and disc; the
   throwaway user folder; the harness client), `pplus_state.py` (the fighter fields, read live; it
   owns their decoding), `pplus_dump.py`, `check_pplus.py`, tests.
2. **P+ replays and translation tables:** `brep_read.py` (the container, inputs and raw fighter
   memory per frame), `pplus_tables.py` (P+ → Melee: characters, stages and their coordinates,
   action states, units), a coverage report over the owner's replays, tests.
3. **slippi-ai plays P+** (after 1 and 2 merge): phase 1, and Melee / Project+ in the launcher.
4. **P+ fine-tune and Gomi's Falco** (after 1 and 2 merge): phase 2.

Rules for all of them:

- The disc, the P+ card, the Brawl Online folder and the owner's replays are read only: never
  written, committed, copied into the repo or sent anywhere. Tests use synthetic data.
- Calibration (stick values, shield and jump units, stage coordinates) is checked in the game or in
  replays, never guessed.
- Each session writes only its own files and its own section below; CLAUDE.md, NOTES.md and the
  README change when the sessions merge.

## Session notes

### 1. Live link

All checked live on 2026-12-11 on the owner's CachyOS machine. The setup:

- Brawl Online's Dolphin v0.2.42 (Linux), P+ v3.2.1 (from `netplay/pplus/pplus.json`), an NTSC-U
  Rev 2 disc (RSBE01).
- `python3 tools/agent/check_pplus.py` passed 16 of 16, twice, with identical results.
- `pplus_dump.py --match` prints the state live.

**Boot** (`pplus_link.py`)

- The command: `-u <throwaway user> -b -e "<P+ Netplay Launcher .dol>"` plus `-C` overrides:
  - the disc and the card;
  - SD sync off;
  - port 2 a Standard Controller (`SIDevice1=6`), ports 3-4 none;
  - replays, streaming and analytics off;
  - offline input delay 0;
  - `--harness-port`.
- Boot reaches the character select with no input. The harness answers protocol 1.
- The user folder copies the launcher's Config and Wii NAND but not `Online`. The card is a reflink
  on btrfs (a copy elsewhere).
- GCPad1 stays the player's own mapping. GCPad2-4 are bound to nothing, so only the harness drives
  them.
- **Crash fix:** Dolphin crashed at start in NVIDIA's EGL (`libnvidia-egl-wayland2`) when it
  inherited `EGL_PLATFORM=wayland` from the desktop app. `Link` drops that variable.

**Reading**

- A harness `read_mem` costs about 16 ms whatever its size (4 B to 64 KB). Dolphin's CPU-thread
  guard waits on the GPU thread. Back-to-back reads drop the game to 5.5 fps. Pausing, VSync,
  batching and single core don't help.
- So the per-frame state comes from Dolphin's **MemoryWatcher** instead (`pplus_state.py`):
  - Pointer chains in `User/MemoryWatcher/Locations.txt` are read at each frame's end. The changed
    values arrive as one datagram on a Unix socket, exactly one per frame (1,500 in 25 s).
  - The socket must be bound before boot: a value is sent only when it changes.
  - It must be drained all the time, because Dolphin's send blocks when the queue is full.
  - `read_mem` is left for one-off reads (the CSS roster, the stage tables).
  - **Windows gap:** Dolphin builds MemoryWatcher only on Linux and macOS. On Windows the reads
    need another route.

**Addresses** (P+ v3.2.1, Rev 2; the Rev 1 / v3.2 map in Brawl Online's docs held for everything
it lists)

- **Fighters.**
  - `[0x80624780]` = entries, stride 0x244, 4 used.
  - An unused entry reads 0xCCCCCCCC: its player number +0x58 ≥ 4.
  - Entry fields:
    - +0x08: the active instance in byte +0x0A;
    - +0x28: ftOwner*, which points to data with damage f32 +0x24 and stocks +0x34;
    - +0x34 + 8·instance: Fighter*;
    - +0x58: port;
    - +0x5C: gmCharacterKind (Fox 7, Falco 0x15).
- **Fighter.**
  - +0x110: ftKind (Fox 6, Falco 0x13).
  - +0x60 → +0xD8: the module enumeration:
    - **+0x08 motion:** kind +0x58, frame f32 +0x40.
    - **+0x0C posture:** x +0x0C, y +0x10, the previous x/y +0x18/+0x1C (speed = difference),
      facing f32 +0x40 (±1).
    - **+0x14 situation:** +0x2C is 0 on the ground, 2 in the air, 5 dead. 1 (cliff) was not seen.
    - **+0x1C collision hit:** +0x6A0 is 0 normally, 2 during a spot dodge's intangibility,
      3 while dead and on the respawn platform.
    - **+0x64 work manage:** +0x20 instance work; its ints* +0x0C [1] is jumps used (0/1/2); its
      floats* +0x14 [3] is the shield (60.0 full; it drains about 0.27 a frame held and
      regenerates).
    - **+0x70 status:** the action (status kind) at +0x34.
    - **+0x5C:** the processed main stick, x f32 at +0x38 and y at +0x3C (used for the
      calibration).
- **Scene:** the first 8 bytes of `[[[0x805A0060]+4]+0]` name it: `scSelctC` (CSS), `scSelSta`
  (SSS), `scMelee` (match), then `scMemory` after the match.
- **Match:** `[scMelee+0x54]`, with started u8 +0xDF, game set u8 +0x74 and frames elapsed +0xE4.
  At an 8-minute time-out, game set went to 1 at frame 28,800.
- **Stage:** `[[0x805A00E0]+8]+0x1A` u16 (Battlefield 1, FD 2). The Battlefield spawns are
  (±38.8, 27.21) on the side platforms, and the sides vary between runs.
- **Action ids seen:**

  | Id | Action |
  |---|---|
  | 0 | wait |
  | 3 | dash |
  | 4 | run |
  | 10 | jump squat (5 frames, Falco) |
  | 11 | jump |
  | 12 | aerial jump |
  | 14 | fall |
  | 22 | landing |
  | 25 | Landing_Fall_Special (wavedash) |
  | 26, 27, 28 | guard on, guard, guard off |
  | 30 | spot dodge |
  | 31 | roll |
  | 33 | air dodge |
  | 36 | jab |
  | 68 | damaged (light) |
  | 124 | run brake |
  | 190 | respawn platform |
  | 267 | dead |

- **Checked against the game:**
  - A Fox jab put Falco from 0 to 4%.
  - Running off the stage cost a stock; damage went back to 0.
  - A HUD screenshot matched the decoded stocks, percents and positions.

**Menus** (`pplus_menu.py`, closed loop on watched values; character select to GO in about 12 s)

- **CSS player areas:** `[[[[0x805A0060]+4]+0x400]+0x44+4p]`. Fields:
  - kind +0x1B4 (1 human);
  - the hand +0x1A8 (x f32 +0x90, y +0x94, target +0x80: 7 over the grid);
  - the character under it +0x1B8 (0x28 none);
  - the token bytes +0x1F8 (in hand, flying).
- **CSS layout:** the icon order is at 0x80680DE0 (43 bytes, 0xFF after). The rows alternate 9 and
  8 icons, 6.3 apart, from y 13, 3.25 apart.
- **SSS:**
  - The task is `[[[0x805A0060]+4]+0x3AC]`.
  - Its cursor `[task+0x200]` has x +0x3C and y +0x40.
  - The hovered item is +0x244 (page position + 2), and taken is +0x224.
  - Page tables are at 0x8042C524 (count + slots, stride 0x28), with slot → kind at
    0x8042C5EC + 2·slot.
  - Icons: rows of 7, 6.4 apart from x −18.8, rows 5.05 apart from y −5.
- A on each port joins it. Start on port 1 opens the SSS. A on a stage starts.

**Calibration** (`pplus_link.melee_stick` / `melee_trigger`)

- **Main stick:** P+'s value is (raw − 128) × 0.010325.
  - 0 for |offset| ≤ 27, and ±1.0 from 97.
  - The vector is clamped to length 99, so a diagonal caps at 0.7227 per axis from (72, 72).
  - x and y behave the same.
  - Melee's value is m/80 with nothing below 23.
  - For each Melee m (0..80) the closest P+ offset is: 0 below 23, then 28, 29, 30, 31, 33 … 96, 97.
    `melee_stick` computes it; the test holds the measured table. Max error is 0.005.
- **C-stick:** a one-frame full tilt on the frame it crosses offset 52 (50 does nothing), as a smash
  input. So the same table carries over.
- **Triggers:** analog L or R alone shields from raw 45 (44 does not, on either). How deep they are
  pressed changes nothing: the drain is the same at 50, 255 and digital R, so there is no light
  shield. slippi-ai's shoulder is 0 or 43..140, and `melee_trigger` makes any 43+ at least 45.

**Timing**

- **Input latency:** a `pad_set` sent right after frame F's datagram shows in frame F+2's. That
  held for dash, jump squat, shield and jab.
- **Per-frame round trip** (decode + `pad_set` answered): p50 0.34 ms, p99 0.64-0.72 ms (two runs
  of 295 frames, none skipped). An earlier run: p50 0.32 ms, p99 0.57 ms over 264 frames.
- `frame_advance` costs about 2.5 ms a call; the check runs free instead.

**Still unknown**

- **Jumps left:** only jumps used is read. The maximum per character (Jigglypuff, Kirby, Meta
  Knight) is not found yet.
- **Cliff:** situation 1 was not seen.
- **Respawn:** after a timed-out respawn platform the fighter was not invulnerable. A platform left
  early was not tried.
- **Projectiles:** not read.
- **Zelda/Sheik and Nana:** instance switching and Nana are untested.
- **Windows:** live state there needs something other than MemoryWatcher (see above).
- **P1 by a human:** not yet tried. The harness's `pad_clear` hands port 1 back to the player's
  controller, and the check notes whether P1 moved.

### 2. Replays and tables

Nothing yet.
