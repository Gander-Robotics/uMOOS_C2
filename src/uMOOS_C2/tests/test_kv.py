# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
from umoos_c2.kv import kv_items, kv_keys, merge_kv, KVMemory

LAWN = "points=format=lawnmower,label=A,x=91,y=-135,height=200,width=250,lane_width=60,rows=east-west,degs=-24.34"


def test_merge_kv_replaces_in_place_and_appends():
    out = merge_kv(LAWN, "width=130")
    assert out == LAWN.replace("width=250", "width=130")
    out = merge_kv("points = format=lawnmower, label=A, x=91, y=-135", "x=10,y=20")
    assert out == "points=format=lawnmower,label=A,x=10,y=20"          # spacing normalized, order kept
    assert merge_kv("speed=1,repeat=2", "Speed=3") == "speed=3,repeat=2"  # keys match case-insensitively
    assert merge_kv("speed=1", "capture_radius=5") == "speed=1,capture_radius=5"
    assert merge_kv("pts={0,0:10,10},label=L", "label=M") == "pts={0,0:10,10},label=M"   # braces are one token
    assert merge_kv("a=1,flag,b=2", "b=3") == "a=1,flag,b=3"              # bare tokens survive
    assert kv_keys("points=format=lawnmower,X=1") == {"points", "x"} and kv_items("flag") == [(None, "flag")]


def test_kvmemory_picks_newest_value_with_the_keys():
    m = KVMemory(keep=3)
    assert m.base_for("SURVEY_UPDATE", {"width"}) is None
    m.record("SURVEY_UPDATE", LAWN)
    m.record("SURVEY_UPDATE", "speed=1.5")                    # a speed post must not become the lawnmower base
    assert m.base_for("SURVEY_UPDATE", {"width"}) == LAWN
    assert m.base_for("SURVEY_UPDATE", {"speed"}) == "speed=1.5"
    assert m.base_for("SURVEY_UPDATE", {"width", "speed"}) is None
    assert m.base_for("SURVEY_UPDATE", {"X", "Y"}) == LAWN     # case-insensitive
    m.record("SURVEY_UPDATE", LAWN.replace("x=91", "x=5"))
    assert "x=5" in m.base_for("SURVEY_UPDATE", {"width"})     # newest wins
    assert m.record("SURVEY_UPDATE", 2.0) is False and m.record("SURVEY_UPDATE", "no fields") is False
    m.record("SURVEY_UPDATE", "speed=2"); m.record("SURVEY_UPDATE", "speed=3")
    assert len(m._vals["SURVEY_UPDATE"]) == 3 and m.latest("SURVEY_UPDATE") == "speed=3"
