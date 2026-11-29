# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Extract vehicle and marker shapes from moos-ivp's lib_marineview/Shape_*.h
into umoos_c2/static/shapes.json.

    python tools/extract_shapes.py [path/to/moos-ivp]

The moos-ivp tree is found from the argument, $MOOSIVP_DIR, or a
moos-ivp/bin entry on PATH. The recipes below mirror
MarineViewer::drawCommonVehicle and MarineViewer::drawMarker: which
polygons are drawn, in what order, filled with which role color, and with
what offset. Shapes point along +y in "shape units"; the browser scales
them so `length` units span the vehicle's length in meters.
"""

import json
import os
import re
import sys

EXCLUDE = {"Shape_LongShipOrig.h", "Shape_ShipX.h", "Shape_ThinAUV.h", "Shape_WAMV2.h"}

ARRAY_RE = re.compile(r"double\s+(g_\w+)\s*\[\]\s*=\s*\{([^}]*)\}", re.S)
SCALAR_RE = re.compile(r"(?:double|unsigned int|int)\s+(g_\w+)\s*=\s*([-+0-9.eE]+)\s*;")

# role names the frontend maps to real colors:
#   body      vehicle color (active/inactive/report/vcolor)
#   outline   thin outline (black)
#   fin       body color, or black for the bcray variant
#   primary / secondary   marker colors
VEHICLES = {
    "kayak": dict(length="g_kayakLength", ctr=("g_kayakCtrX", "g_kayakCtrY"),
                  polys=[("g_kayakBody", "body", "outline"), ("g_kayakMidOpen", "#808080", None)]),
    "skywalker": dict(length="g_skywLength", ctr=("g_skywCtrX", "g_skywCtrY"),
                      polys=[("g_skywBody", "body", "#ffffff"), ("g_skywMid", "#808080", None)]),
    "heron": dict(length="g_heronLength", ctr=("g_heronCtrX", "g_heronCtrY"), base="g_heronBase",
                  polys=[("g_heronBody", "#8080e6", None, "hull1"), ("g_heronBody", "#8080e6", None, "hull2"),
                         ("g_heronBack", "body", None, "center"), ("g_heronFront", "#8080e6", None, "center")]),
    "smr": dict(length="g_SMR_Length", ctr=("g_SMR_CtrX", "g_SMR_CtrY"),
                polys=[("g_SMR_Body", "body", None), ("g_SMR_IBody", "#4d4d4d", None),
                       ("g_SMR_IMBody", "#cccccc", None), ("g_SMR_MotorA", "#cccccc", None),
                       ("g_SMR_MotorB", "#cccccc", None), ("g_SMR_Slash", None, "body", "center", 3)]),
    "mokai": dict(length="g_mokaiLength", ctr=("g_mokaiCtrX", "g_mokaiCtrY"),
                  polys=[("g_mokaiStern", "body", None), ("g_mokaiSlice1", "body", None),
                         ("g_mokaiSlice2", "body", None), ("g_mokaiSlice3", "body", None),
                         ("g_mokaiBow", "body", None), ("g_mokaiBody", None, "outline"),
                         ("g_mokaiMidOpen", "#808080", None)]),
    "cray": dict(length="g_crayLength", ctr=("g_crayCtrX", "g_crayCtrY"),
                 polys=[("g_crayBody", "body", None),
                        ("g_crayBaseFinR", "fin", None, "center", 1, "basefin"), ("g_crayFinR1", "fin", None),
                        ("g_crayFinR2", "fin", None), ("g_crayFinR3", "fin", None),
                        ("g_crayBaseFinL", "fin", None, "center", 1, "basefin"), ("g_crayFinL1", "fin", None),
                        ("g_crayFinL2", "fin", None), ("g_crayFinL3", "fin", None),
                        ("g_crayBody", None, "outline")]),
    "wamv": dict(length="g_wamvLength", ctr=("g_wamvCtrX", "g_wamvCtrY"), base="g_wamvBase",
                 polys=[("g_wamvBody", "body", None, "hull1"), ("g_wamvpropUnit", "#0000ff", None, "hull1"),
                        ("g_wamvBody", "body", None, "hull2"), ("g_wamvpropUnit", "#0000ff", None, "hull2"),
                        ("g_wamvPontoonConnector", "#808080", None, "center")]),
    "auv": dict(length="g_auvLength", ctr=("g_auvCtrX", "g_auvCtrY"),
                polys=[("g_auvBody", "body", "outline"), ("g_propUnit", "#0000ff", None)]),
    "glider": dict(length="g_gliderLength", ctr=("g_gliderCtrX", "g_gliderCtrY"),
                   polys=[("g_gliderWing", "body", "#000000"), ("g_gliderBody", "body", "#000000")]),
    "ship": dict(length="g_shipLength", ctr=("g_shipCtrX", "g_shipCtrY"),
                 polys=[("g_shipBody", "body", "outline")]),
    "swimmer": dict(length="g_triangleWidth", ctr=("g_triangleCtrX", "g_triangleCtrY"),
                    polys=[("g_triangleBody", "body", "outline")]),
    "buoy": dict(length="g_circleWidth", ctr=("g_circleCtrX", "g_circleCtrY"),
                 polys=[("g_circleBody", "body", "outline")]),
    "longship": dict(length="g_longShipLength", ctr=("g_longShipCtrX", "g_longShipCtrY"),
                     polys=[("g_longShipBody", "body", "outline")]),
    "default": dict(length="g_auvLength", ctr=("g_auvCtrX", "g_auvCtrY"),
                    polys=[("g_auvBody", "body", "#0000ff"), ("g_propUnit", "#0000ff", None)]),
}

MARKERS = {
    "gateway": dict(width="g_gatewayWidth", ctr=("g_gatewayCtrX", "g_gatewayCtrY"),
                    polys=[("g_gatewayBody", "primary", "#000000"), ("g_gatewayMidBody", "secondary", None)]),
    "efield": dict(width="g_efieldWidth", ctr=("g_efieldCtrX", "g_efieldCtrY"),
                   polys=[("g_efieldBody", "primary", None), ("g_efieldMidBody", "secondary", "#000000")]),
    "diamond": dict(width="g_diamondWidth", ctr=("g_diamondCtrX", "g_diamondCtrY"),
                    polys=[("g_diamondBody", "primary", "#000000")]),
    "circle": dict(width="g_circleWidth", ctr=("g_circleCtrX", "g_circleCtrY"),
                   polys=[("g_circleBody", "primary", "edge")]),
    "triangle": dict(width="g_triangleWidth", ctr=("g_triangleCtrX", "g_triangleCtrY"),
                     polys=[("g_triangleBody", "primary", "#000000")]),
    "square": dict(width="g_squareWidth", ctr=("g_squareCtrX", "g_squareCtrY"),
                   polys=[("g_squareBody", "primary", "#000000")]),
    "kelp": dict(width="g_kelpWidth", ctr=("g_kelpCtrX", "g_kelpCtrY"),
                 polys=[("g_kelpBody", "primary", None)]),
}


def find_tree(arg):
    if arg and os.path.isdir(arg):
        return arg
    env = os.environ.get("MOOSIVP_DIR")
    if env and os.path.isdir(env):
        return env
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry.rstrip("/").endswith("moos-ivp/bin"):
            return os.path.dirname(entry.rstrip("/"))
    raise SystemExit("moos-ivp tree not found; pass it as an argument or set MOOSIVP_DIR")


def parse_headers(shape_dir):
    symbols = {}
    for name in sorted(os.listdir(shape_dir)):
        if not (name.startswith("Shape_") and name.endswith(".h")) or name in EXCLUDE:
            continue
        text = open(os.path.join(shape_dir, name)).read()
        text = re.sub(r"//.*", "", text)
        for m in ARRAY_RE.finditer(text):
            nums = [float(v) for v in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", m.group(2))]
            symbols[m.group(1)] = [[nums[i], nums[i + 1]] for i in range(0, len(nums) - 1, 2)]
        for m in SCALAR_RE.finditer(text):
            symbols[m.group(1)] = float(m.group(2))
    return symbols


def build(symbols, recipes, size_key):
    out = {}
    for name, spec in recipes.items():
        entry = {size_key: symbols[spec[size_key]],
                 "ctr": [symbols[spec["ctr"][0]], symbols[spec["ctr"][1]]],
                 "base": symbols[spec["base"]] if "base" in spec else 0.0,
                 "polys": []}
        for poly in spec["polys"]:
            pts_sym, fill, stroke = poly[0], poly[1], poly[2]
            offset = poly[3] if len(poly) > 3 else "center"
            width = poly[4] if len(poly) > 4 else 1
            tag = poly[5] if len(poly) > 5 else ""
            if pts_sym not in symbols:
                raise SystemExit(f"missing symbol {pts_sym} for {name}")
            p = {"pts": symbols[pts_sym], "fill": fill, "stroke": stroke, "offset": offset, "width": width}
            if tag:
                p["tag"] = tag
            entry["polys"].append(p)
        out[name] = entry
    return out


def main():
    tree = find_tree(sys.argv[1] if len(sys.argv) > 1 else "")
    shape_dir = os.path.join(tree, "ivp", "src", "lib_marineview")
    symbols = parse_headers(shape_dir)
    data = {
        "source": "moos-ivp ivp/src/lib_marineview/Shape_*.h via tools/extract_shapes.py",
        "vehicles": build(symbols, VEHICLES, "length"),
        "markers": build(symbols, MARKERS, "width"),
        "aliases": {"uuv": "auv", "skyw": "skywalker", "bcray": "cray", "crayx": "cray", "bcrayx": "cray",
                    "track": "ship", "usv": "default", "asv": "default"},
    }
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "umoos_c2", "static", "shapes.json")
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    sys.stderr.write(f"{out}: {len(data['vehicles'])} vehicles, {len(data['markers'])} markers\n")


if __name__ == "__main__":
    main()
