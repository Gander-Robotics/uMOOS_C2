# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import math

from pymoos2.core.strutil import double_to_string_x

from pymoos2.geodesy import LocalFrame
from umoos_c2.macros import ClickContext, expand_click_post, expand_button_post, expand_cmd_value, expand_dash_post, dash_number
from umoos_c2.config import ViewerConfig
from umoos_c2.pointer import Point, Pointer, unresolved
from umoos_c2.world import Ledger, GeoStore, ScopeStore, geo_to_dict, style_for

G = LocalFrame(42.358456, -71.087589)


def ctx(**kw):
    base = dict(x=12.34, y=-56.78, lat=42.3579, lon=-71.0874, utc=1700000000.123, ix=3, bix=7,
                vname_closest="abe", active_vname="ben", active_x=0.0, active_y=0.0)
    base.update(kw)
    return ClickContext(**base)


def test_click_macros_values_and_var_names():
    var, val = expand_click_post("RETURN_UPDATES_$[UP_VNAME_CLOSEST]", "points=$[XPOS],$[YPOS]", ctx())
    assert var == "RETURN_UPDATES_ABE" and val == "points=12.3,-56.8"
    var, val = expand_click_post("RETURN_$[UP_VNAME_CLOSEST]", "true", ctx())
    assert var == "RETURN_ABE" and val == "true"
    var, val = expand_click_post("WPT", "$(LAT),$(LON)", ctx())
    assert val == "42.35790000,-71.08740000"
    var, val = expand_click_post("GOTO_$(UP_VNAME)", "lat=$(LAT),lon=$(LON),hdg=$(HDG),dist=$(DIST),ix=$(IX)", ctx())
    assert var == "GOTO_BEN"
    expect_hdg = (math.degrees(math.atan2(12.3, -56.8)) + 360) % 360
    assert f"hdg={expect_hdg:.2f}" in val and "dist=58.1" in val and "ix=3" in val
    var, val = expand_click_post("N", "5", ctx())
    assert val == 5.0
    var, val = expand_click_post("S", '"quoted $(X)"', ctx())
    assert val == "quoted 12"


def test_drawn_macros():
    c = ctx(pts_xy=[(0, 0), (10.04, 0), (10, 10)], radius=25)
    var, val = expand_click_post("SURVEY_UPDATE_ALL", "points=$[POLYGON]", c)
    assert val == "points=pts={0,0:10,0:10,10}"
    var, val = expand_click_post("VIEW_SEGLIST", "$(SEGLIST),label=t", c)
    assert val == "pts={0,0:10,0:10,10},label=t"
    var, val = expand_click_post("R", "rad=$(RADIUS)", c)
    assert val == "rad=25"


def to_xy(lat, lon):
    return G.to_xy(lat, lon)


def test_point_record_and_macros():
    p = Point.from_msg({"lat": 42.3579, "lon": -71.0874, "local_x": 999, "canvas_left_px": 412.4,
                        "canvas_top_px": 88, "canvas_left_pct": 51.55, "canvas_top_pct": 12.5, "window_left_px": 500,
                        "window_top_px": 140, "canvas_width_px": 800, "canvas_height_px": 704, "zoom": 17,
                        "m_per_px": 0.8854, "button": "right", "hit": "abe", "bogus": 1}, to_xy, 100.0, "c1")
    x, y = G.to_xy(42.3579, -71.0874)
    assert (p.local_x, p.local_y) == (x, y) and p.button == "right" and p.client == "c1"
    m = p.macros("RCLICK_")
    assert m["RCLICK_LOCAL_X"] == double_to_string_x(round(x, 1), 1)
    assert m["RCLICK_CANVAS_LEFT_PX"] == "412" and m["RCLICK_CANVAS_TOP_PCT"] == "12.5"
    assert m["RCLICK_LAT"] == "42.35790000" and m["RCLICK_HIT"] == "abe" and m["RCLICK_ZOOM"] == "17"
    bad = Point.from_msg({"lat": "x", "lon": float("nan")}, to_xy)
    assert bad.lat == 0.0 and bad.lon == 0.0


def test_pointer_macros_in_posts():
    ptr = Pointer()
    assert expand_button_post("S", "station_pt=$[RCLICK_LOCAL_X],$[RCLICK_LOCAL_Y]", "abe", 1.0, 0, ptr.macros()) == \
        ("S", "station_pt=$[RCLICK_LOCAL_X],$[RCLICK_LOCAL_Y]")
    assert unresolved("station_pt=$[RCLICK_LOCAL_X],$(LCLICK_LAT)") == ["RCLICK_LOCAL_X", "LCLICK_LAT"]
    ptr.update("right", Point(lat=1, lon=2, local_x=10.04, local_y=-5.0))
    var, val = expand_button_post("S", "station_pt=$[RCLICK_LOCAL_X],$[RCLICK_LOCAL_Y]", "abe", 1.0, 0, ptr.macros())
    assert val == "station_pt=10,-5" and not unresolved(val)
    assert expand_cmd_value("x=$[RCLICK_LOCAL_X],v=$[targ]", "abe", ptr.macros()) == "x=10,v=abe"
    c = ctx(pointer=ptr.macros(), point=Point(lat=42.3579, lon=-71.0874, canvas_top_pct=40.0))
    var, val = expand_click_post("A", "$[LOCAL_X],$[LOCAL_Y]:$[CANVAS_TOP_PCT]:$[RCLICK_LOCAL_X]", c)
    assert val == "12.3,-56.8:40:10"


def test_button_macros():
    assert expand_button_post("DEPLOY_ALL", "true", "abe", 10.0, 2) == ("DEPLOY_ALL", "true")
    assert expand_button_post("SPEED", "2.5", "abe", 10.0, 2) == ("SPEED", 2.5)
    assert expand_button_post("GO_$[VNAME]", "$[UTC]", "abe", 10.5, 2) == ("GO_ABE", 10.5)
    assert expand_button_post("X", 'task_time=$[UTC],n=$(BIX)', "abe", 10.5, 2) == ("X", "task_time=10.500,n=2")
    assert expand_button_post("X", '"spd_up=0.1"', "abe", 1, 1) == ("X", "spd_up=0.1")
    assert expand_cmd_value("name=$[targ],go", "abe") == "name=abe,go"


def test_dash_posts():
    cfg = ViewerConfig.from_lines([
        ("dash", "type=slider, label=Speed, var=SURVEY_UPDATE_$[UP_VNAME]:LOITER_UPDATE_$[UP_VNAME], val=speed=$[VAL], source=NAV_SPEED, min=0, max=3, step=0.1, init=2"),
        ("dash", "type=toggle, label=CW, var=LOITER_UPDATE, val=clockwise=$[VAL], source=LOITER_UPDATE, sub_var=clockwise"),
        ("dash", "type=select, label=Mission, var=MISSION, options=survey:loiter, source=MISSION"),
        ("dash", "type=number, label=Depth, var=DEPTH_CMD, step=0.5"),
        ("dash", "type=button, label=Stop, var=DEPLOY_ALL, val=false"),
        ("dash", "type=dial, label=Hdg, var=HDG_CMD, min=0, max=360, wrap=true, source=NAV_HEADING"),
        ("dash", "type=text, label=Raw (any param), var=SURVEY_UPDATE, init=speed=1.2"),
        ("dash", "type=slider, label=Lane, var=SURVEY_UPDATE, val=lane_width=$[VAL], merge=true, base={points=format=lawnmower,x=0,y=0,lane_width=20}, source=SURVEY_UPDATE, sub_var=lane_width, min=5, max=60"),
        ("dash", "type=slider, label=Spd, var=SPEED_UPDATE_$[UP_VNAME], val=speed=$[VAL], source=special@NODE_REPORT, sub_var=SPD, name=active, min=0, max=3"),
    ])
    assert cfg.warnings == [] and [w.id for w in cfg.dash] == [f"d{i}" for i in range(1, 10)]
    assert [d["label"] for d in cfg.to_dict()["dash"]] == ["Speed", "CW", "Mission", "Depth", "Stop", "Hdg", "Raw (any param)", "Lane", "Spd"]   # file order, nothing else
    w = {x.label: x for x in cfg.dash}
    assert w["Speed"].vars == ["SURVEY_UPDATE_$[UP_VNAME]", "LOITER_UPDATE_$[UP_VNAME]"] and w["Speed"].step == 0.1 and w["Speed"].source == "NAV_SPEED"
    assert w["CW"].tracked.var == "LOITER_UPDATE" and w["CW"].tracked.sub_var == "clockwise" and w["CW"].to_dict()["source"] == "LOITER_UPDATE.clockwise"
    assert w["Spd"].tracked.key() == "NODE_REPORT[active].SPD" and w["Depth"].tracked is None and w["Depth"].to_dict()["source"] == ""
    assert w["Hdg"].wrap and w["Hdg"].step == 1.0 and w["Lane"].merge and w["Lane"].base == "points=format=lawnmower,x=0,y=0,lane_width=20"
    assert w["Lane"].tracked.key() == "SURVEY_UPDATE.lane_width" and w["Hdg"].tracked.key() == "NAV_HEADING"
    assert w["Raw (any param)"].init == "speed=1.2"
    assert expand_dash_post(w["Speed"], 2.5, "abe", 10.0) == [("SURVEY_UPDATE_ABE", "speed=2.5"), ("LOITER_UPDATE_ABE", "speed=2.5")]
    assert expand_dash_post(w["Speed"], 2.0, "", 10.0) == [("SURVEY_UPDATE_", "speed=2"), ("LOITER_UPDATE_", "speed=2")]
    assert expand_dash_post(w["CW"], True, "abe", 10.0) == [("LOITER_UPDATE", "clockwise=true")]
    assert expand_dash_post(w["CW"], False, "abe", 10.0) == [("LOITER_UPDATE", "clockwise=false")]
    assert expand_dash_post(w["Mission"], "loiter", "abe", 10.0) == [("MISSION", "loiter")]
    assert expand_dash_post(w["Depth"], 3, "abe", 10.0) == [("DEPTH_CMD", 3.0)]
    assert expand_dash_post(w["Depth"], "junk", "abe", 10.0) == []
    assert expand_dash_post(w["Stop"], True, "abe", 10.0) == [("DEPLOY_ALL", "false")]
    assert expand_dash_post(w["Lane"], 25, "abe", 10.0) == [("SURVEY_UPDATE", "lane_width=25")]   # the app merges this into the last full value
    assert dash_number(0.30000000000000004) == "0.3" and dash_number(-0.0) == "0" and dash_number(120.0) == "120"
    # bad lines are refused, not half-applied
    bad = ViewerConfig.from_lines([("dash", "type=slider, label=NoVar, min=0, max=1"),
                                   ("dash", "type=gauge, source=NAV_SPEED, min=0, max=1"),                      # no display-only widgets
                                   ("dash", "type=slider, var=X, source=NODE_REPORT.SPD@abe, min=0, max=1"),   # not a variable name
                                   ("dash", "type=slider, var=X, source=special@NODE_REPORT, sub_var=SPD, min=0, max=1"),   # a special needs name=
                                   ("dash", "type=slider, var=X, source=NAV_SPEED, name=abe, min=0, max=1"),   # name= is for specials only
                                   ("dash", "type=button, label=B, var=X, val=$[VAL]"),                        # a button's val is literal
                                   ("dash", "type=button, label=B, var=X, val=1, merge=true"),
                                   ("dash", "type=slider, label=S, var=X, merge=true, min=0, max=1"),         # merge needs a k=v template
                                   ("dash", "type=slider, label=S, var=X, page=Control, min=0, max=1")])      # no pages
    assert bad.dash == [] and len(bad.warnings) == 9
    # contexts: merge/base ride along; everything else unchanged
    cfg = ViewerConfig.from_lines([("context", "name=survey_center, merge=true, base={points=format=lawnmower,x=0,y=0}, post={SURVEY_UPDATE=x=$[XPOS],y=$[YPOS]}")])
    c = cfg.contexts["survey_center"]
    assert c.merge and c.base == "points=format=lawnmower,x=0,y=0" and c.posts == [("SURVEY_UPDATE", "x=$[XPOS],y=$[YPOS]")] and c.to_dict()["merge"]


def test_ledger_latlon_truth_and_stale():
    led = Ledger(G, "latlon", history_size=5)
    v, warn = led.process_report("NAME=abe,X=10,Y=20,SPD=1,HDG=90,DEPTH=2,TYPE=uuv,TIME=100,LENGTH=2", now=100.0)
    assert v is not None and warn is None and v.vtype == "auv" and v.length == 2
    assert abs(v.x - 10) < 1e-6 and abs(v.y - 20) < 1e-6 and v.has_depth
    lat, lon = v.lat, v.lon
    v2, warn = led.process_report(f"NAME=abe,LAT={lat:.8f},LON={lon:.8f},X=99,Y=99,SPD=1,HDG=90,DEPTH=2,TYPE=uuv,TIME=101", now=101.0)
    assert abs(v2.x - 10) < 0.01 and abs(v2.y - 20) < 0.01      # lat/lon wins over x/y
    assert led.active_vname == "abe" and led.closest(9, 21) == "abe"
    assert v2.reports == 2 and len(v2.trail) == 2
    for i in range(10):
        led.process_report(f"NAME=abe,X=10,Y=20,SPD=1,HDG=90,DEPTH=2,TYPE=uuv,TIME={102+i}", now=102.0 + i)
    assert len(v2.trail) == 5
    v3, warn = led.process_report("NAME=ben,X=0,Y=0,SPD=0,HDG=0,TYPE=auv,TIME=1", now=120.0)
    assert warn and "no depth" in warn and v3 is not None
    assert led.process_report("NAME=cal,SPD=0,HDG=0,TIME=1", now=1.0) == (None, "node report for cal has neither LAT/LON nor X/Y")
    assert led.stale_names(now=200.0, thresh=85) == ["abe"]
    assert led.drain_changed() == ["abe", "ben"] and led.drain_changed() == []
    assert led.remove("abe") and led.active_vname == "ben"
    xy = Ledger(G, "xy")
    v4, _ = xy.process_report(f"NAME=d,LAT={lat:.8f},LON={lon:.8f},X=99,Y=99,SPD=1,HDG=0,TIME=1", now=1.0)
    assert v4.x == 99 and abs(v4.lat - lat) > 1e-4


def test_geostore_semantics():
    geo = GeoStore(G)
    st, obj, w = geo.add("VIEW_POLYGON", "pts={0,0:10,0:10,10},label=west,edge_color=yellow", "abe", 100.0)
    assert st == "upsert" and obj.kind == "polygon" and obj.id == "abe|polygon|west"
    rev0 = obj.rev
    st2, obj2, _ = geo.add("VIEW_POLYGON", "pts={0,0:20,0:20,20},label=west", "abe", 101.0)
    assert st2 == "upsert" and obj2.id == obj.id and obj2.rev > rev0 and len(geo.objects) == 1
    geo.add("VIEW_POLYGON", "pts={0,0:20,0:20,20},label=west", "ben", 101.0)
    assert len(geo.objects) == 2                       # per-community isolation
    ups, rems = geo.drain()
    assert len(ups) == 2 and rems == []
    st3, oid, _ = geo.add("VIEW_POLYGON", "label=west,active=false", "abe", 102.0)
    assert st3 == "remove" and oid == "abe|polygon|west" and len(geo.objects) == 1
    geo.add("VIEW_POINT", "x=1,y=2,label=p,duration=3", "abe", 100.0)
    geo.add("VIEW_POINT", "x=1,y=2,label=q", "abe", 100.0)
    assert geo.expire(102.0) == [] and geo.expire(103.5) == ["abe|point|p"]
    geo.add("VIEW_SEGLIST", "pts={0,0:5,5}", "abe", 100.0)
    geo.add("VIEW_SEGLIST", "pts={0,0:5,5}", "abe", 100.0)
    assert sum(1 for o in geo.objects.values() if o.kind == "seglist") == 1   # unlabeled dedupe by spec
    geo.add("VIEW_MARKER", "x=0,y=0,type=gateway,label=g1", "shoreside", 100.0)
    geo.add("VIEW_MARKER", "x=0,y=0,type=circle,label=c1", "shoreside", 100.0)
    gone = geo.clear(vname="shoreside", shape="marker", stype="gate")
    assert gone == ["shoreside|marker|g1"]
    assert geo.clear(vname="abe") and not [o for o in geo.objects.values() if o.community == "abe"]
    st, _, warn = geo.add("VIEW_POLYGON", "pts={0,0:10,0:10,10},format=bogus", "abe", 1.0)
    assert st == "ignore" and "unsupported" in warn
    rp_st, rp, _ = geo.add("VIEW_RANGE_PULSE", "x=0,y=0,radius=50,duration=2,label=rp", "abe", 100.0)
    assert geo.expire(101.0) == [] and "abe|range_pulse|rp" in geo.expire(102.5)


def test_geo_to_dict_latlon_and_styles():
    geo = GeoStore(G)
    _, poly, _ = geo.add("VIEW_POLYGON", "pts={0,0:100,0:100,100},label=L,fill_color=red,fill_transparency=0.4", "abe", 1.0)
    d = geo_to_dict(poly, G)
    assert d["geom"]["type"] == "path" and d["geom"]["closed"] and len(d["geom"]["pts"]) == 3
    lat0, lon0 = d["geom"]["pts"][0]
    assert abs(lat0 - 42.358456) < 1e-6 and abs(lon0 + 71.087589) < 1e-6
    assert d["style"]["fill"] == "#ff0000" and d["style"]["fill_opacity"] == 0.4
    assert d["style"]["edge"] == "#00ffff" and d["style"]["vertex"] == "#ff0000"   # pMarineViewer defaults
    _, pt, _ = geo.add("VIEW_POINT", "x=5,y=5,label=p,vertex_color=invisible", "abe", 1.0)
    assert style_for(pt)["vertex"] is None
    _, circ, _ = geo.add("VIEW_CIRCLE", "x=0,y=0,radius=30,label=c", "abe", 1.0)
    assert geo_to_dict(circ, G)["geom"] == {"type": "circle", "lat": 42.358456, "lon": -71.087589,
                                            "x": 0.0, "y": 0.0, "radius": 30.0} or \
        abs(geo_to_dict(circ, G)["geom"]["lat"] - 42.358456) < 1e-6
    _, mk, _ = geo.add("VIEW_MARKER", "x=0,y=0,type=gateway,label=g", "abe", 1.0)
    s = style_for(mk)
    assert s["primary"] == "#008000" and s["secondary"] == "#000000"
    _, vec, _ = geo.add("VIEW_VECTOR", "x=0,y=0,ang=90,mag=100,label=v", "abe", 1.0)
    g = geo_to_dict(vec, G)["geom"]
    assert g["type"] == "vector" and g["tip"][1] > g["lon"]
    _, cp, _ = geo.add("VIEW_COMMS_PULSE", "sx=0,sy=0,tx=100,ty=0,label=abe2ben", "abe", 1.0)
    assert len(geo_to_dict(cp, G)["geom"]["pts"]) == 3


def test_scope_store():
    from pymoos2.core.MOOSMsg import MOOSMsg
    from pymoos2.core.constants import MSG_NOTIFY, DATA_STRING
    s = ScopeStore()
    s.ensure("DEPLOY_ALL")
    m = MOOSMsg(MSG_NOTIFY, "DEPLOY_ALL", sval="true", data_type=DATA_STRING, time=105.0)
    m.src = "uMOOS_C2"; m.community = "shoreside"
    s.update(m, start_time=100.0)
    out = s.drain()
    assert out["DEPLOY_ALL"]["value"] == "true" and out["DEPLOY_ALL"]["time"] == 5.0
    assert s.drain() == {}
    assert s.remove("DEPLOY_ALL") and s.drain() == {"DEPLOY_ALL": None}
