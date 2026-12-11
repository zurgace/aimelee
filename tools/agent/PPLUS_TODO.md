# P+: still to do

Open P+ items. The details are in [PPLUS.md](PPLUS.md), sections 3 (slippi-ai plays P+) and 4
(fine-tune and Gomi's Falco).

## For the owner

- [ ] **Play a P+ match against slippi-ai from the launcher** (Linux): choose Project+, then Play.
      Note how it plays against someone who fights back.
- [ ] **The full training runs** (slippi-env, `tools/agent`, hours each, at nice 19):
      `pplus_train.py` (the P+ base, `gomi/pplus/model`), then `pplus_train.py --falco` (Gomi's
      Falco for P+, `gomi/falco-pplus/model`).

## Align live play and the training data

- [ ] **Randall:** live play computes it on Yoshi's Story; the dataset sends 0.
- [ ] **Shield, jumps used, intangibility:** live play reads them; the dataset derives them from the
      status sequence. Check `derive()` against the live values on the same frames.
- [ ] **The trained models in play:** `pplus_agent.py --model` takes either, but the launcher
      offers neither yet.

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

## The agent

- [ ] **One extra frame of input delay:** P+ shows a pad a frame later than Melee does, and
      `SlippiBrain` still assumes no console delay.
- [ ] **Not read from P+:** projectiles (Falco's and Fox's lasers), items, and Nana (Ice Climbers).
- [ ] **More AI fighters:** only Falco, Fox and Marth have their character-select ids checked.
- [ ] **Total jumps for multi-jumpers** (Jigglypuff and others): only two-jump fighters are
      checked.
- [ ] **Stages:** a stage `stage_transform` hasn't measured is read as Battlefield.
- [ ] **Ledge options:** climbing, rolling, attacking and jumping from the ledge are not checked
      live; the AI only ever dropped.
- [ ] **No restart:** an agent crash closes Dolphin, and nothing restarts the AI the way Melee's
      `play.py` does.
- [ ] **Menus:** `pplus_menu.to_css` drives Brawl Online 0.2.44's Online menu without reading the
      cursors. A Brawl Online update can break it; `pplus_agent.py --smoke` shows it at once.
