# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
from umoos_c2.survey import SurveyStore, letters, clean_label
from umoos_c2.survey_app import parse_origin

import pytest


def test_letters_and_labels():
    assert [letters(i) for i in (0, 25, 26, 27, 701, 702)] == ["A", "Z", "AA", "AB", "ZZ", "AAA"]
    assert clean_label(" a b,c=d{e}:f#g ") == "a_b_c_d_e__f_g"


def test_add_set_delete_clear():
    s = SurveyStore()
    assert s.apply({"op": "add", "kind": "polygon", "pts": [[42.0, -71.0], [42.001, -71.0], [42.001, -71.001]]}) == ""
    assert s.apply({"op": "add", "kind": "seglist", "pts": [[42.0, -71.0], [42.002, -71.0]], "label": "transit 1"}) == ""
    assert s.apply({"op": "add", "kind": "circle", "pts": [[42.0, -71.0]], "radius": 25}) == ""
    d = s.to_dict()
    assert [(x["id"], x["label"], x["kind"]) for x in d["shapes"]] == [("s1", "A", "polygon"), ("s2", "transit_1", "seglist"), ("s3", "B", "circle")]
    assert d["shapes"][0]["color"] != d["shapes"][1]["color"]
    assert s.apply({"op": "set", "id": "s1", "label": "", "hidden": True}) == ""
    assert s.shapes["s1"]["label"] == "A" and s.shapes["s1"]["hidden"] is True
    assert s.apply({"op": "set", "id": "s3", "radius": 40}) == "" and s.shapes["s3"]["radius"] == 40
    rev = s.rev
    assert "vertices" in s.apply({"op": "set", "id": "s1", "pts": [[42.0, -71.0], [42.1, -71.0]]})
    assert "above 0" in s.apply({"op": "set", "id": "s3", "radius": -1})
    assert "out of range" in s.apply({"op": "add", "kind": "point", "pts": [[95, 0]]})
    assert "unknown kind" in s.apply({"op": "add", "kind": "hexagon", "pts": [[0, 0]]})
    assert "no shape" in s.apply({"op": "delete", "id": "s9"})
    assert s.rev == rev
    assert s.apply({"op": "delete", "id": "s2"}) == "" and list(s.shapes) == ["s1", "s3"]
    assert s.apply({"op": "clear"}) == "" and not s.shapes
    assert s.apply({"op": "add", "kind": "point", "pts": [[1, 2]]}) == "" and s.to_dict()["shapes"][0]["label"] == "A"


def test_origin():
    s = SurveyStore()
    assert s.to_dict()["origin"] is None
    assert s.apply({"op": "origin", "lat": 42.5, "lon": -71.5}) == ""
    assert s.to_dict()["origin"] == {"lat": 42.5, "lon": -71.5}
    fixed = SurveyStore((42.0, -71.0), origin_fixed=True)
    assert "fixed" in fixed.apply({"op": "origin", "lat": 1, "lon": 2})


def test_parse_origin():
    assert parse_origin("42.3584,-71.0876") == (42.3584, -71.0876)
    with pytest.raises(ValueError):
        parse_origin("42.3584")
    with pytest.raises(ValueError):
        parse_origin("95,0")
