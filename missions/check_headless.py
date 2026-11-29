# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Drive the uMOOS_C2 example missions headlessly and check the click, button,
dash and bridging paths against MOOSDB.

    ~/dev/moos/venv/bin/python check_headless.py

Launches each mission with pAntler (no uMAC, no browser), talks to uMOOS_C2
over its WebSocket as a localhost operator, and reads the helm variables
back from MOOSDB. 02 and 03 run on side ports (MOOSDB 9400-9403, pShare
9600-9603, web 8840-8841) so a mission you have running is left alone; 01
uses 9000 and 8842. It only ever stops the processes it started. Pass 02,
03 or 01 to run a subset. Prints PASS/FAIL per check and a total.
"""
import json, math, os, signal, subprocess, sys, time, urllib.request
SAND = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.normpath(os.path.join(SAND, "..", "src", "uMOOS_C2"))
TREE_BIN = os.path.normpath(os.path.join(SAND, "..", "bin"))
sys.path.insert(0, APP_DIR)
from pymoos2.core.MOOSCommClient import MOOSCommClient
from pymoos2.geodesy import LocalFrame
from websockets.sync.client import connect

ENV = dict(os.environ, PATH=TREE_BIN + ":" + os.environ["PATH"], UMC2_NO_BROWSER="1")
RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("  | " + str(detail)[:160] if detail else ""), flush=True)

class Mon:
    def __init__(self, port, vars_):
        self.c = MOOSCommClient("localhost", port, f"pSandboxMon{port}", comm_tick=20)
        self.c.start(); self.c.wait_until_connected(15)
        for v in vars_: self.c.register(v)
        self.vals = {}
        self.hist = {}
    def poll(self):
        for m in self.c.fetch():
            v = m.string() if m.is_string() else m.double()
            self.vals[m.key] = v
            self.hist.setdefault(m.key, []).append(v)
    def get(self, k): self.poll(); return self.vals.get(k)
    def wait(self, k, pred, timeout, ws=None):
        t0 = time.time()
        start = len(self.hist.get(k, []))
        while time.time() - t0 < timeout:
            self.poll()
            if ws: ws.drain()
            for v in self.hist.get(k, [])[start:]:
                if pred(v): return v
            start = len(self.hist.get(k, []))
            time.sleep(0.2)
        return self.get(k)
    def stop(self): self.c.stop()

class WS:
    def __init__(self, url):
        self.ws = connect(url, open_timeout=10)
        self.hello = None; self.snap = None
        t0 = time.time()
        while time.time() - t0 < 15 and (self.hello is None or self.snap is None):
            m = self.recv(2)
            if not m: continue
            if m["type"] == "hello": self.hello = m
            if m["type"] == "snapshot": self.snap = m
    def recv(self, timeout=0.5):
        try: return json.loads(self.ws.recv(timeout=timeout))
        except Exception: return None
    def drain(self):
        while self.recv(0.05): pass
    def send(self, obj): self.ws.send(json.dumps(obj))
    def click(self, ctx, lat, lon): self.send({"type": "click", "context": ctx, "button": "right", "lat": lat, "lon": lon})
    def button(self, label):
        btns = (self.hello or {}).get("config", {}).get("buttons", [])
        b = next((b for b in btns if b["label"] == label), None)
        if b is None: raise KeyError(f"no button labeled {label}: {[x['label'] for x in btns]}")
        self.send({"type": "button", "id": b["id"]})
    def close(self):
        try: self.ws.close()
        except Exception: pass

def wait_http(url, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try: return json.loads(urllib.request.urlopen(url, timeout=2).read())
        except Exception: time.sleep(0.5)
    return None

def state(web): return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{web}/api/state", timeout=3).read())

def start(cwd, targ):
    return subprocess.Popen(["pAntler", targ], cwd=cwd, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

def listeners(*ports):
    out = set()
    for port in ports:
        try:
            r = subprocess.run(["lsof", "-t", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True)
            out.update(int(x) for x in r.stdout.split())
        except (OSError, ValueError):
            pass
    return out

def require_free(*ports):
    busy = listeners(*ports)
    if busy:
        raise RuntimeError(f"ports {ports} already in use by pids {sorted(busy)}; stop that mission first")

def stop(*procs, ports=()):
    # pAntler's children outlive its process group; the MOOSDBs are found by the ports this run opened
    for p in procs:
        try: os.killpg(p.pid, signal.SIGTERM)
        except Exception: pass
    time.sleep(2)
    for p in procs:
        try: os.killpg(p.pid, signal.SIGKILL)
        except Exception: pass
    for pid in listeners(*ports):
        try: os.kill(pid, signal.SIGTERM)
        except Exception: pass
    time.sleep(1)

MIT = LocalFrame(42.358456, -71.087589)
SSS = LocalFrame(42.358501877, -71.087454052)     # sensor_spec_survey's own datum (plug_origin_warp.moos)
def ll(g, x, y): return g.to_latlon(x, y)

# ------------------------------------------------------------------ 02
def test_02():
    d = f"{SAND}/02_c2_single"; web = 8840; port = 9400
    require_free(port, web)
    subprocess.run(["./launch.sh", "-j", "4", f"--port={port}", f"--web={web}", "--password=test"], cwd=d, env=ENV, check=True)
    p = start(d, "targ_abe.moos")
    try:
        cfg = wait_http(f"http://127.0.0.1:{web}/api/config")
        check("02 uMOOS_C2 up", cfg is not None)
        mon = Mon(port, ["MODE", "SURVEY_UPDATE", "LOITER_UPDATE", "RETURN_UPDATE", "WAYPOINT_UPDATE", "HEADING_UPDATE", "NAV_X", "NAV_Y", "NAV_SPEED", "VIEW_MARKER", "IVPHELM_STATE", "STATION_UPDATE"])
        ws = WS(f"http://127.0.0.1:{web}/ws?label=sandbox".replace("http", "ws"))
        check("02 hello operator", ws.hello and ws.hello["role"] == "operator", ws.hello and ws.hello.get("role"))
        names = [c["name"] for c in (ws.snap or {}).get("contexts", [])]
        check("02 contexts loaded", set(names) >= {"goto", "station_here", "survey_center", "loiter_center", "return_point", "survey_polygon", "transit_line", "mark_zone", "range_to_active"}, names)
        t0 = time.time()
        while time.time() - t0 < 20 and not state(web)["vehicles"]: time.sleep(0.5)
        check("02 vehicle abe visible", [v["name"] for v in state(web)["vehicles"]] == ["abe"])
        # survey center
        lat, lon = ll(MIT, 100, -150); ws.click("survey_center", lat, lon)
        v = mon.wait("SURVEY_UPDATE", lambda s: "lawnmower" in str(s), 5, ws=ws)
        check("02 survey_center -> SURVEY_UPDATE merged onto base", v and "x=100" in v and "y=-150" in v and "lane_width=30" in v, v)
        # deploy
        ws.button("DEPLOY")
        v = mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 8, ws=ws); check("02 DEPLOY -> SURVEYING", v == "ACTIVE:SURVEYING", v)
        v = mon.wait("NAV_SPEED", lambda s: float(s) > 0.5, 20, ws=ws); check("02 vehicle moving", v and float(v) > 0.5, v)
        # loiter center + mode
        lat, lon = ll(MIT, -80, -140); ws.click("loiter_center", lat, lon)
        v = mon.wait("LOITER_UPDATE", lambda s: "center_assign" in str(s), 5, ws=ws); check("02 loiter_center -> LOITER_UPDATE", v and "center_assign=-80" in v, v)
        ws.button("LOITER")
        v = mon.wait("MODE", lambda s: s == "ACTIVE:LOITERING", 8, ws=ws); check("02 LOITER -> LOITERING", v == "ACTIVE:LOITERING", v)
        # return point: set but do not go home
        lat, lon = ll(MIT, 20, -60); ws.click("return_point", lat, lon)
        v = mon.wait("RETURN_UPDATE", lambda s: "point=" in str(s), 5, ws=ws); check("02 return_point -> RETURN_UPDATE", v and "point=20" in v and "-60" in v, v)
        time.sleep(3)
        check("02 return point does NOT trigger return", mon.get("MODE") == "ACTIVE:LOITERING", mon.get("MODE"))
        mk = [g for g in state(web)["geo"] if g.get("label") == "return_abe"]
        check("02 return marker moved", mk and abs(mk[0]["geom"].get("x", 0) - 20) < 1.5, mk and mk[0]["geom"])
        # return
        ws.button("RETURN")
        v = mon.wait("MODE", lambda s: s == "ACTIVE:RETURNING", 8, ws=ws); check("02 RETURN -> RETURNING", v == "ACTIVE:RETURNING", v)
        t0 = time.time(); dist = 1e9
        while time.time() - t0 < 90:
            x, y = mon.get("NAV_X"), mon.get("NAV_Y")
            if x is not None and y is not None: dist = math.hypot(float(x) - 20, float(y) + 60)
            if dist < 8: break
            ws.drain(); time.sleep(0.5)
        check("02 arrived at return point", dist < 8, f"dist={dist:.1f}")
        v = mon.wait("MODE", lambda s: s == "ACTIVE:STATION-KEEPING", 20, ws=ws); check("02 endflag -> STATION-KEEPING", v == "ACTIVE:STATION-KEEPING", v)
        ws.button("LOITER"); v = mon.wait("MODE", lambda s: s == "ACTIVE:LOITERING", 8, ws=ws); check("02 LOITER after station -> LOITERING", v == "ACTIVE:LOITERING", v)
        lat, lon = ll(MIT, 60, -90); ws.click("goto", lat, lon)
        v = mon.wait("MODE", lambda s: s == "ACTIVE:GOTO", 8, ws=ws); check("02 goto context -> GOTO", v == "ACTIVE:GOTO", v)
        v = mon.get("WAYPOINT_UPDATE"); check("02 goto context -> WAYPOINT_UPDATE", v and "points=60" in str(v), v)
        ws.button("MANUAL"); v = mon.wait("MODE", lambda s: s == "ACTIVE:MANUAL", 8, ws=ws); check("02 MANUAL -> MANUAL", v == "ACTIVE:MANUAL", v)
        ws.button("REG_B"); v = mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 8, ws=ws); check("02 REG_B -> SURVEYING with region B", v == "ACTIVE:SURVEYING" and "label=B" in str(mon.get("SURVEY_UPDATE")), mon.get("SURVEY_UPDATE"))
        lat, lon = ll(MIT, -40, -80); ws.click("station_here", lat, lon)
        v = mon.wait("MODE", lambda s: s == "ACTIVE:STATION-KEEPING", 8, ws=ws); check("02 station_here -> STATION-KEEPING", v == "ACTIVE:STATION-KEEPING", v)
        ws.button("ALLSTOP"); v = mon.wait("MODE", lambda s: s == "INACTIVE", 8, ws=ws); check("02 ALLSTOP -> INACTIVE", v == "INACTIVE", v)
        # dash widgets: one screen, no pages; ids follow config order
        dash = {w["label"]: w for w in (ws.hello.get("config", {}).get("dash") or [])}
        check("02 dash controls in hello, no page field", {"Speed (survey, goto, loiter)", "Lane spacing", "Survey rotation", "Loiter clockwise", "Autonomy mode", "ALL STOP", "Manual heading"} <= set(dash) and all("page" not in w for w in dash.values()), sorted(dash))
        ws.button("DEPLOY"); ws.button("SURVEY"); mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 8, ws=ws)
        ws.send({"type": "dash", "id": dash["Speed (survey, goto, loiter)"]["id"], "value": 2.5})
        v = mon.wait("SURVEY_UPDATE", lambda s: str(s) == "speed=2.5", 5, ws=ws); check("02 dash slider -> SURVEY_UPDATE speed=2.5", v == "speed=2.5", v)
        v = mon.wait("WAYPOINT_UPDATE", lambda s: str(s) == "speed=2.5", 3, ws=ws); check("02 same slider -> WAYPOINT_UPDATE speed=2.5", v == "speed=2.5", v)
        v = mon.wait("LOITER_UPDATE", lambda s: str(s) == "speed=2.5", 3, ws=ws); check("02 same slider -> LOITER_UPDATE speed=2.5", v == "speed=2.5", v)
        # merge: the last full survey was REG_B; lane spacing edits that one field of it
        ws.send({"type": "dash", "id": dash["Lane spacing"]["id"], "value": 25})
        v = mon.wait("SURVEY_UPDATE", lambda s: "lane_width=25" in str(s), 5, ws=ws)
        check("02 dash merge -> whole REG_B spec with lane_width=25", v and "format=lawnmower" in v and "label=B" in v and "x=160" in v and "lane_width=25" in v and "speed" not in v, v)
        ws.send({"type": "dash", "id": dash["Survey rotation"]["id"], "value": 45})
        v = mon.wait("SURVEY_UPDATE", lambda s: "degs=45" in str(s), 5, ws=ws); check("02 dash merge keeps the spacing while rotating", v and "lane_width=25" in v and "degs=45" in v, v)
        lat, lon = ll(MIT, -30, -90); ws.click("survey_center", lat, lon)
        v = mon.wait("SURVEY_UPDATE", lambda s: "x=-30" in str(s), 5, ws=ws); check("02 survey_center merge keeps spacing and rotation", v and "y=-90" in v and "lane_width=25" in v and "degs=45" in v, v)
        ws.send({"type": "dash", "id": dash["Loiter clockwise"]["id"], "value": True})
        v = mon.wait("LOITER_UPDATE", lambda s: str(s) == "clockwise=true", 5, ws=ws); check("02 dash toggle -> LOITER_UPDATE clockwise=true", v == "clockwise=true", v)
        ws.send({"type": "dash", "id": dash["Autonomy mode"]["id"], "value": "LOITER"})
        v = mon.wait("MODE", lambda s: s == "ACTIVE:LOITERING", 8, ws=ws); check("02 dash select -> AUTONOMY_MODE=LOITER -> LOITERING", v == "ACTIVE:LOITERING", v)
        ws.send({"type": "dash", "id": dash["Manual heading"]["id"], "value": 95})
        v = mon.wait("HEADING_UPDATE", lambda s: str(s) == "heading=95", 5, ws=ws); check("02 dash dial -> HEADING_UPDATE heading=95", v == "heading=95", v)
        ws.send({"type": "dash", "id": dash["ALL STOP"]["id"], "value": True})
        v = mon.wait("MODE", lambda s: s == "INACTIVE", 8, ws=ws); check("02 dash button -> INACTIVE", v == "INACTIVE", v)
        test_02_plugin(ws, mon, web)
        test_02_clicks(ws, mon, web)
        sc = state(web)["scope"]
        check("02 tracked variables streamed in scope", "NAV_SPEED" in sc and "NAV_HEADING" in sc and "LOITER_UPDATE" in sc, sorted(sc)[:12])
        # uGraphViz history: snapshot on subscribe, then points in frames
        ws.drain(); ws.send({"type": "history_sub"})
        snap = None; t0 = time.time()
        while time.time() - t0 < 8 and snap is None:
            m = ws.recv(1)
            if m and m.get("type") == "history_snapshot": snap = m
        keys = sorted((snap or {}).get("series", {}))
        check("02 history snapshot has the graphed series", snap is not None and {"NAV_SPEED", "NAV_HEADING", "NAV_X", "NAV_Y"} <= set(keys), keys)
        check("02 history snapshot carries points", snap is not None and len(snap["series"]["NAV_SPEED"]["t"]) > 10, snap and len(snap["series"]["NAV_SPEED"]["t"]))
        got = 0; t0 = time.time()
        while time.time() - t0 < 6:
            m = ws.recv(1)
            if m and m.get("type") == "frame" and "series" in m: got += len(m["series"].get("NAV_SPEED", {}).get("t", []))
        check("02 history points stream in frames while subscribed", got > 5, f"{got} NAV_SPEED points in 6 s")
        ws.send({"type": "history_unsub"})
        # appcast tree
        ws.send({"type": "select", "pane": "appcast", "node": "abe", "proc": "pHelmIvP", "mode": "events"})
        time.sleep(6); st = state(web)
        tree = st.get("appcast_tree") or {}
        procs = [p["proc"] for p in (tree.get("procs") or {}).get("abe", [])]
        check("02 appcasts from abe", "pHelmIvP" in procs, procs)
        ac0 = next((p["ac"] for p in tree["procs"]["abe"] if p["proc"] == "pHelmIvP"), 0)
        time.sleep(5); ws.drain()
        ac1 = next((p["ac"] for p in state(web)["appcast_tree"]["procs"]["abe"] if p["proc"] == "pHelmIvP"), 0)
        check("02 AC count climbs while selected", ac1 > ac0, f"{ac0} -> {ac1}")
        ws.close(); mon.stop()
    finally:
        stop(p, ports=(port, web))

def inside(poly, x, y, tol):
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0) < -tol * math.hypot(x1 - x0, y1 - y0):
            return False
    return True

def test_02_plugin(ws, mon, web):
    panels = (ws.hello or {}).get("dash_panels", {})
    pid = next((k for k, p in panels.items() if p.get("plugin") == "lawnmower_survey"), None)
    check("02 plugin lawnmower_survey loaded from lib/umoos_c2_plugins", pid and panels[pid]["file"].endswith("lib/umoos_c2_plugins/lawnmower_survey.py") and panels[pid]["grid"] == [10, 4], pid and panels[pid]["file"])
    if not pid: return
    vals = state(web)["dash_state"][pid]["values"]
    check("02 plugin form follows the last SURVEY_UPDATE", vals["x"] == -30 and vals["y"] == -90 and vals["lane_width"] == 25 and vals["degs"] == 45, vals)
    want = {"label": "P", "x": 60, "y": -110, "width": 140, "height": 90, "lane_width": 15, "rows": "north-south", "degs": 30, "speed": 1.2, "start": True}
    for k, v in want.items():
        ws.send({"type": "dash_plugin", "id": pid, "action": "change", "name": k, "value": v})
    time.sleep(1.5); ws.drain()
    st = state(web)["dash_state"][pid]
    check("02 plugin preview shows the whole survey", "label=P,x=60,y=-110,width=140,height=90,lane_width=15,rows=north-south,degs=30" in st["preview"] and "speed=1.2" in st["preview"], st["preview"])
    ws.send({"type": "dash_plugin", "id": pid, "action": "press", "name": "show"})
    time.sleep(1.5)
    outline = [g for g in state(web)["geo"] if g["label"] == "survey_outline"]
    check("02 plugin Show outline -> VIEW_POLYGON on the map", len(outline) == 1 and len(outline[0]["geom"]["pts"]) == 4, outline and outline[0]["spec"])
    poly = [MIT.to_xy(la, lo) for la, lo in outline[0]["geom"]["pts"]] if outline else []
    check("02 plugin outline not sent to the helm yet", "label=P" not in str(mon.get("SURVEY_UPDATE")), mon.get("SURVEY_UPDATE"))
    ws.send({"type": "dash_plugin", "id": pid, "action": "press", "name": "send"})
    v = mon.wait("SURVEY_UPDATE", lambda s: "label=P" in str(s), 5, ws=ws)
    check("02 plugin Send -> SURVEY_UPDATE whole lawnmower", v == "points=format=lawnmower,label=P,x=60,y=-110,width=140,height=90,lane_width=15,rows=north-south,degs=30", v)
    v = mon.wait("SURVEY_UPDATE", lambda s: str(s) == "speed=1.2", 5, ws=ws); check("02 plugin Send -> SURVEY_UPDATE speed=1.2", v == "speed=1.2", v)
    v = mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING" or s == "INACTIVE", 8, ws=ws); check("02 plugin start posts -> AUTONOMY_MODE=SURVEY (vehicle still INACTIVE)", v == "INACTIVE", v)
    ws.button("DEPLOY")
    v = mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 8, ws=ws); check("02 DEPLOY -> SURVEYING the plugin's survey", v == "ACTIVE:SURVEYING", v)
    time.sleep(3)
    geo = state(web)["geo"]
    check("02 plugin outline cleared on Send", not [g for g in geo if g["label"] == "survey_outline"], [g["label"] for g in geo])
    lanes = [g for g in geo if g["kind"] == "seglist" and "survey" in g["label"]]
    pts = [MIT.to_xy(la, lo) for g in lanes for la, lo in g["geom"]["pts"]]
    check("02 helm lanes lie inside the plugin's outline", lanes and poly and all(inside(poly, x, y, 1.0) for x, y in pts), lanes and f"{len(pts)} pts, label {lanes[0]['label']}")
    ops = [e for e in state(web)["oplog"] if str(e.get("type", "")).startswith("plugin:")]
    check("02 plugin posts are in the operator log", len(ops) >= 3, ops[-1] if ops else None)
    ws.button("ALLSTOP"); mon.wait("MODE", lambda s: s == "INACTIVE", 8, ws=ws)

def test_02_clicks(ws, mon, web):
    ctxs = {c["name"]: c.get("input") for c in (ws.snap or {}).get("contexts", [])}
    check("02 context input follows its macro", ctxs.get("survey_polygon") == "polygon" and ctxs.get("transit_line") == "seglist"
          and ctxs.get("mark_zone") == "circle" and ctxs.get("goto") == "point", ctxs)
    ws.button("DEPLOY")
    corners = [(-60, -60), (40, -60), (40, -140), (-60, -140)]
    pts = [list(ll(MIT, x, y)) for x, y in corners]
    ws.send({"type": "click", "context": "survey_polygon", "button": "right", "lat": pts[0][0], "lon": pts[0][1], "geometry": {"pts": pts}})
    v = mon.wait("SURVEY_UPDATE", lambda s: str(s).startswith("points=pts={"), 5, ws=ws)
    check("02 $[POLYGON] -> SURVEY_UPDATE points=pts={...}", v == "points=pts={-60,-60:40,-60:40,-140:-60,-140}", v)
    v = mon.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 8, ws=ws); check("02 drawn polygon -> SURVEYING", v == "ACTIVE:SURVEYING", v)
    time.sleep(3)
    lanes = [g for g in state(web)["geo"] if g["kind"] == "seglist" and "survey" in g["label"]]
    got = [tuple(round(c) for c in MIT.to_xy(la, lo)) for la, lo in (lanes[0]["geom"]["pts"] if lanes else [])]
    check("02 helm takes the drawn polygon as its waypoints", got[:4] == corners, got)
    line = [list(ll(MIT, x, y)) for x, y in ((0, -50), (50, -100))]
    ws.send({"type": "click", "context": "transit_line", "button": "right", "lat": line[0][0], "lon": line[0][1], "geometry": {"pts": line}})
    v = mon.wait("WAYPOINT_UPDATE", lambda s: "pts={" in str(s), 5, ws=ws)
    check("02 $[SEGLIST] -> WAYPOINT_UPDATE points=pts={...}", v == "points=pts={0,-50:50,-100}", v)
    v = mon.wait("MODE", lambda s: s == "ACTIVE:GOTO", 8, ws=ws); check("02 drawn line -> GOTO", v == "ACTIVE:GOTO", v)
    c = ll(MIT, 10, -20)
    ws.send({"type": "click", "context": "mark_zone", "button": "right", "lat": c[0], "lon": c[1], "geometry": {"pts": [list(c)], "radius": 15.04}})
    time.sleep(1.5)
    zones = [g for g in state(web)["geo"] if str(g.get("label", "")).startswith("zone_")]
    check("02 $[RADIUS] -> VIEW_CIRCLE radius=15", zones and "radius=15" in zones[-1]["spec"] and "x=10" in zones[-1]["spec"], zones and zones[-1]["spec"])
    ws.button("STN_RCLK"); time.sleep(1)
    refused = [e for e in state(web)["oplog"] if not e["accepted"] and "no right click yet" in e.get("reason", "")]
    check("02 $[RCLICK_*] button refused before any right click", refused, state(web)["oplog"][-1])
    lat, lon = ll(MIT, -20, -40)
    ws.send({"type": "pointer", "kind": "click", "point": {"lat": lat, "lon": lon, "button": "right", "canvas_left_pct": 25, "canvas_top_pct": 60, "zoom": 17}})
    ws.button("STN_RCLK")
    v = mon.wait("STATION_UPDATE", lambda s: "station_pt=-20" in str(s), 5, ws=ws)
    check("02 STN_RCLK -> station at the last right click", v == "station_pt=-20,-40", v)
    v = mon.wait("MODE", lambda s: s == "ACTIVE:STATION-KEEPING", 8, ws=ws); check("02 STN_RCLK -> STATION-KEEPING", v == "ACTIVE:STATION-KEEPING", v)
    panels = (ws.hello or {}).get("dash_panels", {})
    pid = next((k for k, p in panels.items() if p.get("plugin") == "lawnmower_survey"), None)
    check("02 plugin offers the center capture", pid and panels[pid].get("captures") == ["center"], pid and panels[pid].get("captures"))
    if pid:
        lat, lon = ll(MIT, 75.4, -125.2)
        ws.send({"type": "dash_plugin", "id": pid, "action": "capture", "name": "center", "point": {"lat": lat, "lon": lon, "button": "right"}})
        time.sleep(1.5)
        vals = state(web)["dash_state"][pid]["values"]
        check("02 plugin 'set center' fills x, y from the click", vals["x"] == 75 and vals["y"] == -125, vals)
    ws.button("ALLSTOP"); mon.wait("MODE", lambda s: s == "INACTIVE", 8, ws=ws)

# ------------------------------------------------------------------ 03
def test_03():
    d = f"{SAND}/03_c2_shoreside"; web = 8841; vp, vs, sp, ss = 9401, 9601, 9403, 9603
    require_free(vp, vs, sp, ss, web)
    subprocess.run(["./launch_vehicle.sh", "-j", "--auto", "--vname=abe", "--vtype=kayak", "--vlen=4", "--color=yellow", f"--mport={vp}", f"--pshare={vs}", f"--shore_pshare={ss}",
                    "--start_pos=x=0,y=-20,heading=180,speed=0", "--return_pt=0,-20", "--loiter=80,-120", "10"], cwd=d, env=ENV, check=True)
    subprocess.run(["./launch_shoreside.sh", "-j", "--auto", f"--mport={sp}", f"--pshare={ss}", "--vnames=abe", f"--web={web}", "--password=test", "10"], cwd=d, env=ENV, check=True)
    pv = start(d, "targ_abe.moos"); time.sleep(1.5); ps = start(d, "targ_shoreside.moos")
    try:
        cfg = wait_http(f"http://127.0.0.1:{web}/api/config")
        check("03 uMOOS_C2 up", cfg is not None)
        mv = Mon(vp, ["MODE", "SURVEY_UPDATE", "LOITER_UPDATE", "RETURN_UPDATE", "NAV_SPEED"])
        ms = Mon(sp, ["SURVEY_UPDATE_ALL", "LOITER_UPDATE_ALL", "RETURN_UPDATE_ABE", "NODE_REPORT", "DEPLOY_ALL", "HEARTBEAT", "RANGE_NOTE"])
        ws = WS(f"ws://127.0.0.1:{web}/ws?label=sandbox")
        t0 = time.time()
        while time.time() - t0 < 40 and not state(web)["vehicles"]: time.sleep(0.5)
        check("03 abe reaches shoreside via pShare", [v["name"] for v in state(web)["vehicles"]] == ["abe"], f"{time.time()-t0:.0f}s")
        # node discovery at warp 10 with nothing selected: the bug Ray hit (abe in uMAC, not in the node list)
        t0 = time.time(); procs = []
        while time.time() - t0 < 20:
            tree = state(web).get("appcast_tree") or {}
            procs = [p["proc"] for p in (tree.get("procs") or {}).get("abe", [])]
            if "pHelmIvP" in procs and "uSimMarineV22" in procs: break
            ws.drain(); time.sleep(1)
        nodes = [n["node"] for n in (state(web).get("appcast_tree") or {}).get("nodes", [])]
        check("03 abe in the node list with its apps, nothing selected, warp 10", "abe" in nodes and "pHelmIvP" in procs and "uSimMarineV22" in procs, (nodes, procs))
        lat, lon = ll(MIT, 100, -150); ws.click("survey_center", lat, lon)
        v = ms.wait("SURVEY_UPDATE_ALL", lambda s: "lawnmower" in str(s), 5, ws=ws); check("03 click -> SURVEY_UPDATE_ALL merged onto base", v and "x=100" in v and "lane_width=30" in v, v)
        v = mv.wait("SURVEY_UPDATE", lambda s: "lawnmower" in str(s), 8, ws=ws); check("03 bridged to SURVEY_UPDATE on abe", v and "x=100" in v, v)
        ws.button("DEPLOY")
        v = mv.wait("MODE", lambda s: s == "ACTIVE:SURVEYING", 10, ws=ws); check("03 DEPLOY_ALL -> abe SURVEYING", v == "ACTIVE:SURVEYING", v)
        v = mv.wait("NAV_SPEED", lambda s: float(s) > 0.5, 20, ws=ws); check("03 abe moving", v and float(v) > 0.5, v)
        t0 = time.time()
        while time.time() - t0 < 10 and not (state(web)["scope"].get("NODE_REPORT[active].SPD") or {}).get("value"): ws.drain(); time.sleep(0.5)
        sv = (state(web)["scope"].get("NODE_REPORT[active].SPD") or {}).get("value")
        check("03 speed slider tracks NODE_REPORT[active].SPD", sv is not None and float(sv) > 0.3, sv)
        lat, lon = ll(MIT, 20, -60); ws.click("return_point", lat, lon)
        v = mv.wait("RETURN_UPDATE", lambda s: "point=" in str(s), 8, ws=ws); check("03 return_point bridged", v and "point=20" in v, v)
        time.sleep(3); check("03 return point does NOT trigger return", mv.get("MODE") == "ACTIVE:SURVEYING", mv.get("MODE"))
        ws.button("RETURN"); v = mv.wait("MODE", lambda s: s == "ACTIVE:RETURNING", 10, ws=ws); check("03 RETURN_ALL -> RETURNING", v == "ACTIVE:RETURNING", v)
        ws.send({"type": "cmd", "label": "LOITER", "receiver": "abe"})
        v = mv.wait("MODE", lambda s: s == "ACTIVE:LOITERING", 10, ws=ws); check("03 commander LOITER -> abe LOITERING", v == "ACTIVE:LOITERING", v)
        ws.send({"type": "action", "var": "BLOCK_HEARTBEAT", "value": "true"}); time.sleep(0.5); ws.drain()
        ws.send({"type": "action", "var": "BLOCK_HEARTBEAT", "value": "false"})
        v = ms.wait("HEARTBEAT", lambda s: True, 8, ws=ws); check("03 beat_flag HEARTBEAT posted", v is not None, v)
        # dash on the shoreside: _ALL for the shared survey, $[UP_VNAME] for the active vehicle
        dash = {w["label"]: w for w in (ws.hello.get("config", {}).get("dash") or [])}
        check("03 dash controls in hello", {"Lane spacing", "Speed (survey, goto, loiter)", "ALL STOP"} <= set(dash), sorted(dash))
        ws.send({"type": "set_active", "vname": "abe"}); time.sleep(0.5)
        ws.send({"type": "dash", "id": dash["Speed (survey, goto, loiter)"]["id"], "value": 1.2})
        v = ms.wait("SURVEY_UPDATE_ALL", lambda s: str(s) == "speed=1.2", 5, ws=ws); check("03 dash slider -> SURVEY_UPDATE_ALL", v == "speed=1.2", v)
        v = ms.wait("LOITER_UPDATE_ALL", lambda s: str(s) == "speed=1.2", 3, ws=ws); check("03 same slider -> LOITER_UPDATE_ALL", v == "speed=1.2", v)
        v = mv.wait("SURVEY_UPDATE", lambda s: str(s) == "speed=1.2", 8, ws=ws); check("03 dash slider bridged to abe", v == "speed=1.2", v)
        ws.send({"type": "dash", "id": dash["Lane spacing"]["id"], "value": 22})
        v = mv.wait("SURVEY_UPDATE", lambda s: "lane_width=22" in str(s), 8, ws=ws); check("03 dash merge bridged whole: x=100 kept, lane_width=22", v and "x=100" in v and "format=lawnmower" in v, v)
        ws.send({"type": "dash", "id": dash["Manual heading (active vehicle)"]["id"], "value": 95})
        v = ms.wait("HEARTBEAT", lambda s: True, 1, ws=ws)
        v = mv.wait("MODE", lambda s: True, 1, ws=ws)
        sc = state(web)["scope"]
        check("03 tracked SURVEY_UPDATE_ALL in scope", "SURVEY_UPDATE_ALL" in sc and sc["SURVEY_UPDATE_ALL"]["value"], str(sc.get("SURVEY_UPDATE_ALL", {}).get("value"))[:60])
        lat, lon = ll(MIT, 30, -70); ws.click("range_to_active", lat, lon)
        v = ms.wait("RANGE_NOTE", lambda s: "brg=" in str(s), 5, ws=ws); check("03 legacy right_context with BRG/DIST macros", v and "dist=" in v and "brg=" in v, v)
        ws.send({"type": "select", "pane": "appcast", "node": "abe", "proc": "pHelmIvP", "mode": "events"}); time.sleep(6)
        tree = state(web).get("appcast_tree") or {}
        procs = [p["proc"] for p in (tree.get("procs") or {}).get("abe", [])]
        check("03 abe appcasts reach shoreside", "pHelmIvP" in procs, procs)
        ws.close(); mv.stop(); ms.stop()
    finally:
        stop(ps, pv, ports=(vp, sp, vs, ss, web))

# ------------------------------------------------------------------ 01
def test_01():
    d = f"{SAND}/01_alpha_swap"; web = 8842
    require_free(9000, web)
    subprocess.run(["./launch.sh", "-j", "4", f"--web={web}", "--password=test"], cwd=d, env=ENV, check=True)
    p = start(d, "targ_alpha.moos")
    try:
        cfg = wait_http(f"http://127.0.0.1:{web}/api/config")
        check("01 uMOOS_C2 up", cfg is not None)
        c = cfg.get("config", {})
        check("01 stock block parsed: 4 buttons, context return", len(c.get("buttons", [])) == 4 and any(x["name"] == "return" for x in c.get("contexts", [])), (len(c.get("buttons", [])), [x["name"] for x in c.get("contexts", [])]))
        check("01 superseded GUI keys reported", len(c.get("warnings", [])) >= 10, len(c.get("warnings", [])))
        mon = Mon(9000, ["DEPLOY", "RETURN", "NAV_SPEED", "WPT_UPDATE"])
        ws = WS(f"ws://127.0.0.1:{web}/ws?label=sandbox")
        t0 = time.time()
        while time.time() - t0 < 20 and not state(web)["vehicles"]: time.sleep(0.5)
        check("01 vehicle alpha visible", [v["name"] for v in state(web)["vehicles"]] == ["alpha"])
        img = [i["name"] for i in cfg.get("images", [])]
        check("01 tiff_file kept off the map (show_images is off)", img == [], img)
        ws.button("DEPLOY"); v = mon.wait("DEPLOY", lambda s: str(s) == "true", 5, ws=ws); check("01 DEPLOY button", v == "true", v)
        v = mon.wait("NAV_SPEED", lambda s: float(s) > 0.5, 20, ws=ws); check("01 alpha moving", v and float(v) > 0.5, v)
        ws.button("SLOWER"); v = mon.wait("WPT_UPDATE", lambda s: "speed=1.5" in str(s), 5, ws=ws); check("01 SLOWER button -> WPT_UPDATE", v == "speed=1.5", v)
        g = LocalFrame(43.825300, -70.330400); lat, lon = ll(g, 50, -80); ws.click("return", lat, lon)
        v = mon.wait("RETURN", lambda s: str(s) == "false", 5, ws=ws); check("01 stock right_context[return] posts", v == "false", v)
        ws.close(); mon.stop()
    finally:
        stop(p, ports=(9000, web))

ALL = {"02": test_02, "03": test_03, "01": test_01}
want = [a for a in sys.argv[1:] if a in ALL] or ["02", "03", "01"]
for name in want:
    t = ALL[name]
    try: t()
    except Exception as e: check(f"{t.__name__} crashed", False, repr(e))
    time.sleep(3)
print("\n%d/%d passed" % (sum(1 for r in RESULTS if r[1]), len(RESULTS)))
