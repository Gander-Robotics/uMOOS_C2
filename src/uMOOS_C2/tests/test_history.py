# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import json

from umoos_c2.history import HistoryStore
from umoos_c2.tracked import Tracked, parse_tracked, resolve
from umoos_c2.config import ViewerConfig


class _Msg:
    def __init__(self, name, value, t, community="abe", src="pX"):
        self.name, self._v, self.time, self.community, self.src = name, value, t, community, src
    def is_double(self): return isinstance(self._v, float)
    def is_string(self): return isinstance(self._v, str)
    def is_binary(self): return False
    def double(self): return self._v
    def string(self): return self._v


def test_tracked_descriptors():
    t, err = parse_tracked({"source": "NAV_SPEED"})
    assert err is None and t == Tracked("NAV_SPEED") and t.key() == "NAV_SPEED"
    t, err = parse_tracked({"source": "SURVEY_UPDATE", "sub_var": "width"})
    assert err is None and t.key() == "SURVEY_UPDATE.width" and not t.special
    t, err = parse_tracked({"source": "special@NODE_REPORT", "sub_var": "SPD", "name": "abe"})
    assert err is None and t == Tracked("NODE_REPORT", "SPD", "NODE_REPORT", "abe") and t.key() == "NODE_REPORT[abe].SPD"
    assert parse_tracked({"source": "special@node_report", "sub_var": "SPD", "name": "active"})[0].key() == "NODE_REPORT[active].SPD"
    # the parser branches on special@: plain lines never take name=, specials need sub_var and name
    assert parse_tracked({"source": "NAV_SPEED", "name": "abe"})[1]
    assert parse_tracked({"source": "special@NODE_REPORT", "name": "abe"})[1]
    assert parse_tracked({"source": "special@NODE_REPORT", "sub_var": "SPD"})[1]
    assert parse_tracked({"source": "special@CONTACT", "sub_var": "X", "name": "a"})[1].startswith("unknown special")
    assert parse_tracked({"source": "NODE_REPORT.SPD@abe"})[1] and parse_tracked({"source": ""})[1]
    assert Tracked.from_dict(t.to_dict()) == t and Tracked.from_dict({}) is None
    # resolution
    assert resolve(Tracked("A"), _Msg("A", 1.5, 0)) == 1.5
    assert resolve(Tracked("A"), _Msg("A", "2.25", 0)) == 2.25 and resolve(Tracked("A"), _Msg("A", "SURVEY", 0)) == "SURVEY"
    rep = _Msg("NODE_REPORT", "NAME=abe,X=1.5,Y=-2,SPD=1.25,HDG=90,MODE=MODE@ACTIVE:SURVEYING", 0)
    abe = Tracked("NODE_REPORT", "SPD", "NODE_REPORT", "abe"); ben = Tracked("NODE_REPORT", "SPD", "NODE_REPORT", "ben")
    act = Tracked("NODE_REPORT", "HDG", "NODE_REPORT", "active")
    assert resolve(abe, rep) == 1.25 and resolve(ben, rep) is None
    assert resolve(act, rep, active_vname="abe") == 90.0 and resolve(act, rep, active_vname="ben") is None and resolve(act, rep) is None
    assert resolve(Tracked("NODE_REPORT", "MODE", "NODE_REPORT", "abe"), rep) == "MODE@ACTIVE:SURVEYING"
    upd = _Msg("SURVEY_UPDATE", "points=format=lawnmower,label=A,x=91,width=250,lane_width=60", 0)
    assert resolve(Tracked("SURVEY_UPDATE", "width"), upd) == 250.0 and resolve(Tracked("SURVEY_UPDATE", "nope"), upd) is None
    assert resolve(Tracked("SURVEY_UPDATE", "width"), _Msg("SURVEY_UPDATE", "speed=1.5", 0)) is None
    assert resolve(Tracked("SURVEY_UPDATE", "width"), _Msg("SURVEY_UPDATE", 3.0, 0)) is None


def test_store_ingest_filter_trim_compact_snapshot(tmp_path):
    h = HistoryStore(retention_s=100, max_points=200)
    abe = Tracked("NODE_REPORT", "SPD", "NODE_REPORT", "abe"); ben = Tracked("NODE_REPORT", "SPD", "NODE_REPORT", "ben")
    h.add(Tracked("NAV_SPEED")); h.add(abe); h.add(ben); h.add(abe)
    assert h.vars() == {"NAV_SPEED", "NODE_REPORT"} and len(h.series) == 3
    for i in range(1000):
        h.ingest(_Msg("NAV_SPEED", float(i % 7), 1000 + i * 0.5))
    h.ingest(_Msg("NODE_REPORT", "NAME=abe,SPD=1.0", 1400))
    h.ingest(_Msg("NODE_REPORT", "NAME=ben,SPD=2.0", 1400))
    assert len(h.series["NODE_REPORT[abe].SPD"].t) == 1 and h.series["NODE_REPORT[abe].SPD"].v[0] == 1.0
    assert h.series["NODE_REPORT[ben].SPD"].v[0] == 2.0
    s = h.series["NAV_SPEED"]
    assert len(s.t) == 1000
    frame = h.drain_frame()
    assert len(frame["NAV_SPEED"]["t"]) == 1000 and h.drain_frame() == {}
    h.tick(1500)                                  # retention 100 s -> keeps t >= 1400
    assert s.t[0] >= 1400 and len(s.t) <= 200 + 1
    assert set(int(v) for v in s.v) == set(range(7))   # compaction keeps extremes
    snap = h.snapshot(50)["NAV_SPEED"]
    assert len(snap["t"]) <= 50 and snap["t"] == sorted(snap["t"]) and max(snap["v"]) == 6.0 and min(snap["v"]) == 0.0
    assert s.add(0.0, 1.0) is False               # out-of-order points are refused
    p = tmp_path / "h.json"
    h.save(str(p))
    h2 = HistoryStore(retention_s=100, max_points=200)
    assert h2.load(str(p), now=1500) > 0 and "NAV_SPEED" in h2.series and h2.series["NAV_SPEED"].t[0] >= 1400
    assert h2.series["NODE_REPORT[abe].SPD"].tracked == abe
    assert h2.load(str(p), now=99999) == 0        # everything older than the window is dropped
    assert json.load(open(p))["retention"] == 100


def test_graph_config_lines():
    cfg = ViewerConfig.from_lines([
        ("graph", "title=Speed, vars=NAV_SPEED:DESIRED_SPEED, ylim=0:3, window=120, units=m/s, labels=nav:cmd"),
        ("graph", "type=ss, title=Track, x=NAV_X, y=NAV_Y, equal=true, window=all"),
        ("graph", "series={source=special@NODE_REPORT, sub_var=SPD, name=abe, label=abe}, series={source=special@NODE_REPORT, sub_var=SPD, name=ben}, invert=true"),
        ("graph", "type=ss, title=Track (x,y), x={source=special@NODE_REPORT, sub_var=X, name=abe}, y={source=special@NODE_REPORT, sub_var=Y, name=abe}"),
        ("history_seconds", "600"), ("history_points", "1000"), ("history_file", "off"),
    ])
    assert cfg.warnings == [] and [g.id for g in cfg.graphs] == ["g1", "g2", "g3", "g4"]
    a, b, c, d = cfg.graphs
    assert d.title == "Track (x,y)" and d.x.key() == "NODE_REPORT[abe].X"   # commas inside parentheses do not split the line
    assert [t.key() for t in a.series] == ["NAV_SPEED", "DESIRED_SPEED"] and a.ylim == (0.0, 3.0) and a.window == 120 and a.labels == ["nav", "cmd"]
    assert b.type == "ss" and [t.key() for t in b.series] == ["NAV_X", "NAV_Y"] and b.equal and b.window == 0
    assert [t.key() for t in c.series] == ["NODE_REPORT[abe].SPD", "NODE_REPORT[ben].SPD"] and c.labels == ["abe", "NODE_REPORT[ben].SPD"] and c.invert
    assert c.title == "NODE_REPORT[abe].SPD / NODE_REPORT[ben].SPD"
    assert cfg.history_seconds == 600 and cfg.history_points == 1000 and cfg.history_file == "off"
    bad = ViewerConfig.from_lines([("graph", "title=NoVars"), ("graph", "type=ss, x=NAV_X"), ("graph", "vars=A, ylim=5:1"),
                                   ("graph", "vars=NODE_REPORT.SPD@abe"),                           # the old spelling is gone
                                   ("graph", "series={source=special@NODE_REPORT, sub_var=SPD}")])  # a special needs name=
    assert bad.graphs == [] and len(bad.warnings) == 5
    assert cfg.to_dict()["graphs"][1]["type"] == "ss" and cfg.to_dict()["graphs"][3]["x"] == "NODE_REPORT[abe].X"
