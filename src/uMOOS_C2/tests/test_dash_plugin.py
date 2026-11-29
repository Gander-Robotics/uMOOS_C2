# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import os

import pytest

from umoos_c2.config import ViewerConfig
from umoos_c2.dash_plugin import Panel, PluginError, Context
from umoos_c2.pointer import Point, Pointer
from umoos_c2.plugins import find_plugin, gen_dash_plugin, list_plugins, search_dirs, snake_case

PLUGIN = '''
from umoos_c2.dash_plugin import DashPlugin, Label, Number, Button, Status
class P(DashPlugin):
    grid = (2, 2)
    def layout(self, settings):
        return {"1x1": Label("v"), "1x2": Number("v", 0, 10, init=float(settings.get("v", 1)), track="V"),
                "2x1": Status(), "2x2": Button("go", "Go")}
    def on_button(self, name, values):
        return [(self.settings.get("var", "OUT"), values["v"])]
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def test_config_plugin_line():
    cfg = ViewerConfig.from_lines([("dash", "type=plugin, name=lawnmower_survey, label=Survey, var=SURVEY_UPDATE, "
                                           "init={points=format=lawnmower,x=1,y=2}, start={A=1 # B=false}")])
    w = cfg.dash[0]
    assert w.type == "plugin" and w.plugin == "lawnmower_survey" and w.label == "Survey"
    assert w.settings == {"var": "SURVEY_UPDATE", "init": "points=format=lawnmower,x=1,y=2", "start": "A=1 # B=false"}
    assert w.to_dict() == {"id": "d1", "type": "plugin", "label": "Survey", "plugin": "lawnmower_survey"}
    assert not cfg.warnings


def test_config_plugin_needs_name():
    cfg = ViewerConfig.from_lines([("dash", "type=plugin, label=Survey")])
    assert not cfg.dash and cfg.warnings


def test_search_order_and_shadowing(tmp_path):
    mission = tmp_path / "mission"
    tree = tmp_path / "tree"
    write(str(mission / "plugins" / "p.py"), PLUGIN)
    write(str(tree / "lib" / "umoos_c2_plugins" / "p.py"), PLUGIN)
    write(str(tree / "lib" / "umoos_c2_plugins" / "q.py"), PLUGIN)
    os.makedirs(tree / "bin")
    path = f"/usr/bin:{tree / 'bin'}"
    assert search_dirs(str(mission), path)[:2] == [str(mission / "plugins"), str(tree / "lib" / "umoos_c2_plugins")]
    found, shadowed = find_plugin("p", str(mission), path)
    assert found == str(mission / "plugins" / "p.py") and shadowed == [str(tree / "lib" / "umoos_c2_plugins" / "p.py")]
    assert find_plugin("q", str(mission), path)[0].endswith("tree/lib/umoos_c2_plugins/q.py")
    assert [n for n, _, _ in list_plugins(str(mission), path)] == ["p", "q"]
    with pytest.raises(PluginError, match="not found"):
        find_plugin("r", str(mission), path)
    with pytest.raises(PluginError, match="module name"):
        find_plugin("../p", str(mission), path)


def test_panel_tracks_and_posts(tmp_path):
    f = tmp_path / "p.py"
    write(str(f), PLUGIN)
    panel = Panel(str(f), {"var": "X", "v": "3"}, Context())
    assert panel.values == {"v": 3.0} and panel.variables() == ["V"]
    panel.mail("V", 7.0)
    assert panel.values["v"] == 7.0
    panel.change("v", 12)
    assert panel.values["v"] == 10.0
    panel.mail("V", 2.0)
    assert panel.values["v"] == 10.0
    assert panel.press("go") == [("X", 10.0)]
    panel.mail("V", 2.0)
    assert panel.values["v"] == 2.0


def test_generated_plugin_loads(tmp_path):
    out = gen_dash_plugin("LawnmowerSurvey", "Someone", out_root=str(tmp_path))
    assert os.path.basename(out) == "lawnmower_survey"
    assert sorted(os.listdir(out)) == ["CMakeLists.txt", "lawnmower_survey.py"]
    cmake = open(os.path.join(out, "CMakeLists.txt")).read()
    assert "SET(PLUGIN_FILE lawnmower_survey.py)" in cmake and "{{" not in cmake
    panel = Panel(os.path.join(out, "lawnmower_survey.py"), {"var": "DESIRED_SPEED"}, Context())
    assert panel.plugin.title == "Lawnmower Survey" and panel.press("send") == [("DESIRED_SPEED", 1.0)]
    with pytest.raises(PluginError, match="already exists"):
        gen_dash_plugin("LawnmowerSurvey", out_root=str(tmp_path))
    with pytest.raises(PluginError, match="CamelCase"):
        gen_dash_plugin("lawnmower", out_root=str(tmp_path))


def test_snake_case():
    assert snake_case("SurveyNavState2D") == "survey_nav_state2_d"
    assert snake_case("ABCDecoder") == "abc_decoder"


CAPTURE = PLUGIN.replace("    grid = (2, 2)", """    grid = (2, 2)
    captures = {"here": {"v": "local_x"}}
    clicks = []
    def on_click(self, button, point):
        self.clicks.append((button, point.hit))""")


def test_captures_and_clicks(tmp_path):
    f = tmp_path / "p.py"
    write(str(f), CAPTURE)
    ptr = Pointer()
    ctx = Context(pointer=ptr)
    panel = Panel(str(f), {"var": "X"}, ctx)
    assert panel.to_dict()["captures"] == ["here"]
    panel.capture("here", Point(local_x=6.4))
    assert panel.values["v"] == 6.4
    panel.mail("V", 2.0)
    assert panel.values["v"] == 6.4
    panel.click("right", Point(hit="abe"))
    assert panel.plugin.clicks == [("right", "abe")]
    assert ctx.last_right_click is None
    ptr.update("right", Point(lat=1.0))
    assert ctx.last_right_click.lat == 1.0 and ctx.last_click is None and ctx.cursor is None
    with pytest.raises(KeyError):
        panel.capture("nope", Point())


def test_bad_captures(tmp_path):
    f = tmp_path / "p.py"
    write(str(f), PLUGIN.replace("    grid = (2, 2)", "    grid = (2, 2)\n    captures = {\"c\": {\"missing\": \"local_x\"}}"))
    with pytest.raises(PluginError, match="no control"):
        Panel(str(f), {}, Context())
    write(str(f), PLUGIN.replace("    grid = (2, 2)", "    grid = (2, 2)\n    captures = {\"c\": {\"v\": \"altitude\"}}"))
    with pytest.raises(PluginError, match="not one of"):
        Panel(str(f), {}, Context())


MODES = '''
from umoos_c2.dash_plugin import DashPlugin, Label, Number, Button, Status, Toggle
class M(DashPlugin):
    grid = (3, 3)
    captures = {"target": {"lat": "lat", "lon": "lon"}}
    def __init__(self, settings, ctx):
        super().__init__(settings, ctx)
        self.mode = "a"
    def layout(self, settings):
        items = {"1x1": Button("a", "A"), "1x2": Button("b", "B"), "3x1": Status()}
        if self.mode == "a":
            items["2x1"] = Number("lat", -90, 90, init=0.0)
            items["2x2"] = Number("lon", -180, 180, init=0.0)
            items["2x3"] = Number("depth", 0, 10, init=1.0, track="DEPTH_A")
        else:
            items["2x1"] = Number("lat", -90, 90, init=0.0)
            items["2x2"] = Toggle("cw", "Clockwise", init=True, track="CW_B")
        return items
    def on_button(self, name, values):
        if name in ("a", "b") and name != self.mode:
            self.mode = name
            self.relayout()
        return None
'''


def test_relayout_switches_controls(tmp_path):
    f = tmp_path / "m.py"
    write(str(f), MODES)
    panel = Panel(str(f), {}, Context())
    assert panel.rev == 1 and set(panel.controls) == {"lat", "lon", "depth"}
    assert panel.variables() == ["DEPTH_A"]
    panel.change("lat", 42.5)
    panel.change("depth", 3)
    assert panel.press("b") == []
    assert panel.rev == 2 and set(panel.controls) == {"lat", "cw"}
    assert panel.values == {"lat": 42.5, "cw": True}
    assert panel.variables() == ["CW_B"]
    assert panel.to_dict()["rev"] == 2 and panel.state()["rev"] == 2
    panel.press("b")
    assert panel.rev == 2
    panel.press("a")
    assert panel.rev == 3 and panel.values["depth"] == 3.0 and panel.values["lat"] == 42.5


EMPTY_OLD = '        else:\n            items["2x1"] = Number("lat", -90, 90, init=0.0)\n            items["2x2"] = Toggle("cw", "Clockwise", init=True, track="CW_B")'
EMPTY_NEW = '        else:\n            pass'


def test_relayout_keeps_values_through_an_empty_layout(tmp_path):
    f = tmp_path / "m.py"
    write(str(f), MODES.replace(EMPTY_OLD, EMPTY_NEW))
    panel = Panel(str(f), {}, Context())
    panel.change("lat", 42.5)
    panel.change("lon", -71.1)
    panel.press("b")
    assert panel.controls == {} and panel.values == {}
    panel.press("a")
    assert panel.values["lat"] == 42.5 and panel.values["lon"] == -71.1


def test_relayout_capture_skips_missing(tmp_path):
    f = tmp_path / "m.py"
    write(str(f), MODES)
    panel = Panel(str(f), {}, Context())
    panel.press("b")
    panel.capture("target", Point(lat=42.1, lon=-71.2))
    assert panel.values["lat"] == 42.1 and "lon" not in panel.values
    panel.press("a")
    panel.capture("target", Point(lat=42.2, lon=-71.3))
    assert panel.values["lat"] == 42.2 and panel.values["lon"] == -71.3


def test_relayout_from_mail_and_bad_layout(tmp_path):
    f = tmp_path / "m.py"
    write(str(f), MODES.replace('''    def on_button(self, name, values):''', '''    def on_mail(self, var, value):
        if var == "MODE":
            self.mode = str(value)
            self.relayout()
    subscribe = ("MODE",)
    def on_button(self, name, values):'''))
    panel = Panel(str(f), {}, Context())
    panel.mail("MODE", "b")
    assert set(panel.controls) == {"lat", "cw"}
    bad = MODES.replace('items["2x2"] = Toggle("cw", "Clockwise", init=True, track="CW_B")',
                        'items["9x9"] = Toggle("cw", "Clockwise")')
    write(str(f), bad)
    panel = Panel(str(f), {}, Context())
    with pytest.raises(PluginError, match="outside"):
        panel.press("b")


def test_capture_keeps_the_step_precision(tmp_path):
    f = tmp_path / "c.py"
    write(str(f), '''
from umoos_c2.dash_plugin import DashPlugin, Number
class C(DashPlugin):
    grid = (1, 2)
    captures = {"t": {"lat": "lat", "lon": "lon"}}
    def layout(self, settings):
        return {"1x1": Number("lat", -90, 90, step=0.0000001), "1x2": Number("lon", -180, 180, step=0.0000001)}
''')
    panel = Panel(str(f), {}, Context())
    panel.capture("t", Point(lat=42.35675214, lon=-71.08668104))
    assert panel.values == {"lat": 42.3567521, "lon": -71.086681}


def test_context_frame():
    from pymoos2.geodesy import LocalFrame
    ctx = Context(frame=LocalFrame(42.358456, -71.087589))
    x, y = ctx.to_xy(42.3567521, -71.0866810)
    lat, lon = ctx.to_latlon(x, y)
    assert abs(lat - 42.3567521) < 1e-9 and abs(lon + 71.0866810) < 1e-9
    assert Context().to_xy(1, 2) is None
