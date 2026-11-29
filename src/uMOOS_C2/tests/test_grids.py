# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
from pymoos2.geodesy import LocalFrame
from umoos_c2.config import ViewerConfig
from umoos_c2.grids import parse_delta, parse_grid
from umoos_c2.world import GeoStore, geo_to_dict, op_areas

G = LocalFrame(42.358456, -71.087589)
SPEC = "pts={0,0:30,0:30,20:0,20},cell_size=10,cell_vars=x:0:y:5,cell_min=x:0,cell_max=x:8,label=psg"


def test_rectangle_numbers_cells_column_by_column():
    g = parse_grid(SPEC)
    assert g.valid() and (g.nx, g.ny) == (3, 2)
    assert list(zip(g.cols, g.rows)) == [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)]
    assert g.cell_vars == ["x", "y"] and g.vals[1] == [5.0] * 6 and g.label == "psg"


def test_cells_outside_a_triangle_are_dropped():
    g = parse_grid("pts={0,0:40,0:0,40},cell_size=10")
    assert (3, 3) not in zip(g.cols, g.rows) and (0, 3) in zip(g.cols, g.rows)


def test_cell_values_and_limits_apply():
    g = parse_grid(SPEC + ",cell=4:x:99:y:7")
    assert g.vals[0][4] == 8.0 and g.vals[1][4] == 7.0 and g.scale() == (0.0, 8.0)


def test_scale_without_limits_uses_changed_cells():
    g = parse_grid("pts={0,0:20,0:20,20:0,20},cell_size=10,cell=0:v:3,cell=1:v:9")
    assert g.scale() == (3.0, 9.0)
    assert parse_grid("pts={0,0:20,0:20,20:0,20},cell_size=10").scale() == (0.0, 0.0)


def test_bad_specs_are_invalid():
    for spec in ("", "pts={0,0:1,1},cell_size=1", "pts={0,0:10,0:0,10:10,10},cell_size=1",
                 "pts={0,0:10,0:10,10},cell_size=-1", "pts={0,0:3,0:3,3},cell_size=10"):
        assert not parse_grid(spec).valid(), spec


def test_delta_forms():
    assert parse_delta("psg@1,x,2.5:3,x,1") == ("psg", "delta", [(1, "x", 2.5), (3, "x", 1.0)])
    assert parse_delta("psg@replace@1,4") == ("psg", "replace", [(1, "", 4.0)])
    for bad in ("", "psg@", "psg@nope@1,x,2", "psg@1", "@1,x,2", "psg@a,x,2"):
        assert parse_delta(bad) is None, bad


def test_delta_is_all_or_nothing():
    g = parse_grid(SPEC)
    assert g.apply_delta("delta", [(0, "x", 2.0), (1, "", 3.0)]) and g.vals[0][:2] == [2.0, 3.0]
    assert g.apply_delta("replace", [(0, "x", 1.0)]) and g.vals[0][0] == 1.0
    assert not g.apply_delta("delta", [(2, "x", 1.0), (99, "x", 1.0)]) and g.vals[0][2] == 0.0
    assert not g.apply_delta("delta", [(2, "nope", 1.0)])


def test_geostore_grid_lifecycle():
    store = GeoStore(G)
    status, obj, _ = store.add("VIEW_GRID", SPEC, "abe", 100.0)
    assert status == "upsert" and obj.kind == "grid"
    d = geo_to_dict(obj, G)
    assert d["geom"]["type"] == "grid" and d["spec"] == "" and d["geom"]["var"] == "x"
    assert len(d["geom"]["vals"]) == 6 and d["geom"]["nx"] == 3
    rev = obj.rev
    store.drain()
    assert store.grid_delta("psg@0,x,4", "abe", 101.0)
    assert obj.rev > rev and obj.dto.vals[0][0] == 4.0 and store.drain()[0] == [obj]
    assert store.grid_delta("other@0,x,4", "abe", 101.0) and store.drain()[0] == []
    assert not store.grid_delta("garbage", "abe", 101.0)
    assert store.clear(shape="grids") == [obj.id] and not store.objects


def test_inactive_grid_is_removed():
    store = GeoStore(G)
    store.add("VIEW_GRID", SPEC, "abe", 100.0)
    status, _, _ = store.add("VIEW_GRID", SPEC + ",active=false", "abe", 101.0)
    assert status == "remove" and not store.objects


def test_op_areas_group_and_position():
    lines = ["x=0,y=0,lwidth=3,group=a,label=one,lcolor=red,looped=true", "x=10,y=0,group=a",
             "lat=42.36,lon=-71.08,group=b", "group=b", "x=1,y=1,lwidth=0,group=b"]
    areas, bad = op_areas(lines, G)
    assert bad == ["group=b"] and [a["group"] for a in areas] == ["a", "b"]
    assert areas[0]["looped"] and areas[0]["lwidth"] == 3.0 and areas[0]["labels"] == ["one", ""]
    assert len(areas[0]["pts"]) == 2 and areas[1]["pts"][0] == [42.36, -71.08] and areas[1]["lwidth"] == 1.0


def test_new_config_keys_are_applied_not_superseded():
    cfg = ViewerConfig.from_lines([("log_the_image", "true"), ("grid_opaqueness", "0.5"), ("marker_scale", "2"),
                                   ("datum_size", "4"), ("datum_color", "green"), ("datum_viewable", "true")])
    assert cfg.log_the_image and cfg.grid_opaqueness == 0.5 and cfg.marker_scale == 2.0
    assert cfg.datum_size == 4.0 and cfg.datum_color == "green" and not cfg.superseded and not cfg.warnings
    d = cfg.to_dict()
    assert d["layers"]["datum"] is True and d["datum"] == {"size": 4.0, "color": d["datum"]["color"]}
    assert ViewerConfig.from_lines([]).to_dict()["layers"]["datum"] is False
