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

Done 2026-12-11: `brep_read.py`, `pplus_tables.py`, `pplus_coverage.py`, their tests (synthetic
`.brep` only). Measured on the owner's 98 local replays (P+ v3.2.1, Brawl Online Dolphin v0.2.42,
all 1v1, ports 1 and 2); aggregates only below.

**Reader.** All 98 parse with no error: every chunk's CRC, the trailer, FRMS and FTRM frames
contiguous and equal in number, and ENDG's `firstFrame`/`lastFrame` the FRMS range (frames count
from 0 at `startFrame`). FTSP is the same 2256-byte layout in all. The decoded fields (`FIELDS` in
`brep_read.py`, marked `shortcut:`: `pplus_state.py` owns the full decoding) match on all 196
fighter tracks: `entry+0x5C` is INFO's `characterId`, and the last frame's `owner+0x34` stocks and
`owner+0x24` damage are ENDG's. Ground or air is `situation+0x2C` (BrawlHeaders'
soSituationModuleImpl `m_kind`): 0 ground, 1 ledge, 2 air, 5 seen around KOs. Pads stay raw
(`pad_fields`: buttons, signed stick bytes, trigger bytes).

**Action states** (`python3 pplus_coverage.py ~/"Brawl Online"`, share of frames whose status maps):

| Fighter | Frames | Mapped | | Fighter | Frames | Mapped |
|---|---|---|---|---|---|---|
| Falco | 813,587 | 100.00% | | Lucas | 41,468 | 88.43% |
| Marth | 306,502 | 100.00% | | Roy | 25,876 | 95.58% |
| Mario | 206,161 | 97.21% | | Ivysaur | 23,192 | 76.07% |
| Wolf | 161,444 | 91.54% | | Sheik | 15,230 | 100.00% |
| Captain Falcon | 127,890 | 100.00% | | Luigi | 14,056 | 99.69% |
| Link | 109,795 | 90.57% | | Ike | 12,722 | 96.20% |
| Wario | 75,142 | 93.86% | | Pit | 12,343 | 93.15% |
| Samus | 73,766 | 99.95% | | Squirtle | 12,158 | 90.72% |
| Bowser | 65,408 | 89.75% | | Sonic | 10,912 | 96.11% |
| Peach | 58,377 | 99.33% | | Toon Link | 9,325 | 93.21% |
| Fox | 29,159 | 100.00% | | Meta Knight | 7,733 | 96.83% |

All 22 fighters: 97.43% of 2,212,246 frames. Every common status (below 0x112) seen maps, both
players', except Brawl-only moves (tethers 0x7F-0x81, Pit's glide 0x84-0x88). What is left is the
specials of fighters not yet in `SPECIALS`. Fox's, Falco's and Marth's special motions keep Melee's
order from motion 0x1CE (Melee's 341), which their sequences confirm (start, loop, end; ground,
air); P+'s Falco has a reflector of his own (other motions, its hit in status 0x118). Falcon's,
Samus's, Peach's (P+'s float is status 0x11E), Sheik's and Luigi's do not keep that order: placed
one by one from their sequences, seen motions only. Melee's ids are the decomp's
(`src/melee/ft/kinds/*/forward.h`).

**Stages.** P+ side: the extremes of grounded x at the main platform's height (`EDGE_GROUND_POSITION`'s
measure) and the heights fighters stood at; Melee side: libmelee's `melee.stages`. Transform
`x' = sx·x + ox`, `y' = sy·y + oy` (`pplus_tables.stage_transform`):

| P+ stage (id) | Edges | Ground y | Platform used | Melee stage | sx, ox, sy, oy |
|---|---|---|---|---|---|
| Battlefield (1) | ±68.40 | 0 | 54.40 (top) | Battlefield | identity |
| Final Destination (2) | ±85.55 | 0 | none | Final Destination | 1.0002, 0, 1, 0 |
| Pokémon Stadium 2 (46) | ±89.09 | -0.80 | 26.30 (side) | Pokémon Stadium | 0.9850, 0, 0.9225, +0.738 |
| Dream Land (45) | ±77.28 | 0 | 51.40 (top) | Dream Land | ~identity |
| Fountain of Dreams (31) | ±63.35 | 0 | 43.80 (top) | Fountain of Dreams | 1, 0, 0.9760, 0 |
| Yoshi's Story (42) | ±56.0 | -5.0 (centre) | 37.0 (top) | Yoshi's Story | 1, 0, 1, +5.0 |
| Temple of Time (9) | ±64.60 | 0 | 27.10 (side) | Battlefield, approx. | 1.0588, 0, 1.0037, 0 |
| Smashville (33) | -69.06 / 70.25 | 0.1 | moving | Battlefield, approx. | 0.9820, -0.584, 1, -0.1 |
| Green Hill Zone (35) | ±60.0 | -20.0 | none | Final Destination, approx. | 1.4261, 0, 1, +20 |
| Frigate Husk (12) | ±78.87 | 0 | one, centre | Final Destination, approx. | 1.0849, 0, 1, 0 |
| Luigi's Mansion (4) | ±80.55 | 48.8 | 74.4 (side) | Pokémon Stadium, approx. | 1.0894, 0, 0.9766, -47.66 |
| Delfino's Secret (3) | ±80.54 | 48.8 | 74.4 (side) | Battlefield, approx. | 0.8493, 0, 1.0625, -51.85 |
| Bowser's Castle (6) | ±63.30 | 0 | uneven | Fountain of Dreams, approx. | 1.0008, 0, 1, 0 |
| Yoshi's Island (13) | -56.81 / 59.65 | 11.6 | 60.8 (top) | Yoshi's Story, approx. | 0.9617, -1.366, 0.8537, -9.90 |
| Wario Land (28) | ±58.23 | 11.6 | 36.5 (side) | Yoshi's Story, approx. | 0.9617, 0, 0.9418, -10.93 |
| Sky Sanctuary Zone (67) | -78.85 / 78.55 | 0 | uneven | Dream Land, approx. | 0.9818, +0.147, 1, 0 |

P+'s Battlefield, Final Destination and Dream Land are Melee's within 0.03 (platform edges too: BF
sides 20-57.6, top ±18.8; DL sides 31.7-61.4). Pokémon Stadium 2 is 1.5% wider with platforms 2.1
higher and its floor at -0.8; Fountain's top platform is 43.80 (Melee 42.75); Yoshi's Story is
Melee's lowered by 5. Ledge hanging (Cliff_Wait) puts fighters about 2-3 outside the edge (BF: ±70.7,
libmelee's ledge 71.3), by character; not used for the transform.

**Units.** Shield: P+'s codeset sets Max Shield Strength to 60 (`Injects/Fighter/Constants.asm`,
"[50->60]"), Melee's value, so it passes unchanged. Jumps left: Melee's is max jumps - jumps used
(`src/pc/slp.c`); Brawl's instance work int `Jump_Count` counts jumps used, the ground one included,
against the fighter's total jumps (P+'s grab code reads it at `[fighter+0xD0]+0x3B0`), so
`jumps_left(used, total)`. Neither value is in the replays' blocks: the live link reads them.

**Still unknown:**

- Stages never played in these replays (45 of P+'s 61) have no transform: `stage_transform` gives
  None. The approximate stages' Melee choices are by width and platforms; moving or uneven
  platforms (Smashville, Fountain's sides, Bowser's Castle, Sky Sanctuary) are not lined up.
- Specials of medium-v2's Ice Climbers, Jigglypuff, Pikachu and Yoshi (in no replay here), and
  of every fighter not in `SPECIALS`; Falcon's ground dive, dive catch and throw, Peach's bomber,
  Sheik's transform and Samus's ground screw attack (not seen).
- Choices by nearest action, not checked in Melee: a dead fighter's direction (always
  `DEAD_DOWN`), `Standby` between a KO and the respawn (`DEAD_DOWN`), Brawl's one Rebirth status
  (`ON_HALO_WAIT`, no descent), `Turn_Dash` as `TURNING`, wall jumps as `WALL_TECH_JUMP`, Brawl's
  separate smash charge statuses folded into Melee's smash.
- Jump_Count's exact behaviour (when it resets, what a walk-off does), the shield work float's
  address, and the stick calibration: the live link's.

### 3. slippi-ai plays P+

Worked on 2026-12-11, on the owner's CachyOS machine. Brawl Online updated itself that day: Dolphin
v0.2.44 (session 1 had v0.2.42), still P+ v3.2.1 on an NTSC-U Rev 2 disc.

**How it runs** (`pplus_agent.py`, in slippi-ai's Python)

- **Boot and seats:**
  - `pplus_link.Link` boots P+ offline.
  - `pplus_menu` seats the AI on port 2: it joins, then places its token.
  - The player has port 1 and picks their character and the stage.
- **Each game frame** (a MemoryWatcher datagram):
  - `pplus_state` decodes the state.
  - `pplus_tables.melee_player` maps both fighters, with the stage's `stage_transform`.
  - The result is a `melee.GameState` for `slippi_agent.SlippiBrain.step`, unchanged (async
    inference, as in Melee).
  - Its `FakeController` pad goes through `melee_stick` / `melee_trigger` to `pad_set`.
  - One step a game frame. A paused game (the frame counter unchanged) holds the pad.
  - Python's thread switch interval is 0.5 ms, not 5 (`sys.setswitchinterval`). Each socket call
    hands the GIL to the model's inference thread and back. At 5 ms that wait was most of a step:
    p50 5.7 ms, and 12% of frames missed.
  - `--trace FILE` writes one JSON line a step: P+'s fighters, what the AI saw, its pad.
- **Frame numbers:** the match's first frame with both fighters is Melee's -123, where the agent
  resets. After that the frame follows P+'s game frame counter, so a missed frame shows as a gap.
- **The AI's fighter:** Falco, Fox or Marth (`--character`, random by default).
  - These three had their CSS id and ftKind checked live: CSS 0x13 / 0x07 / 0x11, ftKind 0x13 /
    0x06 / 0x11.
  - Another fighter on the AI's port stands still for the match, with a log line.
  - So does the AI when the other port's P+ fighter has no Melee stand-in.
- **What `slippi_db.parse_libmelee` reads, and where it comes from:**

  | Field | From P+ |
  |---|---|
  | per player: percent, facing, x, y, action, character, jumps left, shield, on ground, invulnerable | `melee_player` |
  | stage | the transform's Melee stage |
  | items and projectiles | none: Falco's and Fox's lasers are invisible to the AI |
  | Randall | computed from the frame, on Yoshi's Story only |
  | Fountain's platforms | 0 |
  | Nana | none |
  | the controllers | neutral (medium-v2 embeds none) |

  A stage `stage_transform` doesn't know is read as Battlefield, unscaled, with a log line.
- **Match end and restart:**
  - At game set the pad goes neutral.
  - The results screen (`scVsResu`) goes on only once every port pressed Start, and only a press
    it saw begin counts: a Start held from before does not. The AI taps Start every second, so
    the player's one Start takes both back.
  - Back on the character select, both players are still seated with their characters (token
    placed, `under` the character), so the AI is not picked again.
- **Boot from v0.2.44:**
  - Its card opens Brawl Online's Online menu (`muMenuMa`), not the character select.
  - `pplus_menu.to_css` goes B (main menu), up (Versus), A, then A (Fight!). It doesn't read the
    cursors; it retries once through the title screen.
  - Then the player's port is handed back (`pad_clear`).
  - A loaded machine can stall the boot for over 2 s, so the menus now wait up to 10 s for a frame.

**Fields checked live**

- **Total jumps** is `[[[fighter+0x60]+0xD0]+0x3B0]`.
  - In P+'s Grab.asm, r21 is the module accesser (`fighter+0x60`), not the fighter. Session 2's
    `[fighter+0xD0]+0x3B0` read a pointer.
  - It reads 2 for Marth, Falco and Fox.
  - It is now in `pplus_state` (`total_jumps`), and `melee_player`'s `jumps_left` uses it.
  - No change to `melee_player` itself. Multi-jumpers (Jigglypuff) are not checked.
- **The ledge:** situation 1 is the ledge, seen live for both fighters on Battlefield and FD.
  - Status 0x74 (catch) maps to Melee's CLIFF_CATCH and 0x75 (wait) to CLIFF_WAIT.
  - Jumps used goes back to 0 on the ledge, so jumps left is the total, as in Melee.
  - The AI left the ledge only by dropping, 15 times: stick down, often with a jump, 9 to 19
    frames after the catch (Marth once hung for 351 frames).
  - Climbing, rolling, attacking and jumping from the ledge never came up, so their statuses'
    mappings are not checked live.
- **Facing:** P+'s facing is +1 to the right, as in Melee (stick right: +1).
- **Unmapped statuses:** none in about 36,000 frames of Falco, Fox and Marth against Fox and Falco.

**Playing**

The owner has not played it yet. Everything here is from the smoke check, where P1 stands still.

- **The smoke check:** `pplus_agent.py --smoke [--character falco] [--opponent fox] [--stage fd]`.
  - It boots P+, goes to the character select, starts a match with P1 idle, and plays it out
    (240 s at most).
  - It goes through the results screen back to the character select, checks the AI is still
    seated, and starts a second match.
  - It prints a PASS / FAIL report: menus, the AI's fighter, total jumps, frames missed, step
    time, the AI's actions, damage on P1, the restart. Ledge frames, unmapped statuses and the
    load average are info lines.
- **The four runs** (after the switch-interval fix, load average 5 to 7 on 16 CPUs): Falco on FD,
  Fox on Battlefield, Marth on Battlefield, Marth on FD. Each passed 9 of 9.

  | AI | Stage | Idle P1 | 4 stocks taken in | AI stocks lost |
  |---|---|---|---|---|
  | Falco | FD | Fox | 67 s | 0 |
  | Fox | Battlefield | Falco | 143 s | 0 |
  | Marth | Battlefield | Fox | 159 s | 0 |
  | Marth | FD | Falco | 218 s | 0 |

- **Step time and frames missed:**
  - A step runs from the frame's datagram to `pad_set` answered.
  - Over the four runs: 0 frames missed in 36,418 steps. Step p50 2.8 to 3.0 ms, p99 5.3 to
    5.7 ms, max 10.7 ms. A 60 s run at load 10 also missed none.
  - Before the fix, at load 15 to 29 (session 4's training on the same machine), steps took
    p50 20 to 33 ms and a third to a half of the frames were missed. The AI then lost stocks on
    its own: Falco 3, Fox 4.
  - The model alone slows down as much on a saturated machine: `slippi_agent.py --probe` gave
    p50 18 to 42 ms there, against 0.24 ms idle. TensorFlow's thread count didn't change that.
    A loaded machine still costs frames; how much after the fix is not measured.
- **How it plays,** from the traces (share of the AI's frames, as the Melee actions it saw):
  - **Falco:** in the air most of the time. Jumps and falls 28%, aerials 15%, specials 10%,
    wavedashes and wavelands 7%. A press a minute: Y 68, B 32, L 28.
  - **Fox:** much the same, with more shield (6%) and airdodges.
  - **Marth:** on the ground. Standing and walking 33%, dashing and running 16 to 23%, grabs and
    throws 2 to 8%, aerials 4 to 10%.
  - All three recover to the ledge and back, and none lost a stock on its own.
  - It has never faced a P1 who fights back: lasers, shine and other projectiles are invisible
    to it, and P+'s physics are close to Melee's but not the same.
- **Input delay:** a `pad_set` made after frame F's datagram shows in frame F+2, one frame later
  than in Melee. `SlippiBrain` still assumes no console delay, so the AI acts a frame later than
  medium-v2 expects. Not changed.

**Windows** (nothing built; the owner put it off on 2026-12-11)

Dolphin builds MemoryWatcher on Linux and macOS only. The options:

1. **Read Dolphin's memory from outside, as Dolphin Memory Engine does. Recommended.**
   - Dolphin keeps the emulated RAM in one shared-memory object mapped into its own process. On
     Linux that is `/dev/shm/dolphin-emu.<pid>`: MEM1 (32 MiB) at offset 0, MEM2 (64 MiB) at
     0x2040000.
   - The agent starts Dolphin, so it may read its child:
     - Linux: `/proc/<pid>/mem`.
     - Windows: `OpenProcess` with `PROCESS_VM_READ`, then `VirtualQueryEx` for the `MEM_MAPPED`
       regions of those sizes (`RSBE01` at MEM1's start), then `ReadProcessMemory`.
     - Python's ctypes is enough: no new dependency.
   - It follows the same `Locations.txt` chains, so `pplus_state.decode` stays as it is.
   - **Prototype** (Linux, a live match, 600 frames, reading right after each MemoryWatcher
     datagram):
     - Every match and fighter line equalled MemoryWatcher's on every frame: 0 of 43,800
       line-frames differed.
     - All 167 lines (492 reads, one syscall each) took p50 2.0 ms, p99 3.1 ms. One read a struct
       would cut that.
     - The game frame counter (MEM2 0x901812B4) had already moved when the datagram arrived:
       p50 0.03 ms, max 0.16 ms. So Windows can find each frame by polling it.
     - Not measured yet: whether a read at the counter's change catches a frame half-updated.
       Measure it on Linux against MemoryWatcher, then on Windows.
     - The script is in the shared session notes, not in the repo.
   - **Cost:** one module of about 150 lines (find the views, read the chains, the `Watcher`'s
     `poll`/`state`), tests on a fake memory, then a check on a Windows PC with Brawl Online (CI
     has no Dolphin). It works with Brawl Online's Dolphin as shipped.
2. **The harness's `read_mem`:** about 16 ms a call whatever the size, stalling emulation. No.
3. **MemoryWatcher on Windows:** it uses Unix datagram sockets, and Windows' AF_UNIX has streams
   only. Brawl Online would have to port and ship it.
4. **A harness command streaming watched values at each frame end:** the cleanest, but it is
   Brawl Online's to add (their `harness/` has no license for us to patch).

**Entry points**

- **`play.py --game pplus [--character falco|fox|marth|random]`:**
  - It sets up slippi-env and medium-v2 as for Melee, then runs `pplus_agent.py`.
  - Ctrl+C or the launcher's Quit stops the agent, which closes Dolphin.
  - No Melee disc is needed: P+'s disc is Brawl Online's.
  - Linux only: on Windows it fails and says why.
- **The launcher:**
  - A "Play" box: Melee or Project+, and the AI's P+ fighter (not shown on Windows).
  - Project+ greys out the AI choice and Gomihyu, needs no Melee disc, and shows P+'s status lines.
  - Melee's play.py arguments are unchanged (tests).

**Still open**

- **The owner's match:** a P+ match against slippi-ai, launched from the launcher (Project+), on
  Linux. How it plays against someone who attacks is unknown.
- **Windows:** the external memory reader above is recommended and not built: the owner said
  "not now" (2026-12-11). P+ play stays Linux only.
- **The extra frame of input delay.** Telling `SlippiBrain` about it would change
  `slippi_agent.py`, which this session kept as it is.
- **Not read from P+:** items, projectiles and Nana (Ice Climbers).
- **Fighters:** only Falco, Fox and Marth have their CSS ids checked. medium-v2's other
  characters need theirs read before they can be offered.
- **Total jumps** is checked for two-jump fighters only.
- **Stages:** only those `stage_transform` measured are mapped; other stages are read as
  Battlefield.
- **The menus:** `to_css` drives Brawl Online 0.2.44's Online menu without reading its cursors.
  A Brawl Online update that changes that menu breaks it; the smoke check shows it at once.
- **No restart:** an agent crash closes Dolphin. Unlike Melee's `play.py`, nothing restarts the AI
  mid-session.
- **Ledge options:** climbing, rolling, attacking and jumping from the ledge are not checked live.

### 4. Fine-tune and Gomi's Falco

Done 2026-12-11 on the owner's machine (RTX 2070, 16 threads; slippi-ai's TensorFlow runs on the CPU
there). `pplus_dataset.py`, `pplus_train.py` (over `gomi_train.py`'s code), tests with synthetic replays
only. The owner's replays are in `~/Brawl Online` (not under `~/.config`); all the
numbers below are aggregates over the 98 there.

**Dataset** (`pplus_dataset.py`): per replay, the parquet `Game` and the metadata row slippi_db makes
of a `.slp` (`parse_slp`), named by the file's md5, so slippi-ai's learner and `gomi_train` take them
unchanged.

- **Built:** 96 of 98 replays (1,100,219 frames); the other 2 are shorter than a minute (slippi_db's
  `MIN_FRAMES`). All 96 pass slippi_db's `check_game_data`. 20 s to check them all with `python3`,
  33 s to write them in slippi-env (442 MB of parquet, uncompressed as slippi_db's default).
- **Fields:** read by `pplus_state`'s own Locations chains, found in the replay's FTSP blocks
  (`fields()`: a Locations chain reads a pointer at every step, an FTSP block's chain at every step
  but its last). That folds `brep_read.FIELDS`'s `shortcut:` offsets into what `pplus_state`
  documents: on the real layout the two agree on all ten shared fields (a test holds them together).
  For `pplus_state.py`'s docstring at merge (I didn't edit it): situation 1 (ledge) is seen in the
  replays and 5 around KOs; FTSP names module +0x1C collisionAttack and +0x20 collisionHit, where
  `pplus_state` calls +0x1C the collision hit module.
- **Not in the blocks:** jumps used and the shield (behind instance work pointers) and the hit
  status (+0x6A0, past the 128 bytes kept). Checked by searching every word of every block for a
  shield-like float and a jumps-like int: none.
- **Players:** `pplus_tables.melee_player()` per frame, nothing else. Frame alignment: FRMS frame i's
  pad and FTRM frame i's state pair like slippi's pre and post frames (an X or Y press shows jump squat
  in the same frame's block 180 times of 184, an A from Wait changes the status in the same frame 57
  of 57).
- **Controllers:** the inverse of live play's calibration. A stick offset o (the pad's signed byte)
  becomes the Melee axis that `pplus_link.melee_stick` turns back into o: 0 below its first live
  offset (28), else round(o × 0.010325 × 80), clamped to ±80 (exact for every Melee value, a test
  checks all 161). P+'s vector clamp (length 99) comes first and Melee's circle
  (`controller.melee`) last, so a full diagonal is Melee's 56, 56. Triggers: under 45 is 0 (P+
  doesn't shield there), else min(raw, 140), the shoulder is the larger / 140. Buttons: the same bits
  as Melee's.
- **Neutral, as live:** no items, Randall at 0, Fountain's platforms at 0, no Nana. Session 3 decides
  what live play sends; this dataset uses zeros, to be aligned at merge if session 3 differs.
- **Characters:** a game with an ftKind not in `pplus_tables.CHARACTERS` is left out (none here). The
  row also keeps `pplus.playable` per side (`pplus_tables.playable`).

**Shield and jumps used: derived from the status sequence** (`derive()`), not from playback.
Playback in Brawl Online's Dolphin would mean about 5 hours of real-time replay for 1.1 M frames,
plus driving its replay player from the harness, which its docs don't cover; the derived values
are features the network sees, not targets it learns. The rules, Melee's where P+'s aren't known:

- **Shield:** 60 at start and after a KO (Dead, Standby, Rebirth); −0.27 a frame in Guard_On, Guard
  and Guard_Damage (session 1's live drain); +0.07 otherwise (Melee's regeneration, not measured in
  P+); 0 while broken, 30 after (Melee's, not measured). Hits on the shield cost only the drain:
  their damage isn't in the replay. Lowest derived value 11.05; median of each fighter's lowest 48.1.
- **Jumps used:** 0 on the ground; 1 on leaving it (a jump or a walk-off, Melee's
  `ftCommon_8007D5D4`) and on the ledge (Melee's catch is an air state with the ground jump spent);
  +1 on each Jump_Aerial or Fly start (Fly is Meta Knight's and Pit's further jumps here) or restart;
  all once in Fall_Special. Total jumps: 2, except Meta Knight and Pit at 3, the most seen in one
  airtime (a lower bound: the live link reads the real total). Shares: jumps left 0 9.8%, 1 33.0%,
  2 56.7%, 3 0.5%.
- **Intangible:** Rebirth, Cliff_Catch, and the dodges' Melee frames (spot dodge 2-15, rolls 4-19,
  air dodge 4-29; P+'s motion frame is 0 on a status's first frame). 5.3% of frames.

**Fine-tune** (`pplus_train.py`, a thin layer over `gomi_train.py`):

- `gomi_train.train` gained keyword arguments with the old defaults: the games, slippi-ai's
  character filter, `keep` (a side's `ReplayInfo` → bool), no owner (everyone's sides) and the words
  for its lines; `paths()` a directory name. The Melee run is unchanged (its tests pass).
- **P+ base:** from medium-v2, on every side whose fighter is `playable` (both players'): 93 games
  (16 held out by md5, `gomi_train.held_out`), 123 playable sides (Falco 66, Marth 32, Captain Falcon
  10, Peach 5, Samus 5, Fox 3, Luigi 1, Sheik 1); the 63 others (Wolf as Fox, ...) are only
  opponents. Saved as `<gomi>/pplus/model`, playing medium-v2's 12 characters (those in no replay as
  medium-v2 did; the short run's model below predates that and lists the 8 it trained on).
- **Short run** (100 steps, then `--minutes` stopped it at the first check): medium-v2 untouched
  1.38 error on the 16 held-out games' playable sides, the P+ base 0.86 after 100 steps (38% less).
  The error is slippi-ai's policy loss (the controller's negative log-likelihood) on 20 fixed
  held-out batches of 16 × 64 frames, as `gomi_train` measures it.
- **Speed:** about 7.8 s a step, uncapped (all 16 threads), with session 3's Dolphin and agent
  running beside it (load ~20 to 29; slippi-ai's data source takes 0.014 s a batch, so it's the
  network). A full base run is 2,583 steps (3 passes): about 5.6 hours at that rate. The owner's.
- **Priority:** `pplus_train.py` runs itself at nice 19, so a game played during a long run comes
  first. The desktop app starts processes at nice -8, so this matters (checked: -8 becomes 19). The
  frames live play missed during the short run were session 3's own bug (Python's GIL switch
  interval), not this load; with that fixed it misses none at load 10. So there is no thread cap: a
  niced run only takes idle CPU anyway.

**Gomi's Falco for P+** (`pplus_train.py --falco`): the owner (the connect code in the most files, 96
of 98, `gomi_train.owner_of`) has 58 Falco games (8 held out), trained from the P+ base into
`<gomi>/falco-pplus/model` (and `model.json`), which `slippi_agent.SlippiBrain` loads.

- **Short run** (100 steps from the short P+ base above): on the owner's 8 held-out Falco games,
  medium-v2 untouched 1.51, the P+ base 1.13, her P+ Falco 0.98 after 100 steps (35% less than
  medium-v2). The model loads in `SlippiBrain` (imitation, 21 frames of delay, Falco) and steps in
  `slippi_agent.probe` (p50 9.9 ms). Both short-run models are in the session's scratchpad, not in
  `gomi/`: the full runs replace them.
- **Speed:** about 7.4 s a step, uncapped under the same load; a full run is 1,827 steps, about
  4 hours at that rate.

**The owner's full runs** (slippi-env, main checkout, hours each, so not run here; pause, pick up and
`--minutes` as `gomi_train`; at nice 19 as above):

```sh
cd tools/agent
slippi-env/bin/python pplus_train.py            # the P+ base: gomi/pplus/model
slippi-env/bin/python pplus_train.py --falco    # then Gomi's Falco for P+: gomi/falco-pplus/model
```

**For session 3 and the merge:**

- Live play should send what the dataset assumes, or the dataset changes to match: items, Randall,
  Fountain's platforms and Nana at zero; the shield, jumps used and intangibility read live (the
  dataset's derivation stands in for them). Total jumps: live reads `[fighter+0xD0]+0x3B0`, the dataset
  uses 2 (3 for Meta Knight and Pit).
- `pplus_agent.py` can play `gomi/pplus/model` in place of medium-v2, and Gomi's persona
  `gomi/falco-pplus/model`; wiring both in is after merge.

**Still unknown:**

- The derived values against live ones: P+'s shield regeneration and post-break value, Jump_Count
  after a ledge catch, a walk-off and a hit, the dodges' intangible frames. A live check reading
  `jumps_used`, `shield` and `hit_status` beside `derive()` on the same frames would settle them.
- The full runs' held-out error, and whether the P+ Falco plays like the owner.
- Windows: training works there as `gomi_train` does; live P+ state doesn't yet (MemoryWatcher).

### 5. After the merge

Done 2026-12-11, on main, so live play and the training data agree.

- **Randall:** `pplus_dataset.to_arrow` places it from the frame on Yoshi's Story (frames numbered
  from Melee's -123, as `pplus_agent` does), the rule live play gets from
  `slippi_db.parse_libmelee`. Whether P+'s own cloud keeps Melee's cycle is not checked.
- **`derive()` against live values:** a live smoke match (the AI's Fox against an idle Falco on
  Battlefield, `pplus_agent.py --smoke --trace`), 5,757 frames a fighter, with `derive()` run on
  the same status sequence.

  | Value | Before | After |
  |---|---|---|
  | Jumps used, frames that agree | 89.3% (idle), 98.0% (AI) | 100%, 99.5% |
  | Intangible, frames that agree | 94.5%, 99.6% | 100%, 100% |
  | Shield, mean (max) off on the AI | 1.19 (7.0) | 0.64 (4.2) |

  The fixes:
  - The shield drains 0.28 a frame while guarding, not 0.27. Melee's regeneration (+0.07 a
    frame) is P+'s too.
  - Jumps used reads 0 on the ledge (situation 1) and while dead (5).
  - The intangible frames:
    - dead, rebirth and standby (live hit status 3);
    - Down_Stand (0x51) and Cliff_Attack (0x76) frames 1-22, measured on one motion each.

  What's left: Fox's up-B (0x114) uses up his jumps live from its first frame, but `derive()` only
  from Fall_Special. Hits on the shield aren't in the replays.
- **The trained models in play:** `play.py --game pplus` uses, in order:
  1. `--slippi-model`;
  2. with `--gomi`, `gomi/falco-pplus/model` playing Falco;
  3. `gomi/pplus/model`;
  4. medium-v2.

  The launcher's Gomi checkbox now works for Project+ and fixes the fighter to Falco. The
  launcher's window tests need `xvfb-run`, which this machine lacks, so they were skipped here.


### 6. Jumps, shield and the ledge

Done 2026-12-14 on the owner's machine (Brawl Online v0.2.44, P+ v3.2.1), from live traces: the AI
(Fox, Marth, Falco) against a scripted P1 that shields in cycles, techs and gets up
(`ai_p1.py`), and a scripted fighter that runs off, up-Bs and takes the ledge, then climbs, rolls,
attacks and jumps (`ledge.py`). Both scripts are in the session's notes, outside the repo.
`derive()` was run on each trace's status sequence and compared with the live values frame by frame.

**The hit status was the wrong field.**
- `pplus_state` read `[enum+0x1C]+0x6A0`. Module +0x1C is the *collision attack* module (FTSP
  names it). Its +0x6A0 only reached the hit module's status for Fox and Falco (hit - 0x1C); for
  Marth it read hit - 0x2F4, which never changed.
- So Marth, and any fighter laid out like him, was never intangible to the AI: not in a roll, a
  dodge or a ledge catch.
- The whole-body status is `[enum+0x20]+0x60` (the collision hit module).
  - It equals the old read on all 408 frames of a Fox scan.
  - It follows Marth's dodges: roll 4-19, spot dodge 2-18. Fox's spot dodge is 2-15.
  - Values: 0 normal, 1 invincible (after a respawn), 2 intangible, 3 dead or respawning.
- The replays keep it: FTSP's `collisionHit` block holds the module's first 0x80 bytes. So the
  dataset now reads intangibility instead of deriving it, and the dodge, getup and ledge windows
  need no table.
  - Six replays show it as expected: 2 in rolls, dodges, getups, techs, ledge catches, Cliff_Wait
    and the ledge options, 3 around KOs.

**The shield, live** (`derive()`'s rules now):

| | Live |
|---|---|
| Guarding (Guard_On, Guard) | -0.28 a frame, and once more on the frame after: P+ updates it a frame late |
| A hit on the shield | Drops on the frame Guard_Damage starts, or restarts at motion frame 0 for a multi-hit |
| Shield stun (Guard_Damage) | Holds: no drain, no regeneration |
| Otherwise | +0.07 a frame, except on frozen frames (hitlag: status and motion frame unchanged) |
| A break | 30 from the break's first frame (Shield_Break_Fly) to FuraFura's end, then +0.07 |
| Dead, Standby | Still regenerating; full (60) from Rebirth's first frame |

- **A hit's cost** follows its damage, which the replays lack, but the stun it causes is there:
  cost = 0.878 · n - 3.45, n the hit's Guard_Damage frames (to the next hit or the stun's end).
  - The hits, net of the late drain: Fox's dair 2.1, shine 2.9, nair 4.9; Marth's 2.8 to 8.8;
    Falco's (scripted, on a shield) 2.8 to 11.9.
  - A first fit on Fox's and Marth's 14 hits was off by 0.09, 0.88 and 0.68 on Falco's 3, which it
    hadn't seen.
  - The fit on all 17 is off by 0.33 on average and 0.65 at most; a flat mean is off by 2.62.
- **Derived against live**, on the traces:
  - Fox's: mean 0.13, max 2.1, against 1.93 with session 5's rules.
  - Marth's: mean 0.13, max 2.5.
  - The scripted hits on a shield: mean 0.25, max 1.3.
  - An AI Falco trace at load 21 missed 16% of its frames, which breaks the frame-by-frame rules,
    so it isn't counted.

**Jumps**
- **Up-B:** Fox's, Falco's and Marth's spend every jump from the first frame of status 0x114 (traced
  in the air: 127 Fire Foxes, 57 Fire Birds, 8 Dolphin Slashes, each with a jump left).
  - 0x114 is each fighter's SpecialHi in Brawl's numbering (0x112-0x115: N, S, Hi, Lw), and Fox's
    and Falco's follow-ups (0x117 travel, 0x118 fall) keep them spent.
- **Fox's and Falco's side-B** (0x113) spends them too, from the first frame, on the ground as well
  as in the air. Marth's (Dancing Blade) spends none.
- **P+ resets jumps used on landing, not on every ground frame.**
  - After a ground side-B they stay spent while Falco stands, until he jumps or lands again.
  - Leaving the ground (or the ledge, or the respawn platform) sets them to 1, whatever was spent:
    a ground Phantasm that runs off the edge reads 1, then all once helpless.
- After the merge with section 7, the AI's smoke-run traces of its 8 new fighters showed two more:
  - Sheik's up-B (0x114) spends all.
  - Pikachu's Quick Attack (0x114) spends all, from the ground too, and stays spent into its travel
    (0x117) in the air. Its 0x118 is sometimes the ground ending, which keeps the landing's reset.
- `derive()` now follows these rules: a special in `SPEND` spends all on its first frame. The other
  specials of the AI's 11 fighters keep Melee's rule (all spent once in Fall_Special), and so do
  untraced fighters.
- **One exception:** twice, Yoshi's double jump landed straight into Wait after 3 frames and kept
  his jumps spent until his next jump. Every other landing (51 kinds of transition, from Landing to
  each special's own) resets them. `derive()` doesn't model this: 0.8% of Yoshi's frames.
- Everything else agreed on every frame: aerial jumps, the ledge (0), dead (0), and ledge jumps
  (one used after Cliff_Jump).
- Jumps left now agree on every frame of every trace, Yoshi's exception aside:
  - the 8 traces above;
  - section 7's 8 smoke runs, about 64,000 frames;
  - its scripted jumps for 39 more fighters (multi-jumpers included), 22,320 fighter-frames.

**The ledge options**
- Live (Marth at 0%, 8 catches, each option twice), every option maps to Melee's quick action:
  - climb: 0x77 motion 0xD8, EDGE_GETUP_QUICK;
  - roll: 0x78 motion 0xD9, EDGE_ROLL_QUICK;
  - attack: 0x76 motion 0xD7, EDGE_ATTACK_QUICK;
  - jump: 0x79 motion 0xDA on the ledge, then 0x7A motion 0xDB in the air: EDGE_JUMP_1/2_QUICK.
- The slow variants come from the owner's replays, which have the damage:
  - each slow motion (0xDC-0xE0) is seen at 100% or more and maps to Melee's slow action;
  - the exception is 37 frames of the slow second jump below 100% (of 257).
- The quick ledge climb is intangible on frames 1-30, Cliff_Wait on its first 31, and Cliff_Catch
  throughout. These are read now, not derived.
- Getups and techs (P1 scripted against the AI): Down_Stand 1-22, getup roll (0x52) 1-19, getup
  attack (0x53) 1-26, Shield_Break_Fly intangible throughout. Read now, not derived.

**Still open**
- Specials of fighters other than Fox, Falco and Marth: trace one before adding it to `SPEND`.
- An up-B started on the ground (Marth's out of shield) is not traced. By Falco's ground side-B,
  the jumps go at its first frame and read 1 once airborne, and that is what `derive()` does.
- The shield-hit fit is from 17 hits by Fox, Marth and Falco; other fighters' hits are untested.
- The ledge's slow options were not done live (the replays stand in).

### 7. More fighters and multi-jumpers

Done 2026-12-14 on the owner's CachyOS machine (Brawl Online's Dolphin v0.2.44, P+ v3.2.1, NTSC-U
Rev 2). Other sessions' Dolphins and a training run shared the machine: load 4 to 18 on 16 CPUs.

**How the fighters were read** (a scratch script, not in the repo):

- `pplus_link.Link(audio=False)`, then `Menu.start_match({0: a, 1: b}, FD)` with two CSS ids. The
  CSS id is the one `pick_character` placed the token on (`css{p}.under`); ftKind and total jumps
  are the match's (`pplus_state`).
- Then 900 frames with X held 2 frames in every 12 on both ports: each fighter jumps until it has
  none left, falls, lands and goes again. Every frame's fighters were written out.
- Two ports a match: with ports 3 and 4 plugged in (`SIDevice2/3=6`), the open-loop `to_css` on
  this branch stopped at the main menu (`muMenuMa`) in 2 boots of 2. With two ports it stopped
  there in 9 boots of 41 (fighter reads and smoke runs alike, load 4 to 10); those were retried.
  Section 9's `to_css` reads the cursors.

**The AI's fighters** (medium-v2's veterans; Falco, Fox and Marth from section 3):

| Fighter | CSS id | ftKind | Total jumps | Offered |
|---|---|---|---|---|
| Falco | 0x13 | 0x13 | 2 | yes (session 3) |
| Fox | 0x07 | 0x06 | 2 | yes (session 3) |
| Marth | 0x11 | 0x11 | 2 | yes (session 3) |
| Captain Falcon | 0x0A | 0x09 | 2 | yes |
| Luigi | 0x09 | 0x08 | 2 | yes |
| Peach | 0x0D | 0x0C | 2 | yes |
| Samus | 0x03 | 0x03 | 2 | yes |
| Sheik | 0x0F | 0x0E | 2 | yes |
| Jigglypuff | 0x23 | 0x25 | 6 | yes |
| Pikachu | 0x08 | 0x07 | 2 | yes |
| Yoshi | 0x05 | 0x04 | 2 | yes |
| Ice Climbers | 0x10 | 0x0F | 2 | no: Nana isn't read from P+ |

In the Ice Climbers' match, no fighter `pplus_state` reads was Nana (0x10): their port showed Popo
(0x0F) only, every frame. medium-v2 was trained with Nana's state beside Popo's.

**Every other fighter on the character select** (CSS id → ftKind, total jumps):

- **More than two jumps:** Kirby 0x06 → 0x05, 6; Meta Knight 0x16 → 0x16, 4; Pit 0x17 → 0x17, 4;
  King Dedede 0x1F → 0x20, 4; Charizard 0x2A → 0x1D, 3 (and Jigglypuff's 6 above).
- **Two:** Mario 0x00 → 0x00; Donkey Kong 0x01 → 0x01; Link 0x02 → 0x02; Zero Suit Samus 0x04 →
  0x18; Ness 0x0B → 0x0A; Bowser 0x0C → 0x0B; Zelda 0x0E → 0x0D; Mr. Game & Watch 0x12 → 0x12;
  Ganondorf 0x14 → 0x14; Wario 0x15 → 0x15; Olimar 0x18 → 0x19; Lucas 0x19 → 0x1A; Diddy Kong
  0x1A → 0x1B; Lucario 0x20 → 0x21; Ike 0x21 → 0x22; R.O.B. 0x22 → 0x23; Toon Link 0x24 → 0x29;
  Wolf 0x25 → 0x2C; Snake 0x26 → 0x2E; Sonic 0x27 → 0x2F; Squirtle 0x2B → 0x1E; Ivysaur 0x2C →
  0x1F; Roy 0x2D → 0x27; Mewtwo 0x2E → 0x26; Knuckles 0x30 → 0x2D. Every ftKind is the fighter
  `pplus_tables.CHARACTERS` names.
- **0x29 is Random:** three boots gave Toon Link, Zero Suit Samus and Sonic.
- The icon order (`pplus_menu.ROSTER`, 43 bytes): `00 09 0d 15 05 0c 01 1a 0a 07 13 25 02 24 0e 0f
  14 08 23 2e 2b 2c 2a 20 03 04 0b 19 06 16 1f 11 2d 21 12 22 10 17 29 18 26 27 30`.

**Jumps used on multi-jumpers.**

- Two-jumpers go Jump (0x0B), then Jump_Aerial (0x0C). Every multi-jumper's aerial jumps are Fly
  (0x0D), each further one a restart of it (motion frame back to 0); Pit's can also start from Fall.
- `jumps_used` counts up to the total, then stays there until the landing.
- `derive()` against the live values, on the same status, situation and motion-frame sequence:
  jumps left agree on all 18,000 frames (20 fighters × 900). Each multi-jumper ran out of jumps
  3 to 7 times. So `derive()`'s counting is unchanged.
- `pplus_dataset.TOTAL_JUMPS` now holds the live totals: Kirby and Jigglypuff 6 (2 before), Meta
  Knight and Pit 4 (3 before), King Dedede 4 (2), Charizard 3 (2). Section 4's "2, except Meta Knight
  and Pit at 3" is out of date: rebuilt data gives Meta Knight's and Pit's sides one more jump left.

**Offered** (`pplus_agent.AI_CHARACTERS`, the CSS constants in `pplus_menu`, `play.py --character`,
the launcher's P+ list): `falcon`, `luigi`, `peach`, `samus`, `sheik`, `puff`, `pikachu`, `yoshi`.
The smoke check's `--opponent` follows `AI_CHARACTERS`, and its "total jumps read" expects
`TOTAL_JUMPS` for both fighters. The launcher's window tests need `xvfb-run`, which this machine
lacks; its option tests ran.

**Smoke runs** (`pplus_agent.py --model medium-v2 --smoke --character X`, P1 an idle Fox, one at a
time; traces in the session's scratchpad):

| AI | Stage | Result | P1's stocks taken | AI's stocks lost | Frames missed | Step p99 | Load at GO |
|---|---|---|---|---|---|---|---|
| Captain Falcon | FD | PASS 9/9 | 4 in 113 s | 1 | 0 | 5.4 ms | 4.9 |
| Luigi | FD | PASS 9/9 | 4 in 80 s | 0 | 0 | 5.9 ms | 4.4 |
| Peach | FD | PASS 9/9 | 4 in 136 s | 0 | 0 | 5.4 ms | 5.8 |
| Samus | Battlefield | PASS 9/9 | 4 in 70 s | 0 | 0 | 5.4 ms | 9.7 |
| Sheik | FD | PASS 9/9 | 4 in 132 s | 1 | 0 | 5.8 ms | 5.4 |
| Jigglypuff | FD | PASS 9/9 | 4 in 147 s | 0 | 0 | 5.3 ms | 5.7 |
| Pikachu | Battlefield | PASS 7/7 | 3 in 240 s | 0 | 0 | 5.5 ms | 8.0 |
| Yoshi | FD | PASS 9/9 | 4 in 114 s | 0 | 0 | 5.5 ms | 9.4 |

- Pikachu's match never reached game set within 240 s, so the restart checks were skipped.
- Earlier runs of Luigi (Battlefield) and Peach failed only the two timing checks: 2.2% and 6%
  of frames missed, p99 23 and 26 ms. The load rose to 18 during them (another session's
  200%-CPU Python and two other Dolphins). Rerun at load 4 to 6, both missed none.
- Captain Falcon's and Sheik's first boots stopped in `to_css` (above) and were retried.
- Sheik stayed Sheik (ftKind 0x0E) on every frame: no transform.

**Unmapped statuses** (the AI's own specials, which it then reads as standing or falling):

- **Jigglypuff:** 9.7% of her frames. Rest (status 0x115, motions 0x1E7-0x1EA): 878 frames. Sing
  (0x114, 0x1E5): 11.
- **Pikachu:** 4.9%. Statuses 0x112 to 0x11C, motions 0x1CE to 0x1DD. The most: 0x118/0x1DC 179,
  0x114/0x1DB 152, 0x115/0x1DD 87, 0x117/0x1DB 80.
- **Yoshi:** 8.1%. 0x114/0x1DA 279, 0x114/0x1DB 127, 0x112/0x1D1 99, 0x11F/0x1DE 39, 0x11E/0x1DD 19,
  0x112/0x1CE 18.
- **Luigi:** 0.9%, 0x115/0x1DE: likely his air cyclone (`SPECIALS` has the ground one, 0x1DD).
- **Peach:** 0.8%, 0x112/0x1D9: likely her ground Toad (`SPECIALS` has the air one, 0x1DA).
- **Sheik:** 0.6%, 0x119 on motions 0x1D1 and 0x1D5.
- **Captain Falcon, Samus:** none.

**Still open:**

- `SPECIALS` for Jigglypuff, Pikachu and Yoshi, and the few motions above for Luigi, Peach and
  Sheik. Each motion needs placing from its sequences, as session 2 did; the owner's replays have
  no Jigglypuff, Pikachu or Yoshi.
- **Ice Climbers:** reading Nana.
- **Sheik's transform:** a down-B would make her Zelda (ftKind 0x0D), whom medium-v2 doesn't play;
  `play_match` would go on stepping as Zelda. It never happened in the smoke run.
- No offered fighter has played someone who fights back.

### 8. Stages

Done 2026-12-14, live on the owner's CachyOS machine (Brawl Online's Dolphin v0.2.44, P+ v3.2.1).
Load averages (1 min) were 2-15 during the runs, with the other sessions' Dolphins running.

**The stage select.** Its tables (`STAGE_PAGES`, `STAGE_SLOT_KINDS`) hold three pages:
- page 0: 21 stages, the competitive ones;
- page 1: 21;
- page 2: 19.

That is 61 stages. Their names are in Brawl Online's `game-assets/theme/manifest.json` (stage id → name).

- **Items** (`sss.item`): a stage is its page position + 2 (2-22).
  - 53 is the page button, under the grid on the right, around (9.5, -21.25).
  - 54 is under the grid on the left, where the cursor starts (likely Random; not pressed).
  - 55 is Back, top left: A returns to the character select.
  - Rows of 7; page 2's short last row (5 icons) is centred, so `sss_icon` takes the page's count.
- **The page button:** each A shows the next page, 0 → 1 → 2 → 0. Checked: page 1 position 0
  started Peach's Castle, page 2 position 0 Dinosaur Land.
- **No page reading:** the SSS opens on page 0 every visit, even after a match started from
  page 1. No watched value says which page shows: task+0x228 reads 1 on page 1 and 0 on both
  others, and no word in the task's first 0x800 bytes tells the three apart.
- **In the code:** `stage_position` gives (page, position), and `pick_stage` presses the page
  button that many times first. Shoulders, Z, X, Y and the d-pad do nothing on the SSS.
- **Leaving a match:** Start (pause), L+R+A, then L+R+A+Start. That goes straight back to the
  character select with both characters kept, so one Dolphin measured stage after stage.

**Method** (a scratch script; both ports scripted, Fox on P1 and Falco on P2, no AI):
- From the spawn, quick stick-down taps drop the fighter through platforms to the floor.
- A walk (stick 0.57) to each edge. An edge is where the fighter teeters (Ottoto 0x7C/0x7D).
  A walk-off, a wall or a timeout is noted instead.
- A full hop and a double jump at nine points across the stage (five Fox, four Falco). The
  heights landed on, and those dropped from, are the platforms. Fox reaches about 71 above the
  floor and Falco about 93; a platform higher than that is missed.
- **Calibration:** a walking fighter teeters 1.60 inside the edge, and stands 0.01 above a
  surface. Both are the same for Fox and Falco and on every stage checked:

  | Stage | Teeter x | + 1.60 | Replays (section 2) | Standing y → surface | Replays |
  |---|---|---|---|---|---|
  | Battlefield | ±66.80 | ±68.40 | ±68.40 | 0.01, 27.21, 54.41 → 0, 27.20, 54.40 | 0, 27.20 (Melee), 54.40 |
  | Final Destination | ±83.961 | ±85.56 | ±85.55 | 0.01 → 0 | 0 |
  | Pokémon Stadium 2 | ±87.487 | ±89.09 | ±89.09 | -0.762, 26.272 → -0.77, 26.26 | -0.80, 26.30 |
  | Yoshi's Story | ±54.41 | ±56.01 | ±56.0 | -4.99 (x ±36) → -5.0 | -5.0 (centre) |
  | Smashville | -67.459 / 68.646 | -69.06 / 70.25 | -69.06 / 70.25 | 0.11 → 0.10 | 0.10 |

  Pokémon Stadium 2's heights are 0.03-0.04 off the replays' (which come from the heights
  fighters stood at). Its row is left as it was: sy moves by 0.2%.
- **Moving and transforming stages:** measured as they are in the first 30 seconds or so.
  ASL alternates (a button held on the SSS) are not measured; only the default layout is.

**Stand-ins**, one rule for every live row:
- A stage with no platform: Final Destination, as the replay rows did.
- Otherwise: the Melee stage with platforms (Yoshi's Story, Fountain, Battlefield, Dream Land,
  Pokémon Stadium) minimising |log sx| plus the best |log sy|. The best is over each pair of a P+
  platform (its height above the floor) and the Melee stage's side or top platform.
- That platform is lined up only if 0.8 ≤ sy ≤ 1.25. The floor is the longest flat stretch walked
  on.

**Page 0** (the five stages the replays never had):

| P+ stage (id) | Edges | Floor y | Platforms (x) | Melee stage | sx, ox, sy, oy |
|---|---|---|---|---|---|
| Castle Siege (0x19) | -65.0 / 66.0 | 0 left, ramps to 10 (x -14..18) | 27.0 (left), 36.0 (right) | Battlefield, approx. | 1.0443, -0.522, 1.0074, 0 |
| Golden Temple (0x47) | ±70.2 | 15.3 | 41.0 and 71.0 (centre, stacked) | Battlefield, approx. | 0.9744, 0, 0.9767, -14.94 |
| Ceres Space Colony (0x49) | -78.25 / 78.0 | 0.35 | 27.0 (left), 52.0 (right) | Dream Land, approx. | 0.9891, +0.124, 0.9957, -0.35 |
| Distant Planet (0x1D) | -89.25 / 92.41 | 0 | 26.12 (sides), 33.93, 35.73 (outer) | Pokémon Stadium, approx. | 0.9661, -1.526, 0.9571, 0 |
| Metal Cavern (0x05) | ±66.02 | 0 | 30.42 (one wide, centre) | Battlefield, approx. | 1.0360, 0, 0.8942, 0 |

Castle Siege is its first part: the floor and platforms change later in the match.

**Pages 1 and 2** (the casual stages). 16 have one main floor at the start and get rows by the rule:

| P+ stage (id) | Edges | Floor y | Platform lined up | Melee stage | sx, ox, sy, oy | Notes |
|---|---|---|---|---|---|---|
| Peach's Castle (0x2F) | ±40.81 | -11.92 | none | Yoshi's Story, approx. | 1.3722, 0, 1.0000, +11.92 | roof: -11.92 in the middle, -15.89 at the edges; platforms ~19.5 not lined up |
| Kongo Jungle (0x07) | ±70.99 | -0.03 | 52.74 (top) | Battlefield, approx. | 0.9635, 0, 1.0309, +0.0309 | floor dips to -10 in the middle; turning platforms 46-57 |
| Rumble Falls (0x08) | -89.64 / 89.1 | 28.3 | 50.34 (side) | Pokémon Stadium, approx. | 0.9819, +0.2651, 1.1343, -32.1009 | scrolls: as at the start; middle floor 21.33 |
| Hyrule Castle (0x33) | -52.26 / 77.2 | -0.1 | 26.0 (side) | Battlefield, approx. | 1.0567, -13.177, 1.0421, +0.1042 | also 51.8, 77.7 |
| Spear Pillar (0x15) | -81.28 / 84.18 | 0.0 | 52.4 (top) | Dream Land, approx. | 0.9340, -1.3543, 0.9814, 0 | also 20.4, 22.2, 37.64 |
| Lylat Cruise (0x13) | ±80.0 | 0.0 | 28.0 (side) | Dream Land, approx. | 0.9659, 0, 1.0765, 0 | tilts; edges at -7.7 |
| Infinite Glacier (0x17) | -114.89 / 115.34 | 10.63 | 37.91 (side) | Pokémon Stadium, approx. | 0.7623, -0.1715, 0.9164, -9.7416 | floor 9.5 (left) to 10.6 (right) |
| Skyworld (0x1E) | -64.61 / 45.91 | 0.0 | 52.0 (top) | Yoshi's Story, approx. | 1.0134, +9.4752, 0.8077, 0 |  |
| PictoChat (0x24) | ±86.4 | -0.02 | 53.39 (top) | Dream Land, approx. | 0.8943, 0, 0.9628, +0.0193 | drawings come and go (edges seen at -3 to -11) |
| WarioWare, Inc. (0x4D) | -56.82 / 59.65 | 11.58 | 36.5 (side) | Yoshi's Story, approx. | 0.9616, -1.3607, 0.9410, -10.897 | Yoshi's Island's edges and platforms (replay row 0x0D) |
| Bell Tower (0x48) | ±141.0 | 0.0 | none | Final Destination, approx. | 0.6068, 0, 1.0000, 0 |  |
| Norfair (0x0B) | ±36.0 | 0.0 | 25.0 (side) | Yoshi's Story, approx. | 1.5556, 0, 0.9380, 0 | also 50.0 |
| Hanenbow (0x25) | ±94.4 | 10.2 | 37.75 (side) | Pokémon Stadium, approx. | 0.9296, 0, 0.9074, -9.2559 | leaves tilt |
| Dracula's Castle (0x40) | ±80.55 | 48.75 | 101.97 (top) | Dream Land, approx. | 0.9593, 0, 0.9663, -47.1061 | floor rises to 49.5 at the ends |
| Dead Line (0x44) | -79.68 / 79.75 | -20.09 | 32.89 (top) | Dream Land, approx. | 0.9693, -0.0339, 0.9707, +19.5005 | also 2.71 |
| Subspace (0x4E) | ±90.0 | 0.0 | 21.53 (side) | Pokémon Stadium, approx. | 0.9750, 0, 1.1612, 0 |  |

**Not measured** (24, all on pages 1 and 2: `stage_transform` gives None, and the AI reads them as
Battlefield, unscaled, and says so):

- **Walls, or too wide to cross in the time:** Shadow Moses Island (walls at about ±66.5; a
  wall stops a fighter by its own width, not calibrated), Training Room, Hyrule Temple.
- **Walk-offs, where the two ports' walks disagreed:** Halberd (it starts at its dock, with
  walk-offs at ±229), Port Town Aero Dive, Flat Zone 2, Mario Circuit (±179, a bridge at 50.7),
  Onett, Dinosaur Land, Mushroom Kingdom.
- **No single main floor at the start** (each fighter ended on a different floor, or the floor
  moves): Saffron City, Fourside, Jungle Japes, Clock Town, Cookie Country, Venus Lighthouse,
  Minecart Madness, Rainbow Cruise, Poké Floats, Big Blue, Corneria, Pirate Ship, Venom, Planet
  Zebes.

**Still open:**

- The stages above. A walk-off stage's edges could be the last grounded x before the fall, but
  each stage needs a look at its layout first.
- ASL alternates; moving, scrolling, tilting and transforming stages past their start.
- Stand-ins: the AI knows only Melee's six legal stages. Lining up a P+-only stage's edges and
  one platform makes the numbers plausible, not the layout.
- **The replay rows:** the live method gives the same edges on the five checked. Pokémon Stadium
  2's heights are 0.03-0.04 off (left as they were).

### 9. Menus

Done 2026-12-14 on the owner's CachyOS machine: Brawl Online's Dolphin v0.2.44, P+ v3.2.1, NTSC-U
Rev 2. `pplus_menu.to_css` now reads the main menu's cursor instead of pressing blind.

**How it was found**

- Snapshots of all of Dolphin's emulated RAM (MEM1 and MEM2, through `/proc/<pid>/mem`: the
  script is Dolphin's parent), two per menu state and one more after moving away and back.
- The bytes constant within a state and different between states, held against screenshots of
  the game window.
- Then a pointer search from the scene (`[[0x805A0060]+4]`), where the CSS and SSS lines start.

**Addresses** (`pplus_state.locations()`: `menu.hovered`, `menu.sub`)

- The main menu's scene (`muMenuMa`, muMenuMain) keeps its buttons' object at scene+0x7BC.
- +0x54 is the open sub-menu, +0x40 the hovered button, numbered across the sub-menus:

  | Sub-menu | Buttons |
  |---|---|
  | 0 main | Versus 0, Solo 1, Play Online 2, Vault 3, Options 4, Data 5 |
  | 1 Versus | Fight! 6, Special Versus 7, Codes 8, Rotation 9, Rules 10, Names 11 |
  | 3 Online (Brawl Online's) | With Friends 0x12, With Anyone 0x13 |

  Seen on screen with their numbers: every Versus and Online button, and Versus and Play Online.
  Solo, Vault, Options and Data are numbered from where the stick took the cursor, which fits
  the layout.

- What the stick does, as seen:
  - Main menu: up takes the lower row to the top (Play Online and Vault to Versus, Options and
    Data to Solo); left or right swaps Versus and Solo.
  - Versus menu: up from Rotation goes to Fight!, from Codes and Names to Special Versus; left
    from Special Versus and Rules goes to Fight!.
- What the buttons do:
  - B: the Online menu → the main menu (Play Online hovered); the Versus menu → the main menu
    (Versus hovered); the main menu → the title (`scTitle`).
  - Start on the title → the main menu, Versus hovered.
  - A on Fight! → the character select.
- Elsewhere the chain reads other things (0 on the character select, 0xCCCCCCCC on the title):
  `to_css` reads it only in `muMenuMa`.
- The chain held on all eight boots (the search, the five runs below, the smoke check, the
  screenshots).

**`to_css`**

- It waits for the title, the main menu or the character select. Brawl Online 0.2.42's card
  booted straight to the character select; that still takes no press.
- In the main menu:
  - In the main or Versus sub-menu, it moves the stick (`ROUTE`: left where measured, else up)
    until Versus, then Fight!, is hovered, then presses A.
  - Any other sub-menu (Brawl Online's Online menu): B.
- On the title: Start.
- After each press it waits up to 120 frames for the scene or sub-menu to change, then 30 frames.
  A press the menu missed is made again. After 20 presses it gives up with `MenuError`.
- Tests run it against a simulated menu with the moves above, from each starting place.

**Checked live** (load 4 to 6 on 16 CPUs, with other sessions' Dolphins running)

| Cold boot, then | Presses | To the character select |
|---|---|---|
| nothing (the Online menu), twice | B, up, A, A | 2.5 s |
| B, left: main menu, Data hovered | up, left, A, A | 2.3 s |
| into the Versus menu, Names hovered | up, left, A | 1.7 s |
| B, B: the title | Start, A, A, A | 5.0 s |

On the title run the first A came while the main menu was still sliding in: missed, and made
again 2 s later.

Then `pplus_agent.py --smoke --character falco --opponent fox --stage fd` from a cold boot: PASS,
9 of 9 (character select to GO in 16.1 s; 4,812 steps, 0 frames missed, step p50 2.58 ms;
load 3.6 at GO).

**Still open**

- Another Brawl Online version may number or place the buttons differently. `to_css` then
  stops with `MenuError` after 20 presses, and the smoke check shows it.
- Not opened: Solo, Vault, Options, Data and the Online menu's buttons (`to_css` never needs
  them).
- Windows: these lines come through MemoryWatcher, like the rest of the live state.

### 10. Match after match, and the AI's token

The owner had to restart the game after every match (2026-12-21). Not run live yet: found from the
code and Brawl Online's docs, and reproduced on a simulated P+ (`ServeTest` in
`tests/test_pplus_agent.py`).

- **Cause: the last match's fighters.** Brawl frees a finished match's fighter entries (id +0x04 is
  -1) but leaves their player number and stale pointers. `decode` only checked the player number, so
  a second match had "both fighters" while it was still loading. The AI made its choice there, read
  ftKind 0, and stood still for the whole match ("no AI plays P+ fighter 0x00"), every match after
  the first.
  - A first match hid it: entries never used read 0xCCCCCCCC until the fighters are created (frames
    2 and 92 of the match; GO is 214).
  - The smoke check hid it too: it waited for GO before the AI looked at its second match. It now
    looks from the loading on, as real play does.
- **Changed:**
  - `decode` skips freed entries, and a refusal holds only until the fighters change.
  - The limit of 5 AI crashes counts per match. Before, the sixth of a session stopped the AI for good.
  - 10 s without frames (the game paused) no longer closes Dolphin.
  - Back on the character select, the AI gives its panel half a second before it touches the pad.
- **P+'s "Autosave Replays" is set to OFF in memory at boot** (`autosave_off`). The netplay Code Menu we
  boot has it on. Per Brawl Online's docs it holds the end of each match about 7 s while it writes to
  the card, and on a full card it tries again forever. Our card is a throwaway copy, so those replays
  were lost anyway. The player can still turn it on in the Code Menu.
- **The results screen:** section 3 says one Start per player; Brawl Online's docs say two A presses (the
  stats, then ready). The AI taps Start every second either way.

**Changing the AI's character in the game** (`Session.carry`), as with a token in Melee:

- Place your own token, press A on the AI's, and press A again on the fighter you want. The AI's hand
  picks its token up, goes along with yours, and puts it down there.
- P+ lets a player move a CPU's token but not another player's, and the AI's port is a player's. So the
  AI does it: it watches P1's hand and A (`p1_buttons`, 0x805BAD00).
- Only the 11 fighters of `AI_CHARACTERS` that the loaded model knows. On any other icon the log names
  the ones it plays and the token stays in the AI's hand.
- Your own token back in your hand (B) calls it off. The character lasts until the game closes; the
  next start takes the launcher's choice again.
- **To check live:** that A with an empty hand on the AI's token does nothing else in P+; and that READY
  TO FIGHT, where A starts the match, doesn't cover the AI's character.
- In a mirror match both tokens are on one icon: A there picks up your own first.
