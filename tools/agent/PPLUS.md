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

Nothing yet.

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
