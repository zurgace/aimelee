"""P+ -> Melee translation tables: characters, stages and their coordinates, action states, units.

slippi-ai's network only knows Melee's ids (PPLUS.md), so a P+ fighter is described to it as the
nearest Melee one. Plain ints with names in comments, so this runs without libmelee;
tests/test_pplus_tables.py checks the names against libmelee when it is there.

Sources (facts, not code): Brawl's enums from BrawlHeaders (ft/fighter.h StatusKind and MotionKind,
ft/ft_entry.h ftKind); Melee's action ids from this repo's decomp (src/melee/ft/kinds/*/forward.h);
Melee's stage geometry from libmelee's melee.stages; P+'s from the owner's replays (PPLUS.md
"2. Replays and tables"); P+'s shield and jump facts from its codeset source on the SD card.
"""

# --- Characters ------------------------------------------------------------------------------------

# melee.Character values.
(MARIO, FOX, CPTFALCON, DK, KIRBY, BOWSER, LINK, SHEIK, NESS, PEACH, POPO, NANA, PIKACHU, SAMUS,
 YOSHI, JIGGLYPUFF, MEWTWO, LUIGI, MARTH, ZELDA, YLINK, DOC, FALCO, PICHU, GAMEANDWATCH, GANONDORF,
 ROY) = range(27)

# Brawl ftKind (the active fighter: Zelda and Sheik, Samus and Zero Suit, each Pokemon) ->
# (Melee character, exact). Not exact: a Brawl-only fighter, as the nearest Melee one for the
# opponent's role (weight, speed, range).
CHARACTERS = {
    0x00: (MARIO, True),
    0x01: (DK, True),
    0x02: (LINK, True),
    0x03: (SAMUS, True),
    0x04: (YOSHI, True),
    0x05: (KIRBY, True),
    0x06: (FOX, True),
    0x07: (PIKACHU, True),
    0x08: (LUIGI, True),
    0x09: (CPTFALCON, True),
    0x0A: (NESS, True),
    0x0B: (BOWSER, True),
    0x0C: (PEACH, True),
    0x0D: (ZELDA, True),
    0x0E: (SHEIK, True),
    0x0F: (POPO, True),
    0x10: (NANA, True),
    0x11: (MARTH, True),
    0x12: (GAMEANDWATCH, True),
    0x13: (FALCO, True),
    0x14: (GANONDORF, True),
    0x15: (MARIO, False),  # Wario: mid-weight brawler, short range
    0x16: (MARTH, False),  # Meta Knight: sword, fast
    0x17: (LINK, False),  # Pit: blades and a bow
    0x18: (SHEIK, False),  # Zero Suit Samus: light, fast, long reach
    0x19: (GAMEANDWATCH, False),  # Olimar: small, projectiles
    0x1A: (NESS, False),  # Lucas
    0x1B: (PIKACHU, False),  # Diddy Kong: small and fast
    0x1D: (BOWSER, False),  # Charizard
    0x1E: (PIKACHU, False),  # Squirtle
    0x1F: (LINK, False),  # Ivysaur: tether, projectile
    0x20: (DK, False),  # King Dedede: super-heavy
    0x21: (MEWTWO, False),  # Lucario
    0x22: (ROY, False),  # Ike: heavy sword
    0x23: (SAMUS, False),  # R.O.B.: heavy, projectiles
    0x25: (JIGGLYPUFF, True),
    0x26: (MEWTWO, True),
    0x27: (ROY, True),
    0x29: (YLINK, False),  # Toon Link
    0x2C: (FOX, False),  # Wolf
    0x2D: (CPTFALCON, False),  # Knuckles (P+ puts him in the Dixie slot)
    0x2E: (SAMUS, False),  # Snake: heavy, explosives
    0x2F: (FOX, False),  # Sonic: fast, light
    0x30: (BOWSER, False),  # Giga Bowser
    0x31: (MARIO, False),  # Wario-Man
}

# The 12 characters medium-v2 was trained on (PPLUS.md), the ones slippi-ai can play.
MEDIUM_V2 = frozenset({CPTFALCON, FALCO, FOX, POPO, JIGGLYPUFF, LUIGI, MARTH, PEACH, PIKACHU,
                       SAMUS, SHEIK, YOSHI})


def playable(ft_kind):
    """slippi-ai can play this P+ fighter: a Melee veteran medium-v2 knows."""
    melee, exact = CHARACTERS.get(ft_kind, (None, False))
    return exact and melee in MEDIUM_V2


# --- Stages ----------------------------------------------------------------------------------------

# melee.Stage values.
YOSHIS_STORY, FOUNTAIN_OF_DREAMS, POKEMON_STADIUM, BATTLEFIELD, FINAL_DESTINATION, DREAMLAND = (
    6, 8, 18, 24, 25, 26)

# libmelee melee.stages: the main platform's edge (EDGE_GROUND_POSITION), the side platforms' and
# the top platform's height (None: none, or moving).
MELEE_GEOMETRY = {
    BATTLEFIELD: (68.4000015259, 27.20009994506836, 54.40010070800781),
    FINAL_DESTINATION: (85.5656967163, None, None),
    POKEMON_STADIUM: (87.75, 25.000099182128906, None),
    DREAMLAND: (77.2713012695, 30.14219856262207, 51.42539978027344),
    FOUNTAIN_OF_DREAMS: (63.3475494385, None, 42.750099182128906),
    YOSHIS_STORY: (56.0, 23.450098037719727, 42.000099182128906),
}

# P+ stage id -> (Melee stage, exact, the main platform's left and right edge, its height, and
# (a P+ platform's height, "side" or "top": the Melee platform it lines up with) or None).
# The first 16 measured in the owner's replays: the extremes of grounded x at the main platform's
# height, and the heights fighters stood at (PPLUS.md "2. Replays and tables"). The rest measured
# live, scripted (PPLUS.md "8. Stages"): a walking fighter teeters 1.60 inside the edge and stands
# 0.01 above a surface; moving and transforming stages as they are at the start. Not exact: a
# P+-only stage, as the Melee stage with the nearest width and platforms.
STAGES = {
    0x01: (BATTLEFIELD, True, -68.40, 68.40, 0.0, (54.40, "top")),
    0x02: (FINAL_DESTINATION, True, -85.55, 85.55, 0.0, None),
    0x2E: (POKEMON_STADIUM, True, -89.09, 89.09, -0.80, (26.30, "side")),  # Pokemon Stadium 2
    0x2D: (DREAMLAND, True, -77.28, 77.28, 0.0, (51.40, "top")),
    0x1F: (FOUNTAIN_OF_DREAMS, True, -63.35, 63.35, 0.0, (43.80, "top")),
    0x2A: (YOSHIS_STORY, True, -56.0, 56.0, -5.0, (37.0, "top")),  # the centre is the ground
    0x09: (BATTLEFIELD, False, -64.60, 64.60, 0.0, (27.10, "side")),  # Temple of Time
    0x21: (BATTLEFIELD, False, -69.06, 70.25, 0.10, None),  # Smashville (moving platform)
    0x23: (FINAL_DESTINATION, False, -60.0, 60.0, -20.0, None),  # Green Hill Zone
    0x0C: (FINAL_DESTINATION, False, -78.87, 78.87, 0.0, None),  # Frigate Husk
    0x04: (POKEMON_STADIUM, False, -80.55, 80.55, 48.80, (74.40, "side")),  # Luigi's Mansion
    0x03: (BATTLEFIELD, False, -80.54, 80.54, 48.80, (74.40, "side")),  # Delfino's Secret
    0x06: (FOUNTAIN_OF_DREAMS, False, -63.30, 63.30, 0.0, None),  # Bowser's Castle
    0x0D: (YOSHIS_STORY, False, -56.81, 59.65, 11.60, (60.80, "top")),  # Yoshi's Island
    0x1C: (YOSHIS_STORY, False, -58.23, 58.23, 11.60, (36.50, "side")),  # Wario Land
    0x43: (DREAMLAND, False, -78.85, 78.55, 0.0, None),  # Sky Sanctuary Zone
    # Measured live (PPLUS.md "8. Stages").
    0x19: (BATTLEFIELD, False, -65.0, 66.0, 0.0, (27.0, "side")),  # Castle Siege, first part: floor 10 right
    0x47: (BATTLEFIELD, False, -70.2, 70.2, 15.3, (71.0, "top")),  # Golden Temple
    0x49: (DREAMLAND, False, -78.25, 78.0, 0.35, (52.0, "top")),  # Ceres Space Colony (52 on the right)
    0x1D: (POKEMON_STADIUM, False, -89.25, 92.41, 0.0, (26.12, "side")),  # Distant Planet
    0x05: (BATTLEFIELD, False, -66.02, 66.02, 0.0, (30.42, "side")),  # Metal Cavern (one wide platform)
    # Pages 1 and 2: those with one main floor at the start (PPLUS.md "8. Stages" lists the rest).
    0x2F: (YOSHIS_STORY, False, -40.81, 40.81, -11.92, None),  # Peach's Castle: roof, -15.89 at the edges
    0x07: (BATTLEFIELD, False, -70.99, 70.99, -0.03, (52.74, "top")),  # Kongo Jungle: turning platforms
    0x08: (POKEMON_STADIUM, False, -89.64, 89.1, 28.3, (50.34, "side")),  # Rumble Falls: scrolls
    0x33: (BATTLEFIELD, False, -52.26, 77.2, -0.1, (26.0, "side")),  # Hyrule Castle
    0x15: (DREAMLAND, False, -81.28, 84.18, 0.0, (52.4, "top")),  # Spear Pillar
    0x13: (DREAMLAND, False, -80.0, 80.0, 0.0, (28.0, "side")),  # Lylat Cruise: tilts
    0x17: (POKEMON_STADIUM, False, -114.89, 115.34, 10.63, (37.91, "side")),  # Infinite Glacier
    0x1E: (YOSHIS_STORY, False, -64.61, 45.91, 0.0, (52.0, "top")),  # Skyworld
    0x24: (DREAMLAND, False, -86.4, 86.4, -0.02, (53.39, "top")),  # PictoChat: drawings come and go
    0x4D: (YOSHIS_STORY, False, -56.82, 59.65, 11.58, (36.5, "side")),  # WarioWare, Inc.: Yoshi's Island's shape
    0x48: (FINAL_DESTINATION, False, -141.0, 141.0, 0.0, None),  # Bell Tower
    0x0B: (YOSHIS_STORY, False, -36.0, 36.0, 0.0, (25.0, "side")),  # Norfair
    0x25: (POKEMON_STADIUM, False, -94.4, 94.4, 10.2, (37.75, "side")),  # Hanenbow: leaves tilt
    0x40: (DREAMLAND, False, -80.55, 80.55, 48.75, (101.97, "top")),  # Dracula's Castle
    0x44: (DREAMLAND, False, -79.68, 79.75, -20.09, (32.89, "top")),  # Dead Line
    0x4E: (POKEMON_STADIUM, False, -90.0, 90.0, 0.0, (21.53, "side")),  # Subspace
}


def stage_transform(stage_id):
    """(Melee stage, exact, (sx, ox, sy, oy)) for a P+ stage: Melee x = sx * x + ox and
    y = sy * y + oy line up the main platform's edges, its height and the platform named in
    STAGES. None for a stage not measured yet."""
    if stage_id not in STAGES:
        return None
    melee, exact, left, right, ground, plat = STAGES[stage_id]
    edge, side, top = MELEE_GEOMETRY[melee]
    sx = 2 * edge / (right - left)
    sy = 1.0
    if plat:
        sy = (side if plat[1] == "side" else top) / (plat[0] - ground)
    return melee, exact, (sx, -sx * (left + right) / 2, sy, -sy * ground)


def to_melee_xy(transform, x, y):
    sx, ox, sy, oy = transform
    return sx * x + ox, sy * y + oy


# --- Action states ---------------------------------------------------------------------------------

GROUND, AIR = 0, 2  # Brawl SituationKind (1 is the ledge)
FIRST_SPECIAL = 0x112  # Brawl's statuses from here on are each fighter's own

# Brawl status kind -> Melee action. An entry is an action, a (ground, air) pair, or a dict by
# Brawl motion kind (None: any other motion). Comments: Brawl status -> libmelee's name.
COMMON = {
    0x00: 14,  # Wait -> STANDING
    0x01: {0x0A: 15, 0x0B: 16, 0x0C: 17, None: 16},  # Walk -> WALK_SLOW/MIDDLE/FAST
    0x02: 14,  # Walk_Brake -> STANDING (Melee has none)
    0x03: 20,  # Dash -> DASHING
    0x04: 21,  # Run -> RUNNING
    0x05: 23,  # Run_Brake -> RUN_BRAKE
    0x06: 18,  # Turn -> TURNING
    0x07: 18,  # Turn_Dash -> TURNING (a dash back; Melee's goes through its turn)
    0x08: 19,  # Turn_Run -> TURNING_RUN
    0x09: 19,  # Turn_Run_Brake -> TURNING_RUN
    0x0A: 24,  # Jump_Squat -> KNEE_BEND
    0x0B: {0x17: 26, 0x18: 26, None: 25},  # Jump -> JUMPING_FORWARD/BACKWARD
    0x0C: {0x1A: 28, None: 27},  # Jump_Aerial -> JUMPING_ARIAL_FORWARD/BACKWARD
    0x0D: 29,  # Fly -> FALLING
    0x0E: {0x21: 30, 0x22: 31, None: 29},  # Fall -> FALLING(_FORWARD/_BACKWARD)
    0x0F: {0x24: 33, 0x25: 34, None: 32},  # Fall_Aerial -> FALLING_AERIAL(_FORWARD/_BACKWARD)
    0x10: {0x27: 36, 0x28: 37, None: 35},  # Fall_Special -> DEAD_FALL, SPECIAL_FALL_FORWARD/BACK
    0x11: 39,  # Squat -> CROUCH_START
    0x12: 40,  # Squat_Wait -> CROUCHING
    0x13: 40,  # Squat_F (crawl) -> CROUCHING
    0x14: 40,  # Squat_B -> CROUCHING
    0x15: 41,  # Squat_Rv -> CROUCH_END
    0x16: 42,  # Landing -> LANDING
    0x17: 42,  # Landing_Light -> LANDING
    0x18: {0x68: 71, 0x69: 72, 0x6A: 73, 0x6B: 74, None: 70},  # Landing_Attack_Air -> N/F/B/U/DAIR_LANDING
    0x19: 43,  # Landing_Fall_Special (wavedash, waveland) -> LANDING_SPECIAL
    0x1A: 178,  # Guard_On -> SHIELD_START
    0x1B: 179,  # Guard -> SHIELD
    0x1C: 180,  # Guard_Off -> SHIELD_RELEASE
    0x1D: 181,  # Guard_Damage -> SHIELD_STUN
    0x1E: 235,  # Escape -> SPOTDODGE
    0x1F: 233,  # Escape_F -> ROLL_FORWARD
    0x20: 234,  # Escape_B -> ROLL_BACKWARD
    0x21: 236,  # Escape_Air -> AIRDODGE
    0x22: 237,  # Rebound_Stop -> REBOUND_STOP
    0x23: 238,  # Rebound -> REBOUND
    0x24: {0x49: 45, 0x4A: 46, None: 44},  # Attack -> NEUTRAL_ATTACK_1/2/3
    0x25: {0x4B: 47, 0x4D: 49, None: 48},  # Attack_100 -> LOOPING_ATTACK_START/MIDDLE/END
    0x26: 50,  # Attack_Dash -> DASH_ATTACK
    0x27: {0x4F: 51, 0x53: 55, None: 53},  # Attack_S3 -> FTILT_HIGH/MID/LOW
    0x28: 56,  # Attack_Hi3 -> UPTILT
    0x29: 57,  # Attack_Lw3 -> DOWNTILT
    0x2A: {0x57: 58, 0x5A: 62, None: 60},  # Attack_S4_Start -> FSMASH_HIGH/MID/LOW (charge included)
    0x2B: {0x57: 58, 0x5A: 62, None: 60},  # Attack_S4_Hold
    0x2C: {0x57: 58, 0x5A: 62, None: 60},  # Attack_S4
    0x2D: 64,  # Attack_Lw4_Start -> DOWNSMASH
    0x2E: 64,  # Attack_Lw4_Hold
    0x2F: 64,  # Attack_Lw4
    0x30: 63,  # Attack_Hi4_Start -> UPSMASH
    0x31: 63,  # Attack_Hi4_Hold
    0x32: 63,  # Attack_Hi4
    0x33: {0x63: 66, 0x64: 67, 0x65: 68, 0x66: 69, None: 65},  # Attack_Air -> NAIR/FAIR/BAIR/UAIR/DAIR
    0x34: 212,  # Catch -> GRAB
    0x35: 213,  # Catch_Pull -> GRAB_PULLING
    0x36: 214,  # Catch_Dash -> GRAB_RUNNING
    0x37: 215,  # Catch_Dash_Pull -> GRAB_RUNNING_PULLING
    0x38: 212,  # Catch_Turn (pivot grab) -> GRAB
    0x39: 216,  # Catch_Wait -> GRAB_WAIT
    0x3A: 217,  # Catch_Attack -> GRAB_PUMMEL
    0x3B: 218,  # Catch_Cut -> GRAB_BREAK
    0x3C: {0x72: 220, 0x74: 221, 0x75: 222, None: 219},  # Throw -> THROW_FORWARD/BACK/UP/DOWN
    0x3D: {0x81: 226, None: 223},  # Capture_Pulled -> GRAB_PULLING_HIGH, GRAB_PULL (Melee's Lw)
    0x3E: {0x82: 227, None: 224},  # Capture_Wait -> GRABBED_WAIT_HIGH, GRABBED
    0x3F: {0x83: 228, None: 225},  # Capture_Damage -> PUMMELED_HIGH, GRAB_PUMMELED
    0x40: 229,  # Capture_Cut -> GRAB_ESCAPE
    0x41: 230,  # Capture_Jump -> GRAB_JUMP
    0x42: {0x76: 240, 0x78: 241, 0x79: 242, None: 239},  # Capture_Thrown -> THROWN_FORWARD/BACK/UP/DOWN
    0x43: {0x98: 75, 0x99: 76, 0x9A: 77, 0x9B: 78, 0x9C: 79, 0x9D: 80, 0x9E: 81, 0x9F: 82,
           0xA0: 83, None: 79},  # Damage -> DAMAGE_HIGH/NEUTRAL/LOW_1-3
    0x44: {0xA1: 84, 0xA3: 86, None: 85},  # Damage_Air -> DAMAGE_AIR_1-3
    0x45: {0xA4: 87, 0xA6: 89, 0xA7: 90, None: 88},  # Damage_Fly -> DAMAGE_FLY_HIGH/NEUTRAL/LOW/TOP
    0x46: 91,  # Damage_Fly_Roll -> DAMAGE_FLY_ROLL
    0x47: 247,  # Damage_Fly_Reflect_Lr -> BOUNCE_WALL
    0x48: 248,  # Damage_Fly_Reflect_U -> BOUNCE_CEILING
    0x49: 38,  # Damage_Fall -> TUMBLING
    # Lying down: Brawl's motion says face up (U) or down (D), as Melee's actions do.
    0x4A: {0xB3: 191, None: 183},  # Down -> TECH_MISS_UP/DOWN
    0x4B: {0xBD: 198, None: 190},  # Down_Spot -> GROUND_SPOT_UP, GROUND_ROLL_SPOT_DOWN
    0x4C: {0xB3: 191, None: 183},  # Down_Continue -> TECH_MISS_UP/DOWN
    0x4D: {0xB4: 192, None: 184},  # Down_Wait -> LYING_GROUND_UP/DOWN
    0x4E: {0xB4: 192, None: 184},  # Down_Wait_Continue
    0x4F: {0xB7: 192, None: 184},  # Down_Eat
    0x50: {0xB4: 192, None: 184},  # Lay_Down
    0x51: {0xB8: 194, None: 186},  # Down_Stand -> GROUND_GETUP, NEUTRAL_GETUP
    0x52: {0xB2: 189, 0xBA: 196, 0xBB: 197, None: 188},  # Down_Stand_Fb -> GROUND_ROLL_FORWARD/BACKWARD_UP/DOWN
    0x53: {0xB9: 195, None: 187},  # Down_Stand_Attack -> GROUND_ATTACK_UP, GETUP_ATTACK
    0x54: {0xB5: 193, 0xB6: 193, None: 185},  # Down_Damage -> LYING_GROUND_UP_HIT, DAMAGE_GROUND
    0x55: 335,  # Down_Reflect_Lr -> DOWN_REFLECT
    0x56: 205,  # Shield_Break_Fly -> SHIELD_BREAK_FLY
    0x57: 206,  # Shield_Break_Fall -> SHIELD_BREAK_FALL
    0x58: 207,  # Shield_Break_Down -> SHIELD_BREAK_DOWN_U
    0x59: 209,  # FuraFura_Stand -> SHIELD_BREAK_STAND_U
    0x5A: 211,  # FuraFura (dizzy) -> SHIELD_BREAK_TEETER (Melee's Furafura)
    0x5B: 211,  # FuraFura_End
    0x5C: 297,  # Damage_Song_Start -> DAMAGE_SONG
    0x5D: 298,  # Damage_Song -> DAMAGE_SONG_WAIT
    0x5E: 299,  # Damage_Song_End -> DAMAGE_SONG_RV
    0x5F: 300,  # Bind -> DAMAGE_BIND
    0x60: 199,  # Passive -> NEUTRAL_TECH
    0x61: {0xC0: 201, None: 200},  # Passive_Fb -> FORWARD_TECH/BACKWARD_TECH
    0x62: 202,  # Passive_Wall -> WALL_TECH
    0x63: 203,  # Passive_Wall_Jump -> WALL_TECH_JUMP
    0x64: 204,  # Passive_Ceil -> CEILING_TECH
    0x65: 249,  # Stop_Wall -> BUMP_WALL
    0x66: 250,  # Stop_Ceil -> BUMP_CIELING
    0x67: 203,  # Wall_Jump -> WALL_TECH_JUMP (Melee's nearest: a jump off a wall)
    0x72: 244,  # Pass -> PLATFORM_DROP
    0x73: 252,  # Cliff_Catch_Move -> EDGE_CATCHING
    0x74: 252,  # Cliff_Catch -> EDGE_CATCHING
    0x75: 253,  # Cliff_Wait -> EDGE_HANGING
    0x76: {0xDC: 256, None: 257},  # Cliff_Attack -> EDGE_ATTACK_SLOW/QUICK
    0x77: {0xDD: 254, None: 255},  # Cliff_Climb -> EDGE_GETUP_SLOW/QUICK
    0x78: {0xDE: 258, None: 259},  # Cliff_Escape -> EDGE_ROLL_SLOW/QUICK
    0x79: {0xDF: 260, None: 262},  # Cliff_Jump1 -> EDGE_JUMP_1_SLOW/QUICK
    0x7A: {0xE0: 261, None: 263},  # Cliff_Jump2 -> EDGE_JUMP_2_SLOW/QUICK
    0x7B: {0xE0: 261, None: 263},  # Cliff_Jump3
    0x7C: 245,  # Ottoto -> EDGE_TEETERING_START
    0x7D: 246,  # Ottoto_Wait -> EDGE_TEETERING
    0x7E: 251,  # Miss_Foot -> SLIDING_OFF_EDGE
    0x96: 92,  # Item_Pickup_Light -> ITEM_PICKUP_LIGHT
    0x97: 93,  # Item_Pickup_Heavy -> ITEM_PICKUP_HEAVY
    0x9B: 94,  # Item_Throw -> ITEM_THROW_LIGHT_FORWARD
    0x9C: 98,  # Item_Throw_Dash -> ITEM_THROW_LIGHT_DASH
    0xBD: 0,  # Dead -> DEAD_DOWN (the direction is not told apart)
    0xBE: 13,  # Rebirth -> ON_HALO_WAIT (Brawl has one status for the descent and the wait)
    0xC7: 294,  # Bury -> BURY
    0xC8: 295,  # Bury_Wait -> BURY_WAIT
    0xC9: 296,  # Bury_Jump -> BURY_JUMP
    0xCA: 325,  # Ice -> DAMAGE_ICE
    0xCB: 326,  # Ice_Jump -> DAMAGE_ICE_JUMP
    0xCF: 275,  # Clung_Captain (Falcon Dive) -> CAPTURE_CAPTAIN
    0xD0: 288,  # Swallowed -> CAPTURE_KIRBY
    0xD1: 289,  # Swallowed_Drink -> CAPTURE_WAIT_KIRBY
    0xD2: 289,  # Swallowed_Capture
    0xD3: 290,  # Swallowed_Thrown_Star -> THROWN_KIRBY_STAR
    0xD4: 292,  # Swallowed_Thrown -> THROWN_KIRBY
    0xE6: 275,  # Clung_Ganon -> CAPTURE_CAPTAIN (Melee's Ganondorf uses Falcon's)
    0xE7: 275,  # Catched_Ganon
    0xE8: 275,  # Catched_Air_Ganon
    0xE9: 275,  # Catched_Air_Fall_Ganon
    0xEA: 275,  # Catched_Air_End_Ganon
    0xEB: 276,  # Capture_Yoshi -> CAPTURE_YOSHI
    0xEC: 277,  # Yoshi_Egg -> YOSHI_EGG
    0xEE: 278,  # Koopa_Dived (Bowser's side B) -> CAPTURE_KOOPA
    0x10B: 0,  # Standby (between a KO and the respawn) -> DEAD_DOWN, as Melee stays dead then
    0x10C: 264,  # Appeal (taunt) -> TAUNT_RIGHT
    0x10D: 264,  # Smash_Appeal
    0x10E: 322,  # Entry -> ENTRY
}

# Each fighter's own statuses (FIRST_SPECIAL and up), by Brawl motion kind: Fox's, Falco's and
# Marth's special motions keep Melee's order, from motion 0x1CE up (Melee's 341, ftCo_MS_Count),
# which the replays' sequences confirm (start, loop, end; ground, air). Names are the decomp's.
_FOX_LIKE = {
    0x1CE: 341, 0x1CF: 342, 0x1D0: 343,  # SpecialNStart/Loop/End (blaster)
    0x1D1: 344, 0x1D2: 345, 0x1D3: 346,  # SpecialAirNStart/Loop/End
    0x1D4: 347, 0x1D5: 348, 0x1D6: 349,  # SpecialSStart/S/SEnd (illusion, phantasm)
    0x1D7: 350, 0x1D8: 351, 0x1D9: 352,  # SpecialAirSStart/S/SEnd
    0x1DA: 353, 0x1DB: 354,  # SpecialHiHold, SpecialHiHoldAir (fire fox, fire bird)
    0x1DC: (355, 356),  # SpecialHi, SpecialAirHi (Brawl has one motion for both)
    0x1DD: 357, 0x1DE: 358, 0x1DF: 359,  # SpecialHiLanding, SpecialHiFall, SpecialHiBound
    # Reflector (shine): Fox's are seen as start, loop, end; the hits (0x1E2, 0x1E6) by that order.
    0x1E0: 360, 0x1E1: 361, 0x1E2: 362, 0x1E3: 363,  # SpecialLwStart/Loop/Hit/End
    0x1E4: 365, 0x1E5: 366, 0x1E6: 367, 0x1E7: 368,  # SpecialAirLwStart/Loop/Hit/End
}
SPECIALS = {
    0x06: _FOX_LIKE,
    # P+'s Falco has a reflector of his own: one status, start, loop and end, hits in status 0x118.
    0x13: {**_FOX_LIKE,
           0x39: 360, 0x1E0: 361, 0x1E1: 363, 0x3B: 362,  # SpecialLwStart/Loop/End/Hit
           0x3A: 365, 0x2E: 366, 0x2F: 368, 0x3C: 367},  # SpecialAirLwStart/Loop/End/Hit
    0x11: {0x1CE + i: 341 + i for i in range(32)},  # Marth: SpecialNStart (341) .. SpecialAirLwHit (372)
    # Medium-v2's others seen in the replays: Brawl's order differs from Melee's, so each motion is
    # placed by the sequences it shows up in (stick at entry, ground or air, before and after).
    # Fewer games: only the motions seen are listed.
    0x09: {  # Captain Falcon
        0x1CE: 346, 0x1CF: 346, 0x1D0: 347, 0x1D1: 347,  # SpecialN, SpecialAirN (punch, turned)
        0x1D2: 348, 0x1D3: 349, 0x1D4: 350, 0x1D5: 351,  # SpecialSStart/S, SpecialAirSStart/S
        0x1D7: 353,  # SpecialAirHi (dive)
        0x1DA: 356, 0x1DB: 357, 0x1DC: 358,  # SpecialLw, SpecialLwEnd, SpecialAirLw (kick)
        0x1DD: 360, 0x1DF: 359,  # SpecialAirLwEndAir, SpecialAirLwEnd (an air kick's landing)
    },
    0x03: {  # Samus
        0x1D1: 342, 0x1D0: 343, 0x1CF: 344, 0x1CE: 345,  # SpecialNStart/Hold/Cancel, SpecialN
        0x1C: 344, 0x1D3: 346, 0x1D2: 347,  # (air cancel), SpecialAirNStart, SpecialAirN
        0x1D4: 348, 0x1D6: 349, 0x1D5: 350, 0x1D7: 351,  # SpecialS(Smash), SpecialAirS(Smash)
        0x1D9: 353,  # SpecialAirHi (screw attack)
        0x1DA: 354, 0x1DD: 355,  # SpecialLwBomb, SpecialAirLwBomb
    },
    0x0C: {  # Peach: P+'s float is a status of its own (0x11E), its aerials the common motions
        0x1DE: 341,  # FloatFallF
        0x62: 343, 0x63: 344, 0x64: 345, 0x65: 346, 0x66: 347,  # FloatAttackAirN/F/B/Hi/Lw
        0x1DA: 366,  # SpecialAirN (Toad)
        0x1D5: 362, 0x1D6: 363, 0x1D7: 363, 0x1D8: 363,  # SpecialAirHiStart, SpecialAirHiEnd
        0x1DD: 351,  # SpecialLw (turnip)
    },
    0x0E: {  # Sheik
        0x1CE: 341, 0x1CF: 341, 0x1D0: 343,  # SpecialNLoop (start too), SpecialNEnd (needles)
        0x1D2: 344, 0x1D3: 345, 0x1D4: 347,  # SpecialAirNStart/Loop/End
        0x1D6: 349, 0x1D8: 350, 0x1D9: 352, 0x1DB: 353,  # SpecialS/SEnd, SpecialAirS/SEnd (chain)
        0x1DE: 357, 0x1DF: 359,  # SpecialAirHiStart_0, SpecialAirHi (vanish)
    },
    0x08: {  # Luigi
        0x1CE: 341, 0x1CF: 341,  # SpecialAirN (Melee's one fireball state)
        0x1D7: 348, 0x1D8: 349, 0x1D9: 351,  # SpecialAirSStart/Hold/End (green missile)
        0x1D2: (346, 352), 0x1D3: (347, 353), 0x1D4: 345,  # SpecialS, SpecialSMisfire, SpecialSEnd
        0x1DB: 355, 0x1DC: 35,  # SpecialAirHi, then special fall (DEAD_FALL)
        0x1DD: 356,  # SpecialLw (cyclone)
    },
}


def melee_action(ft_kind, status, motion, situation):
    """The Melee action id for a P+ fighter's state, or None when the tables don't cover it."""
    if status >= FIRST_SPECIAL:
        e = SPECIALS.get(ft_kind, {}).get(motion)
    else:
        e = COMMON.get(status)
    if isinstance(e, dict):
        e = e.get(motion, e.get(None))
    if isinstance(e, tuple):
        e = e[situation == AIR]
    return e


# --- Units -----------------------------------------------------------------------------------------

# P+'s Max Shield Strength is 60 (its codeset, Injects/Fighter/Constants.asm: "[50->60]"), Melee's
# too, so the shield passes unchanged; slippi-ai scales it by 0.01 itself.
PPLUS_SHIELD_MAX = MELEE_SHIELD_MAX = 60.0


def shield_to_melee(value):
    return value * MELEE_SHIELD_MAX / PPLUS_SHIELD_MAX


def jumps_left(jumps_used, total_jumps):
    """Melee's jumps left (max_jumps - jumps used, src/pc/slp.c) from Brawl's instance work int
    Jump_Count (jumps used, the ground jump included) and the fighter's total jumps (P+'s grab code
    reads it at [[fighter + 0x60] + 0xD0] + 0x3B0: 2 for Marth and Falco, live). Both P+ values are read
    live by pplus_state.py."""
    return max(0, total_jumps - jumps_used)


# --- One fighter -----------------------------------------------------------------------------------

# shortcut: an unmapped state is read as the Melee rest pose of its situation (an opponent's
# Brawl-only special looks idle or falling); upgrade if fine-tuning shows it matters.
REST = {GROUND: 14, AIR: 29, 1: 253}  # STANDING, FALLING, EDGE_HANGING


def melee_player(ft_kind, status, motion, situation, x, y, facing, damage, shield, invulnerable,
                 jumps_used, total_jumps, transform):
    """A P+ fighter as slippi-ai's Melee player fields. Live play and the replay dataset both use
    this one mapping, so training sees what play sees. `transform` is stage_transform's third item."""
    action = melee_action(ft_kind, status, motion, situation)
    mx, my = to_melee_xy(transform, x, y)
    return {
        "character": CHARACTERS[ft_kind][0],
        "action": REST.get(situation, REST[AIR]) if action is None else action,
        "x": mx, "y": my, "percent": damage, "facing": facing > 0,
        "on_ground": situation == GROUND, "invulnerable": bool(invulnerable),
        "jumps_left": jumps_left(jumps_used, total_jumps), "shield_strength": shield_to_melee(shield),
    }
