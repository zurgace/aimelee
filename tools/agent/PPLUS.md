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

Nothing yet.
