# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
End-to-end: real MOOSDB, uMOOS_C2 as a subprocess, a MOOS client feeding
node reports and geometry, a WebSocket client observing frames and sending
operator commands. Skipped when MOOSDB is not on PATH.
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest

from pymoos2.core.MOOSCommClient import MOOSCommClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOOSDB = shutil.which("MOOSDB") or shutil.which("MOOSDB", path=os.path.expanduser("~/dev/moos/moos-ivp/bin"))
pytestmark = pytest.mark.skipif(MOOSDB is None, reason="MOOSDB not on PATH")

try:
    import websockets  # noqa: F401
    HAVE_WS = True
except ImportError:
    HAVE_WS = False


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_for(pred, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def stack(tmp_path):
    db_port = free_port()
    web_port = free_port()
    mission = tmp_path / "targ_shoreside.moos"
    mission.write_text(f"""ServerHost = localhost
ServerPort = {db_port}
Community  = shoreside
LatOrigin  = 42.358456
LongOrigin = -71.087589

ProcessConfig = uMOOS_C2
{{
  AppTick    = 10
  CommsTick  = 20
  web_bind   = 127.0.0.1
  web_port   = {web_port}
  basemap    = osm
  scope      = DEPLOY_ALL
  button_1   = DEPLOY # DEPLOY_ALL=true # color=light_green
  right_context[station] = STATION_$[UP_VNAME_CLOSEST] = true
  right_context[station] = STATION_UPDATES_$[UP_VNAME_CLOSEST] = station_pt=$[XPOS],$[YPOS]
  context    = name=survey, post=SURVEY_UPDATE_ALL=points=$[POLYGON]
  button_2   = STN_RC # STATION_RC_ALL=x=$[RCLICK_LOCAL_X],y=$[RCLICK_LOCAL_Y]
  stale_report_thresh = 5
  stale_remove_thresh = 5
}}
""")
    db = subprocess.Popen([MOOSDB, str(mission)], cwd=str(tmp_path),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    env = dict(os.environ, PYTHONPATH=ROOT, UMC2_NO_BROWSER="1")
    log = open(tmp_path / "umc2.log", "w")
    app = subprocess.Popen([sys.executable, "-m", "umoos_c2", str(mission), "uMOOS_C2"], cwd=str(tmp_path),
                           env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        yield {"db_port": db_port, "web_port": web_port, "app": app, "log": tmp_path / "umc2.log"}
    finally:
        for proc in (app, db):
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
        log.close()


def http_get(port, path, timeout=2.0):
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return r.status, r.read()


def test_backend_end_to_end(stack):
    web = stack["web_port"]
    log = stack["log"]

    def up():
        try:
            return http_get(web, "/api/config")[0] == 200
        except Exception:
            return False
    assert wait_for(up, 15.0), log.read_text()

    # the page and its modules are never cacheable: a stale script against a new page would break the app
    import urllib.request
    for path in ("/", "/static/app.js", "/static/panels/dash.js"):
        with urllib.request.urlopen(f"http://127.0.0.1:{web}{path}", timeout=2) as r:
            assert r.status == 200 and "no-cache" in r.headers.get("Cache-Control", ""), (path, dict(r.headers))

    status, body = http_get(web, "/api/config")
    cfg = json.loads(body)
    assert cfg["community"] == "shoreside" and abs(cfg["origin"]["lat"] - 42.358456) < 1e-9
    assert cfg["config"]["buttons"][0]["label"] == "DEPLOY"
    assert [c["name"] for c in cfg["config"]["contexts"]] == ["station", "survey"]
    assert cfg["basemaps"][0]["name"] == "osm" and "operator_url" in cfg     # localhost is an operator

    status, body = http_get(web, "/static/shapes.json")
    assert status == 200 and "auv" in json.loads(body)["vehicles"]

    mon = MOOSCommClient("localhost", stack["db_port"], "pMon", comm_tick=20)
    mon.start()
    assert mon.wait_until_connected(5)
    for var in ("STATION_ABE", "STATION_UPDATES_ABE", "STATION_RC_ALL", "DEPLOY_ALL", "SURVEY_UPDATE_ALL", "APPCAST_REQ",
                "MISSION_HASH", "REGION_INFO", "UMC2_URL", "MVIEWER_RCLICK", "HELM_MAP_CLEAR"):
        mon.register(var)
    time.sleep(0.5)
    inbox = []

    def seen(var):
        inbox.extend(mon.fetch())
        return [m for m in inbox if m.key == var]

    assert wait_for(lambda: seen("UMC2_URL"))
    assert wait_for(lambda: seen("MISSION_HASH"))
    mh = seen("MISSION_HASH")[-1].string()
    assert mh.startswith("mhash=") and ",utc=" in mh
    assert wait_for(lambda: seen("REGION_INFO"))
    assert "lat_datum=42.358456" in seen("REGION_INFO")[-1].string()

    mon.notify("NODE_REPORT", "NAME=abe,X=10,Y=20,SPD=1.5,HDG=90,DEPTH=2,TYPE=uuv,TIME=1700000000,LENGTH=2")
    mon.notify("VIEW_POLYGON", "pts={0,0:100,0:100,100},label=west,edge_color=yellow")
    mon.notify("VIEW_POINT", "x=5,y=5,label=wpt,duration=600")
    mon.notify("DEPLOY_ALL", "false")

    if not HAVE_WS:
        pytest.skip("websockets not installed")

    async def session():
        import websockets
        out = {}
        async with websockets.connect(f"ws://127.0.0.1:{web}/ws?label=test", open_timeout=5) as ws:
            hello = json.loads(await ws.recv())
            assert hello["type"] == "hello" and hello["role"] == "operator"
            out["hello"] = hello
            snap = None
            deadline = time.time() + 10
            while time.time() < deadline:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
                if msg["type"] == "snapshot":
                    snap = msg
                    if any(v["name"] == "abe" for v in snap["vehicles"]) and len(snap["geo"]) >= 2:
                        break
                    await ws.send(json.dumps({"type": "snapshot"}))
            assert snap is not None
            out["snapshot"] = snap
            # select the appcast pane for a node/proc so the backend requests appcasts
            await ws.send(json.dumps({"type": "select", "pane": "appcast", "node": "shoreside",
                                      "proc": "uMOOS_C2", "mode": "events"}))
            # operator click on the station context near the vehicle
            abe = next(v for v in snap["vehicles"] if v["name"] == "abe")
            await ws.send(json.dumps({"type": "click", "context": "station", "button": "right",
                                      "lat": abe["lat"], "lon": abe["lon"]}))
            await ws.send(json.dumps({"type": "button", "id": "1x1"}))
            await ws.send(json.dumps({"type": "click", "context": "survey", "button": "left",
                                      "lat": abe["lat"], "lon": abe["lon"],
                                      "geometry": {"pts": [[abe["lat"], abe["lon"]],
                                                           [abe["lat"] + 0.001, abe["lon"]],
                                                           [abe["lat"] + 0.001, abe["lon"] + 0.001]]}}))
            await ws.send(json.dumps({"type": "button", "id": "2x1"}))
            await ws.send(json.dumps({"type": "pointer", "kind": "click",
                                      "point": {"lat": abe["lat"], "lon": abe["lon"], "button": "right"}}))
            await ws.send(json.dumps({"type": "button", "id": "2x1"}))
            await ws.send(json.dumps({"type": "scope_add", "var": "DEPLOY_ALL"}))
            # collect frames for a bit
            frames = []
            deadline = time.time() + 6
            while time.time() < deadline:
                try:
                    frames.append(json.loads(await asyncio.wait_for(ws.recv(), 2)))
                except asyncio.TimeoutError:
                    break
            out["frames"] = frames
        return out

    out = asyncio.run(session())
    snap = out["snapshot"]
    abe = next(v for v in snap["vehicles"] if v["name"] == "abe")
    assert abe["type"] == "auv" and abs(abe["x"] - 10) < 0.01 and abe["dep"] == 2.0
    kinds = sorted(g["kind"] for g in snap["geo"])
    assert kinds == ["point", "polygon"]
    poly = next(g for g in snap["geo"] if g["kind"] == "polygon")
    assert poly["community"] == "shoreside" and len(poly["geom"]["pts"]) == 3
    assert poly["style"]["edge"] == "#ffff00"
    assert "DEPLOY_ALL" in snap["scope"]

    assert wait_for(lambda: seen("STATION_ABE"))
    assert seen("STATION_ABE")[-1].string() == "true" and seen("STATION_ABE")[-1].src_aux.startswith("umc2=")
    upd = seen("STATION_UPDATES_ABE")[-1].string()
    assert upd.startswith("station_pt=") and "10,20" in upd.replace(".0", "")
    assert wait_for(lambda: seen("DEPLOY_ALL") and any(m.string() == "true" for m in seen("DEPLOY_ALL")))
    assert wait_for(lambda: seen("SURVEY_UPDATE_ALL"))
    survey = seen("SURVEY_UPDATE_ALL")[-1].string()
    assert survey.startswith("points=pts={") and survey.count(":") == 2
    assert wait_for(lambda: seen("STATION_RC_ALL"))
    assert len(seen("STATION_RC_ALL")) == 1 and seen("STATION_RC_ALL")[0].string().replace(".0", "") == "x=10,y=20"
    refused = [f["entry"] for f in out["frames"] if f["type"] == "oplog" and not f["entry"]["accepted"]]
    assert any("no right click yet" in e["reason"] for e in refused)
    assert wait_for(lambda: seen("MVIEWER_RCLICK"))
    assert wait_for(lambda: seen("APPCAST_REQ"))
    assert any("node=shoreside,app=uMOOS_C2" in m.string() for m in seen("APPCAST_REQ"))
    types = [f["type"] for f in out["frames"]]
    assert "frame" in types and "oplog" in types and "appcast" in types
    mon.stop()
    assert stack["app"].poll() is None, log.read_text()
