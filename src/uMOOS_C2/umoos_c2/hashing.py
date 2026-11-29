# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Mission hash in the moos-ivp HashUtils::missionHash() format:

    YYMMDD-HHMMX-ADJE-NOUN      e.g. 261106-1432K-FOXY-WEED

pLogger and the alog tools key shoreside and vehicle logs on this string
(MISSION_HASH), so the shape matters; the word lists do not.
"""

import random
import string
import time

ADJECTIVES = [
    "ABLE", "ACID", "AGED", "ARID", "AVID", "BARE", "BOLD", "BUSY", "CALM", "COLD", "COOL", "COZY",
    "CUTE", "DAMP", "DARK", "DEAR", "DEEP", "DIRE", "DRAB", "DUAL", "EASY", "EPIC", "EVEN", "FAIR",
    "FAST", "FINE", "FIRM", "FLAT", "FOXY", "FREE", "FULL", "GLAD", "GOOD", "GRAY", "GRIM", "HALE",
    "HARD", "HAZY", "HIGH", "HUGE", "IDLE", "IRON", "JUST", "KEEN", "KIND", "LAME", "LATE", "LAZY",
    "LEAN", "LIVE", "LONE", "LONG", "LOUD", "LUSH", "MEEK", "MILD", "MOOT", "MUTE", "NEAR", "NEAT",
    "NICE", "NUMB", "ODDS", "OPEN", "OVAL", "PALE", "PERT", "PINK", "POSH", "PURE", "RARE", "RAPT",
    "REAL", "RICH", "RIPE", "ROSY", "RUDE", "SAFE", "SAGE", "SANE", "SLIM", "SLOW", "SNUG", "SOFT",
    "SORE", "SOUR", "SPRY", "TALL", "TAME", "TART", "TAUT", "TIDY", "TINY", "TRIM", "TRUE", "VAST",
    "WARM", "WARY", "WAVY", "WEAK", "WILD", "WIRY", "WISE", "ZANY",
]

NOUNS = [
    "ACRE", "AXLE", "BANK", "BARN", "BASS", "BEAM", "BEAR", "BELL", "BIRD", "BOAT", "BOLT", "BONE",
    "BOOK", "BUOY", "CAGE", "CAPE", "CARP", "CLAM", "CLAY", "COAL", "CORK", "COVE", "CRAB", "CREW",
    "DECK", "DEER", "DOCK", "DOVE", "DUCK", "DUNE", "DUSK", "EDGE", "FERN", "FISH", "FLAG", "FOAM",
    "FORT", "FROG", "GATE", "GEAR", "GULF", "GULL", "HAIL", "HARE", "HAWK", "HILL", "HOOK", "HULL",
    "IRIS", "ISLE", "KELP", "KEEL", "KITE", "KNOT", "LAKE", "LAMP", "LARK", "LEAF", "LIME", "LOON",
    "MAST", "MINT", "MOLE", "MOON", "MOSS", "MOTH", "NEST", "NEWT", "OARS", "ORCA", "OWLS", "PEAK",
    "PEAR", "PIER", "PINE", "PIKE", "POND", "PUMA", "QUAY", "RAFT", "RAIL", "REEF", "REED", "RIFT",
    "ROCK", "ROPE", "RUSH", "SAIL", "SALT", "SAND", "SEAL", "SHIP", "SILO", "SLED", "SNOW", "SPAR",
    "STAR", "SWAN", "TARN", "TIDE", "TOAD", "TUNA", "VALE", "VINE", "WADE", "WAVE", "WEED", "WHARF",
    "WIND", "WOLF", "WREN", "YARD", "YAWL", "ZINC",
]


def mission_hash(now=None):
    t = time.localtime(now if now is not None else time.time())
    stamp = time.strftime("%y%m%d-%H%M", t)
    letter = random.choice(string.ascii_uppercase)
    return f"{stamp}{letter}-{random.choice(ADJECTIVES)}-{random.choice(NOUNS)}"


def mission_hash_short(full):
    """FOXY-WEED from 261106-1432K-FOXY-WEED (or from 'mhash=...,utc=...')."""
    mhash = full
    if "mhash=" in full:
        for tok in full.split(","):
            if tok.strip().startswith("mhash="):
                mhash = tok.strip()[6:]
    parts = mhash.split("-")
    return "-".join(parts[2:]) if len(parts) >= 4 else mhash
