"""From P+'s character select into a match with the pads, closed loop on the menus' memory (watched
every frame through pplus_state): join, steer each hand to a character and place its token, press
Start, steer the stage cursor to a stage and press A. Brawl Online 0.2.44's card boots to its
Online menu, and to_css steers the main menu to the character select. Geometry measured live on
P+ v3.2.1 (PPLUS.md, "1. Live link" and "9. Menus")."""

import struct

import pplus_link
import pplus_state

ROSTER = 0x80680DE0            # P+'s CSS icon order: MuSelchkind bytes, 0xFF after the last
STAGE_PAGES = 0x8042C524       # per page {u8 count, u8 slot[39]}, stride 0x28
PAGE_COUNT = 3                 # the SSS's pages (21, 21 and 19 stages on P+ v3.2.1)
STAGE_SLOT_KINDS = 0x8042C5EC  # slot -> {u8 stage kind, u8 cosmetic}
NO_CHAR = 0x28                 # no character under the hand
CSS_HUMAN = 1
HAND_OVER_GRID = 7             # hand target: over the grid, holding its token
HAND_EMPTY_OVER_GRID = 2       # over the grid, its token placed (3 over that token, 5 READY TO FIGHT)
SSS_TAKEN = 11                 # sss.taken once a stage is chosen
# The SSS's page button (sss.item 53, under the grid on the right): each A shows the next page,
# 0 -> 1 -> 2 -> 0. The SSS opens on page 0 every visit; no watched value says which page shows.
PAGE_ITEM, PAGE_BUTTON = 53, (9.5, -21.25)
MAIN_MENU, TITLE = "muMenuMa", "scTitle"  # scene names (muMenuMain)
# muMenuMain's sub-menus (menu.sub) and buttons (menu.hovered), read live on Brawl Online 0.2.44:
# main menu Versus, Solo, Play Online, Vault, Options, Data 0-5; Versus menu Fight! 6, Special Versus
# 7, Codes 8, Rotation 9, Rules 10, Names 11; Online menu With Friends 0x12, With Anyone 0x13.
SUB_MAIN, SUB_VERSUS, SUB_ONLINE = 0, 1, 3
VERSUS, FIGHT = 0, 6
# Per sub-menu: the button to press A on, and the stick press toward it from where it differs from
# up (measured: up takes the lower rows to the top, left goes from Solo to Versus and from Special
# Versus or Rules to Fight!). Any other sub-menu: B.
ROUTE = {SUB_MAIN: (VERSUS, {1: "left"}), SUB_VERSUS: (FIGHT, {7: "left", 10: "left"})}
STICK = {"up": (128, 226), "left": (30, 128)}

# CSS ids (MuSelchkind) of the fighters the AI plays, each checked live (the hand's `under`, then the
# match's ftKind), and the stage kinds used by the checks.
SAMUS, YOSHI, FOX, PIKACHU, LUIGI, CAPTAIN_FALCON = 0x03, 0x05, 0x07, 0x08, 0x09, 0x0A
PEACH, SHEIK, MARTH, FALCO, JIGGLYPUFF = 0x0D, 0x0F, 0x11, 0x13, 0x23
BATTLEFIELD, FINAL_DESTINATION = 0x01, 0x02
CODE_MENU, CODE_MENU_SIZE = 0x804E0000, 0x2520  # P+'s Code Menu in memory, its options' values in its lines


class MenuError(RuntimeError):
    pass


def css_icon(roster, css_id):
    """Where a character's icon is on P+'s CSS: rows of 9 and 8 icons, alternating, in roster order,
    6.3 apart, rows 3.25 apart from y 13 (hand units, y up)."""
    i, row = roster.index(css_id), 0
    while True:
        n = 9 if row % 2 == 0 else 8
        if i < n:
            return (i - (n - 1) / 2) * 6.3, 13 - 3.25 * row
        i -= n
        row += 1


def css_under(roster, x, y):
    """The character whose icon is at (x, y), or None."""
    at = ((c, css_icon(roster, c)) for c in roster)
    return next((c for c, (ix, iy) in at if abs(x - ix) < 3.15 and abs(y - iy) < 1.625), None)


def sss_icon(position, count=21):
    """A stage icon on an SSS page of `count` stages: rows of 7, 6.4 apart from x -18.8, rows 5.05
    apart from y -5; a short last row centred (page 2's 5, seen live)."""
    row = position // 7
    shift = (7 - min(7, count - 7 * row)) / 2
    return -18.8 + 6.4 * (position % 7 + shift), -5.0 - 5.05 * row


def stage_position(pages, kinds, stage_kind):
    """(page, position) of a stage kind, from P+'s stage tables (bytes as read: as many pages as
    `pages` holds)."""
    for page in range(len(pages) // 0x28):
        count = pages[0x28 * page]
        for pos, slot in enumerate(pages[0x28 * page + 1:0x28 * page + 1 + count]):
            if kinds[2 * slot] == stage_kind:
                return page, pos
    raise MenuError(f"stage kind {stage_kind:#x} is not on the stage select's pages")


def code_menu_value(menu, name):
    """Where a selection of P+'s Code Menu (`menu`: its bytes) keeps its value, by the start of its text,
    or None. A line: size u16 +0, type u8 +2 (0 a selection), text offset u16 +5, value u32 +8."""
    for p in range(0, len(menu) - 0x20, 4):
        size, kind, text = struct.unpack_from(">HBxxH", menu, p)
        if kind == 0 and 0x1C <= text < size and menu.startswith(name, p + text):
            return p + 8
    return None


def stick_toward(d, full_at, deadband):
    """One stick axis (0-255) moving a cursor by d: full tilt from `full_at` away, proportional
    nearer, at least 30 off neutral so it moves, released within `deadband`."""
    if abs(d) <= deadband:
        return 128
    v = max(30, min(127, abs(d) / full_at * 127))
    return round(128 + (v if d > 0 else -v))


class Menu:
    def __init__(self, h, watch):
        self.h, self.w = h, watch
        self.v = watch.values

    def frame(self, n=1):
        for _ in range(n):
            if not self.w.poll(10.0):  # a loaded machine stalls the boot for seconds
                raise MenuError("no frames from Dolphin's MemoryWatcher")
        return self.v

    def scene(self):
        return pplus_state.scene_name(self.v)

    def pad(self, port, **kw):
        self.h.call("pad_set", **pplus_link.pad_args(port, **kw))

    def tap(self, port, button, frames=3):
        self.pad(port, buttons=[button])
        self.frame(frames)
        self.pad(port)
        self.frame(2)

    def css(self, port, key):
        v = self.v[f"css{port}.{key}"]
        return pplus_state._f32(v) if key in ("x", "y") else v

    def wait(self, ok, frames, what):
        for _ in range(frames):
            if ok():
                return
            self.frame()
        raise MenuError(f"gave up waiting for {what} (scene {self.scene() or '?'})")

    def nudge(self, port, main):
        self.pad(port, main=main)
        self.frame(4)
        self.pad(port)
        self.frame(20)

    def to_css(self, frames=1800, presses=20):
        """Into the character select, steering by the main menu's open sub-menu and hovered button.
        Brawl Online 0.2.42's card booted straight there; 0.2.44's opens its Online menu: B (the main
        menu), the stick to Versus, A, to Fight!, A. The title screen (B too far) takes Start."""
        known = lambda: self.scene() in (pplus_state.SCENE_CSS, MAIN_MENU, TITLE)  # noqa: E731
        self.wait(known, frames, "the main menu or the character select")
        for _ in range(presses):
            self.wait(known, 600, "a menu")
            scene, sub, hovered = self.scene(), self.v["menu.sub"], self.v["menu.hovered"]
            if scene == pplus_state.SCENE_CSS:
                break
            if scene == MAIN_MENU and sub in ROUTE and hovered != ROUTE[sub][0]:
                self.nudge(0, STICK[ROUTE[sub][1].get(hovered, "up")])
                continue
            self.tap(0, "START" if scene == TITLE else "A" if sub in ROUTE else "B")
            for _ in range(120):  # until the next menu opens; a press it missed is made again
                if (self.scene(), self.v["menu.sub"]) != (scene, sub):
                    break
                self.frame()
            self.frame(30)
        self.wait(lambda: self.scene() == pplus_state.SCENE_CSS, 60, "the character select")
        self.frame(20)

    def join(self, port):
        for _ in range(10):
            if self.css(port, "kind") == CSS_HUMAN:
                return
            self.tap(port, "A")
            self.frame(5)
        raise MenuError(f"port {port + 1} did not join the character select")

    def steer(self, port, read, target, full_at, deadband, done, frames=600):
        """Move a cursor read by read() toward target until done() holds, then release."""
        for _ in range(frames):
            x, y = read()
            if done():
                self.pad(port)
                return True
            self.pad(port, main=(stick_toward(target[0] - x, full_at, deadband),
                                 stick_toward(target[1] - y, full_at, deadband)))
            self.frame()
        self.pad(port)
        return False

    def pick_character(self, port, css_id, roster):
        tx, ty = css_icon(roster, css_id)
        hand = lambda: (self.css(port, "x"), self.css(port, "y"))  # noqa: E731
        over = lambda: (self.css(port, "under") == css_id and self.css(port, "target") == HAND_OVER_GRID  # noqa: E731
                        and abs(self.css(port, "x") - tx) < 1.5 and abs(self.css(port, "y") - ty) < 1.0)
        for _ in range(3):
            if self.css(port, "token") >> 16 == 0 and self.css(port, "under") != NO_CHAR:
                self.tap(port, "B", frames=1)  # placed on another character: pick it back up
            if not self.steer(port, hand, (tx, ty), 3.0, 0.4, over):
                raise MenuError(f"port {port + 1}'s hand never reached character {css_id:#x}")
            self.frame(4)  # the hand drifts a frame or two after the stick is released
            if over():
                self.tap(port, "A")
                self.frame(20)
                if self.css(port, "token") >> 16 == 0 and self.css(port, "under") == css_id:
                    return
        raise MenuError(f"port {port + 1} could not place its token on character {css_id:#x}")

    def start(self, port=0):
        for _ in range(10):
            self.tap(port, "START")
            for _ in range(30):
                if self.scene() == pplus_state.SCENE_SSS:
                    self.frame(30)
                    return
                self.frame()
        raise MenuError("Start did not open the stage select (both players need a character)")

    def pick_stage(self, stage_kind, pages, kinds, port=0):
        page, pos = stage_position(pages, kinds, stage_kind)
        target = sss_icon(pos, pages[0x28 * page])
        cursor = lambda: (pplus_state._f32(self.v["sss.x"]), pplus_state._f32(self.v["sss.y"]))  # noqa: E731
        on_page_button = lambda: self.v["sss.item"] == PAGE_ITEM and all(  # noqa: E731
            abs(c - t) < 1.5 for c, t in zip(cursor(), PAGE_BUTTON))
        for _ in range(page):
            if not self.steer(port, cursor, PAGE_BUTTON, 5.0, 0.5, on_page_button):
                raise MenuError("the stage cursor never reached the page button")
            self.frame(4)
            self.tap(port, "A")
            self.frame(40)
        on = lambda: self.v["sss.item"] == pos + 2 and all(  # noqa: E731
            abs(c - t) < 1.5 for c, t in zip(cursor(), target))
        if not self.steer(port, cursor, target, 5.0, 0.5, on):
            raise MenuError(f"the stage cursor never reached stage {stage_kind:#x}")
        self.frame(4)
        self.tap(port, "A")

    def start_match(self, chars, stage_kind, start_port=0):
        """chars: {port: CSS id}. Returns once the match has started (GO)."""
        self.to_css()
        roster = [b for b in self.h.read_mem(ROSTER, 48) if b != 0xFF]
        for port in chars:
            self.join(port)
        for port, css_id in chars.items():
            self.pick_character(port, css_id, roster)
        pages = self.h.read_mem(STAGE_PAGES, 0x28 * PAGE_COUNT)
        kinds = self.h.read_mem(STAGE_SLOT_KINDS, 0x100)
        self.start(start_port)
        self.pick_stage(stage_kind, pages, kinds, start_port)
        self.wait(lambda: self.scene() == pplus_state.SCENE_MATCH and self.v["started"] & 0xFF, 1200,
                  "the match to start")
        for port in chars:
            self.pad(port)

