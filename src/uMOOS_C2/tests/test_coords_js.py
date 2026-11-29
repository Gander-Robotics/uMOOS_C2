# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import json
import os
import shutil
import subprocess

import pytest

STATIC = os.path.join(os.path.dirname(__file__), "..", "umoos_c2", "static")

GOOD = [
    ("42.3584, -71.0876", (42.3584, -71.0876)),
    ("42.3584 -71.0876", (42.3584, -71.0876)),
    ("42.3584N, 71.0876W", (42.3584, -71.0876)),
    ("N42.3584 W71.0876", (42.3584, -71.0876)),
    ("71.0876W, 42.3584N", (42.3584, -71.0876)),
    ("42.3584n 71.0876w", (42.3584, -71.0876)),
    ("42 21.504N, 71 05.256W", (42.3584, -71.0876)),
    ("42°21.504'N, 71°5.256'W", (42.3584, -71.0876)),
    ("42°21'30.24\"N 71°5'15.36\"W", (42.3584, -71.0876)),
    ("42º 21′ 30.24″ N, 71º 5′ 15.36″ W", (42.3584, -71.0876)),
    ("42d21m30.24s N, 71d5m15.36s W", (42.3584, -71.0876)),
    ("42 deg 21.504 min N, 71 deg 5.256 min W", (42.3584, -71.0876)),
    ("33.9 S, 151.2 E", (-33.9, 151.2)),
    ("-33.9; 151.2", (-33.9, 151.2)),
    ("lat=42.3584,lon=-71.0876", (42.3584, -71.0876)),
    ("LAT=42.3584, LONG=-71.0876", (42.3584, -71.0876)),
]
LOCAL = [("local 120,-40", (120, -40)), ("x=120,y=-40", (120, -40)), ("local x=1.5 y=2", (1.5, 2))]
BAD = [
    ("", "type a position"),
    ("42.3", "comma"),
    ("1, 2, 3", "more than one comma"),
    ("95, 10", "latitude 95"),
    ("10, 190", "longitude 190"),
    ("42 61N, 71W", "under 60"),
    ("-42S, 71W", "minus sign"),
    ("42N, 71N", "same direction"),
    ("42.5 30, 71", "decimals"),
    ("abc, 71", "can't read"),
    ("lat=42", "both lat= and lon="),
    ("local 5", "two numbers"),
]


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_parse_coords():
    cases = [t for t, _ in GOOD] + [t for t, _ in LOCAL] + [t for t, _ in BAD]
    script = (f"import {{ parseCoords }} from {json.dumps(os.path.abspath(os.path.join(STATIC, 'coords.js')))};\n"
              f"const out = {json.dumps(cases)}.map(t => {{ try {{ return parseCoords(t); }} catch (e) {{ return {{ error: e.message }}; }} }});\n"
              "console.log(JSON.stringify(out));")
    res = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(res.stdout)
    for (text, (lat, lon)), r in zip(GOOD, out):
        assert "error" not in r, (text, r)
        assert abs(r["lat"] - lat) < 1e-6 and abs(r["lon"] - lon) < 1e-6, (text, r)
    for (text, (x, y)), r in zip(LOCAL, out[len(GOOD):]):
        assert r == {"x": x, "y": y}, (text, r)
    for (text, msg), r in zip(BAD, out[len(GOOD) + len(LOCAL):]):
        assert msg in r.get("error", ""), (text, r)
