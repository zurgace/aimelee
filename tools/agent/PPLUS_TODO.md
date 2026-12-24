# P+: still to do

Open P+ items. The details are in [PPLUS.md](PPLUS.md): sections 3 (slippi-ai plays P+), 4
(fine-tune and Gomi's Falco), 6 (jumps, shield and the ledge), 7 (more fighters), 8 (stages), 9
(menus) and 10 (match after match, and the AI's token).

## For the owner

- [ ] **Play a P+ match against slippi-ai from the launcher** (Linux): choose Project+, then Play.
      Note how it plays against someone who fights back. 8 more fighters to try (section 7).
- [ ] **Several P+ matches in one go, and moving the AI's token** (section 10): tested on a simulated
      P+ only. First `slippi-env/bin/python pplus_agent.py --model weights/slippi/medium-v2 --smoke`
      (it does both), then real play. If a match still can't go on, `ai-melee.log` says where it stopped.
- [ ] **The full training runs** (slippi-env, `tools/agent`, hours each, at nice 19):
      `pplus_train.py` (the P+ base, `gomi/pplus/model`), then `pplus_train.py --falco` (Gomi's
      Falco for P+, `gomi/falco-pplus/model`). The launcher's **Train on my replays**, with Project+
      chosen, runs both.
  - Run them on today's `main`: the training data changed on 2026-12-14. Shield, jumps and
    intangibility now follow P+'s live rules, and Meta Knight and Pit have 4 jumps.

## Done 2026-12-14

- **Jumps, shield and the ledge** (section 6):
  - `derive()` follows P+'s live rules for jumps and the shield.
    - Jumps left agree on every frame of every live trace, with one exception: two of Yoshi's
      double jumps.
    - The shield is off by 0.13 on average, down from 1.93 before.
  - Intangibility is read from the replays now.
  - The ledge options and getups were traced live.
- **The live hit status was the wrong field:** the AI saw only Fox and Falco as intangible, never
  Marth and most others. Fixed in `pplus_state`.
- **One extra frame of input delay** for P+ (`CONSOLE_DELAY`).
- **The AI restarts in place after a crash**, up to 5 times a match.
- **8 more AI fighters** and every fighter's total jumps, read live (section 7).
- **The menus:** `to_css` reads the main menu's cursor (section 9).
- **Stages** (section 8): `STAGES` has 37 of P+'s 61 stages, page 0 complete. `pick_stage` reaches
  all three pages of the stage select.

## Still open

- [ ] **The AI's own specials, unmapped:** they read as standing or falling.
  - Jigglypuff: 9.7% of her frames, mostly Rest.
  - Yoshi: 8.1%. Pikachu: 4.9%.
  - Luigi, Peach and Sheik: under 1%.
- [ ] **Specials that spend every jump:** traced for the AI's 11 fighters. Other fighters keep
      Melee's rule in `derive()` until traced (`SPEND`).
- [ ] **Not traced live:**
  - the ledge's slow options (the replays stand in);
  - Marth's up-B from the ground;
  - shield hits by fighters other than Fox, Marth and Falco;
  - Sheik turning into Zelda mid-match;
  - the new fighters against a P1 who fights back.
- [ ] **Stages:** 24 casual stages are still read as Battlefield (section 8 lists them).
  - Walls: Shadow Moses Island, Training Room, Hyrule Temple.
  - Walk-offs: Halberd, Mario Circuit, Flat Zone 2 and others.
  - No single main floor: Saffron City, Rainbow Cruise, Poké Floats and others.
  - Alternate stage layouts (a button held on the stage select) aren't measured.

## Put off

- [ ] **Windows memory reader** (put off by the owner, 2026-12-11). Dolphin has no MemoryWatcher on
      Windows, so P+ play is Linux only.
  - The plan: read Dolphin's emulated RAM from outside, as Dolphin Memory Engine does.
    `ReadProcessMemory` on the MEM1/MEM2 views, found with `VirtualQueryEx`, via ctypes. It
    reuses the `Locations.txt` chains and `pplus_state.decode`.
  - The Linux prototype matched MemoryWatcher on every value and read a frame in 2.0 ms (p50).
    It is in the session notes, outside the repo.
  - Cost: about 150 lines plus tests, then a check on a Windows PC with Brawl Online.
  - To measure first: whether a read when the frame counter changes can catch a half-updated
    frame.
- [ ] **Not read from P+** (put off by the owner, 2026-12-14): projectiles (Falco's and Fox's
      lasers), items, and Nana. Ice Climbers stay out of the AI's fighters until Nana is read.
