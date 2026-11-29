# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
from umoos_c2.config import ViewerConfig


def test_real_plug_parses(pmv_plug_lines):
    cfg = ViewerConfig.from_lines(pmv_plug_lines)
    assert sorted(cfg.buttons) == sorted((r, c) for c in range(1, 7) for r in (1, 2))
    b1 = cfg.buttons[(1, 1)]
    assert b1.label == "DEPLOY" and b1.color == "light_green"
    assert b1.posts[0] == ("DEPLOY_ALL", "true")
    assert ("USER_AUTONOMY_ALL", "true") in b1.posts and ("SMP_MODE_ALL", "DIVE") in b1.posts
    assert cfg.buttons[(1, 2)].posts == [("CONVOY_UPDATES_ALL", '"spd_up=0.1"')]
    assert len(cfg.actions) == 9 and cfg.actions[0].var == "STATION_ALL"
    assert cfg.scopes == ["PSHARE_INPUT_SUMMARY", "NODE_BROKER_PING", "DEPLOY_ALL"]
    assert [w.key for w in cfg.watch_clusters] == ["messages", "contacts", "mission", "life_events"]
    assert cfg.watch_clusters[2].variables == ["DEPLOY", "MOOS_MANUAL_OVERRIDE", "RETURN", "STATION", "MODE"]
    assert set(cfg.contexts) == {"return_point", "station"}
    rp = cfg.contexts["return_point"]
    assert rp.side == "right" and rp.posts == [("RETURN_$[UP_VNAME_CLOSEST]", "true"),
                                               ("RETURN_UPDATES_$[UP_VNAME_CLOSEST]", "points=$[XPOS],$[YPOS]")]
    assert len(cfg.cmd_items) == 9
    deploy = [c for c in cfg.cmd_items if c.label == "DEPLOY"]
    assert len(deploy) == 5 and deploy[0].receivers[0] == "all"
    assert cfg.images == ["MIT_SP.tif"]            # tiff_file and tiff_file_b were the same file
    assert cfg.vehicles_name_mode == "names+depth"  # last wins
    assert cfg.stale_report_thresh == 10 and cfg.stale_remove_thresh == 18
    assert cfg.realmcast_channel == "abe:events"
    assert cfg.layers["circle"] is False
    assert any("set_pan_x" in w for w in cfg.warnings)
    assert any("zoom" in w for w in cfg.warnings)
    assert not any("Unhandled" in w for w in cfg.warnings), cfg.warnings


def test_new_keys():
    cfg = ViewerConfig.from_lines([
        ("web_port", "9000"), ("web_bind", "127.0.0.1"), ("operator_token", "\"abc\""),
        ("allow_remote_operators", "false"), ("start_view", "lat=42.1, lon=-71.2, zoom=15"),
        ("basemap", "esri_sat"), ("basemap", "osm, carto_dark"), ("overlay", "openseamap"),
        ("context", "name=survey, confirm=true, post=SURVEY_UPDATE_ALL=points=$(POLYGON)"),
        ("context", "name=survey, post=SURVEY_GO_ALL=true"),
        ("context", "name=zone, post={AVD_ZONE_ALL=x=$(XPOS),y=$(YPOS),radius=$(RADIUS)}"),
        ("trails_seconds", "300"), ("position_source", "xy"), ("modifier_key", "shift"),
        ("button_one", "GO # GO_ALL=true"), ("button_twenty", "STOP # DEPLOY_ALL=false"),
        ("beat_flag", "HEARTBEAT=true"), ("connection_posting", "VIEWER_UP=1"),
        ("vcolor", "abe=dodger_blue"), ("node_report_variable", "NODE_REPORT_UNC"),
        ("operator_password", "pw2"), ("fit_buffer", "0.5"), ("fit_min_span", "50"),
        ("device_position_var", "gnss_state"),
        ("theme", "auto"), ("theme_dark", "ember"), ("theme_light", "Paper"),
        ("open_browser", "false"), ("local_operator", "loopback"), ("show_images", "true"),
    ])
    assert cfg.web_port == 9000 and cfg.web_bind == "127.0.0.1"
    assert cfg.operator_token == "pw2" and cfg.allow_remote_operators is False
    assert cfg.fit_buffer == 0.5 and cfg.fit_min_span == 50 and cfg.device_position_var == "GNSS_STATE"
    assert cfg.theme == "auto" and cfg.theme_dark == "ember" and cfg.theme_light == "paper"
    assert cfg.open_browser is False and ViewerConfig.from_lines([]).open_browser is True
    assert cfg.local_operator == "loopback" and ViewerConfig.from_lines([]).local_operator == "host"
    assert cfg.show_images is True and ViewerConfig.from_lines([]).show_images is False
    assert ViewerConfig.from_lines([("local_operator", "false")]).local_operator == "none"
    assert cfg.to_dict()["themes"]["solarized-light"] == "light"
    odd = ViewerConfig.from_lines([("theme_light", "nope"), ("theme_dark", "solarized-light"), ("theme", "dusk")])
    assert odd.theme_light == "solarized-light" and odd.theme_dark == "solarized-light" and odd.theme == "dark"
    assert any("unknown palette" in w for w in odd.warnings) and any("is a light palette" in w for w in odd.warnings)
    assert cfg.start_view == (42.1, -71.2, 15.0)
    assert cfg.basemaps == ["esri_sat", "osm", "carto_dark"] and cfg.overlays == ["openseamap"]
    survey = cfg.contexts["survey"]
    assert survey.input == "polygon" and survey.confirm and len(survey.posts) == 2
    assert cfg.contexts["zone"].input == "circle" and survey.to_dict()["input"] == "polygon"
    assert cfg.contexts["zone"].posts == [("AVD_ZONE_ALL", "x=$(XPOS),y=$(YPOS),radius=$(RADIUS)")]
    assert cfg.trails_seconds == 300 and cfg.position_source == "xy" and cfg.modifier_key == "shift"
    assert cfg.buttons[(1, 1)].label == "GO" and cfg.buttons[(2, 10)].label == "STOP"
    assert cfg.beat_flags == [("HEARTBEAT", "true")] and cfg.connection_postings == [("VIEWER_UP", "1")]
    assert cfg.vcolors == {"abe": "dodger_blue"}
    assert cfg.node_report_vars == ["NODE_REPORT_UNC"]
    assert cfg.warnings == []


def test_bad_values_warn_not_crash():
    cfg = ViewerConfig.from_lines([("web_port", "lots"), ("start_view", "nope"), ("cmd", "label=x"),
                                   ("nonsense_key", "1"), ("vehicles_name_mode", "bogus")])
    assert cfg.web_port == 8800 and cfg.start_view is None and cfg.cmd_items == []
    assert any("nonsense_key" in w for w in cfg.warnings)
    assert cfg.vehicles_name_mode == "names+shortmode"
    d = cfg.to_dict()
    assert d["basemaps"] == ["osm"] and "warnings" in d


def test_button_grid_keys():
    cfg = ViewerConfig.from_lines([
        ("button_1x1", "DEPLOY # DEPLOY_ALL=true # color=light_green"),
        ("button_2x1", "RETURN # RETURN_ALL=true # color=hex:ff,88,00"),
        ("button_3x4", "ALLSTOP # DEPLOY_ALL=false # color=0.8,0.1,0.1"),
        ("button_3", "OLD # OLD_ALL=1"),
        ("button_1x1", "MOOS_MANUAL_OVERRIDE_ALL=false"),
        ("button_0x2", "BAD # X=1"), ("button_ax1", "BAD # X=1"),
    ])
    assert sorted(cfg.buttons) == [(1, 1), (1, 2), (2, 1), (3, 4)]
    assert cfg.buttons[(1, 1)].posts == [("DEPLOY_ALL", "true"), ("MOOS_MANUAL_OVERRIDE_ALL", "false")]
    assert cfg.buttons[(1, 2)].label == "OLD"
    d = {b["id"]: b for b in cfg.to_dict()["buttons"]}
    assert d["1x1"]["color"] == "#90ee90" and d["2x1"]["color"] == "#ff8800" and d["3x4"]["color"] == "#cc1a1a"
    assert d["3x4"]["row"] == 3 and d["3x4"]["col"] == 4
    assert sum("Unhandled button" in w for w in cfg.warnings) == 2


def test_context_input_from_macros():
    cfg = ViewerConfig.from_lines([
        ("left_context[transit]", "WAYPOINT_UPDATE = points=$[SEGLIST]"),
        ("left_context[transit]", "AUTONOMY_MODE = GOTO"),
        ("right_context[here]", "STATION_UPDATE = station_pt=$[XPOS],$[YPOS]"),
        ("context", "name=bad, post={A=$[SEGLIST]}, post={B=$[POLYGON]}"),
        ("left_context[mixed]", "A = $[RADIUS]"),
        ("left_context[mixed]", "B = $[POLYGON]"),
        ("context", "name=old, geometry=polygon, post={A=1}"),
    ])
    assert cfg.contexts["transit"].input == "seglist" and len(cfg.contexts["transit"].posts) == 2
    assert cfg.contexts["here"].input == "point"
    assert "bad" not in cfg.contexts
    assert cfg.contexts["mixed"].input == "circle" and len(cfg.contexts["mixed"].posts) == 1
    assert cfg.contexts["old"].input == "point"
    assert sum("mixes" in w for w in cfg.warnings) == 2
    assert any("geometry= is not used" in w for w in cfg.warnings)
