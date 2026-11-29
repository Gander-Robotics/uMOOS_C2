# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Capture screenshots and a short video of uMOOS_C2 against a synthetic scene.

    python tools/demo_capture.py [--out DIR] [--no-video] [--lan-ip IP]

Starts a private MOOSDB and uMOOS_C2 on free ports, feeds four vehicles and
the VIEW_* vocabulary from a thread at the MIT Sailing Pavilion datum, and
drives the page with Playwright on the installed Google Chrome (headless).
Output: numbered PNGs, a contact sheet, and demo.mp4 (needs ffmpeg).

Requires the playwright package in the same interpreter, Google Chrome,
and network access for basemap tiles that are not yet in the tile cache.
The observer shots connect through the LAN address so the role logic is
exercised for real; they are skipped when no LAN address is found.
"""

import argparse
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
sys.path.insert(0, APP_DIR)

from pymoos2.core.MOOSCommClient import MOOSCommClient  # noqa: E402
from pymoos2.geodesy import LocalFrame  # noqa: E402

LAT0, LON0 = 42.358456, -71.087589
GEO = LocalFrame(LAT0, LON0)

LANES = [(-150, -70), (-30, -70), (-30, -105), (-150, -105), (-150, -140), (-30, -140), (-30, -175), (-150, -175)]


def ll(x, y):
    return GEO.to_latlon(x, y)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def find_moosdb():
    p = shutil.which("MOOSDB")
    if p:
        return p
    cand = os.path.normpath(os.path.join(APP_DIR, "..", "..", "..", "moos-ivp", "bin", "MOOSDB"))
    if os.path.isfile(cand):
        return cand
    sys.exit("MOOSDB not found on PATH")


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


MISSION = """ServerHost = localhost
ServerPort = {db}
Community  = shoreside
LatOrigin  = {lat}
LongOrigin = {lon}
MOOSTimeWarp = 1

ProcessConfig = uMOOS_C2
{{
  AppTick   = 10
  CommsTick = 20
  web_bind  = 0.0.0.0
  web_port  = {web}
  operator_password = takecontrol!
  local_operator = loopback      // demo only: lets the LAN address play the role of another device

  basemap = esri_sat
  basemap = osm
  start_zoom = 16

  vehicles_name_mode  = names+depth
  stale_report_thresh = 8
  stale_remove_thresh = 900
  trails_length       = 400
  appcast_viewable    = true

  scope = DEPLOY_ALL
  scope = NODE_BROKER_PING
  scope = PSHARE_INPUT_SUMMARY

  watch_cluster = key=mission, vars=DEPLOY:RETURN:STATION:MODE

  action = STATION_ALL = true
  action = STATION_ALL = false
  action = COMMS_POLICY_ALL = lean

  right_context[return_point] = RETURN_$[UP_VNAME_CLOSEST] = true
  right_context[return_point] = RETURN_UPDATES_$[UP_VNAME_CLOSEST] = points=$[XPOS],$[YPOS]
  right_context[station]      = STATION_$[UP_VNAME_CLOSEST] = true

  context = name=goto, post={{WPT_UPDATE_$(UP_VNAME_CLOSEST)=points=$(XPOS),$(YPOS)}}
  context = name=survey, post={{SURVEY_UPDATE_$(UP_VNAME_CLOSEST)=points=$(POLYGON)}}
  context = name=transit, post={{TRANSIT_UPDATES_$(UP_VNAME_CLOSEST)=points=$(SEGLIST)}}
  context = name=exclusion, post={{AVD_ZONE_ALL=x=$(XPOS),y=$(YPOS),radius=$(RADIUS)}}

  button_1 = DEPLOY # DEPLOY_ALL=true # color=light_green
  button_1 = MOOS_MANUAL_OVERRIDE_ALL=false
  button_2 = RETURN # RETURN_ALL=true
  button_3 = STATION:T # STATION_ALL=true
  button_4 = STATION:F # STATION_ALL=false
  button_5 = ALL_STOP # DEPLOY_ALL=false # color=red

  cmd = label=DEPLOY,  var=DEPLOY, sval=true, receivers=all:abe:ben:cal
  cmd = label=DEPLOY,  var=MOOS_MANUAL_OVERRIDE, sval=false, receivers=all:abe:ben:cal
  cmd = label=RETURN,  var=RETURN, sval=true, receivers=all:abe:ben:cal
  cmd = label=STATION, var=STATION_KEEP, sval=true, receivers=all:abe:ben:cal
  cmd = label=LOITER,  var=LOITER, sval=true, receivers=all:abe

  dash = type=slider, label=Survey speed, var=SURVEY_UPDATE_$[UP_VNAME], val=speed=$[VAL], source=NAV_SPEED, min=0.5, max=3, step=0.1, init=2, units=m/s
  dash = type=dial, label=Heading, var=HEADING_CMD_$[UP_VNAME], source=NAV_HEADING, min=0, max=360, step=1, wrap=true, init=45, units=deg
  dash = type=number, label=Lane width, var=SURVEY_UPDATE_$[UP_VNAME], val=lane_width=$[VAL], min=5, max=60, step=5, init=20, units=m
  dash = type=toggle, label=Loiter clockwise, var=LOITER_UPDATE_$[UP_VNAME], val=clockwise=$[VAL]
  dash = type=select, label=Mission, var=MISSION_$[UP_VNAME], options=survey:loiter:return
  dash = type=button, label=ALL STOP, var=DEPLOY_ALL, val=false

  graph = title=abe speed, vars=NAV_SPEED:DESIRED_SPEED, ylim=0:3, window=120, units=m/s, labels=nav:desired
  graph = title=abe heading, vars=NAV_HEADING:DESIRED_HEADING, ylim=0:360, window=120, units=deg, labels=nav:desired
  graph = type=ss, title=abe track, x=NAV_X, y=NAV_Y, equal=true, window=600
  history_file = off
}}
"""


def appcast(node, proc, it, lines, events=(), warnings=(), cfg_warnings=()):
    s = f"proc={proc}!@#iter={it}!@#node={node}!@#messages=" + "!@".join(lines)
    s += f"!@#events_total={len(events)}!@#events=" + "!@".join(events)
    s += f"!@#run_warning_total={len(warnings)}!@#run_warnings=" + "!@".join(f"1:{w}" for w in warnings)
    if cfg_warnings:
        s += f"!@#config_warning_total={len(cfg_warnings)}!@#config_warnings=" + "!@".join(cfg_warnings)
    return s


def along(path, dist):
    """Point and compass heading `dist` meters along a polyline (wraps)."""
    segs = []
    total = 0.0
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        segs.append((x0, y0, x1, y1, d))
        total += d
    dist %= total
    nxt = 1
    for x0, y0, x1, y1, d in segs:
        if dist <= d:
            f = dist / d
            hdg = (90 - math.degrees(math.atan2(y1 - y0, x1 - x0))) % 360
            return x0 + f * (x1 - x0), y0 + f * (y1 - y0), hdg, nxt
        dist -= d
        nxt += 1
    x, y = path[-1]
    return x, y, 0.0, len(path) - 1


class Scene(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port = port
        self.stop_evt = threading.Event()
        self.pos = {}
        self.hdg = {}
        self.t0 = time.time()
        self.c = None

    def run(self):
        c = MOOSCommClient("localhost", self.port, "pDemoScene", comm_tick=20)
        c.start()
        c.wait_until_connected(10)
        self.c = c
        self.statics()
        self.appcasts(1)
        i = 0
        while not self.stop_evt.is_set():
            self.vehicles(time.time() - self.t0)
            if i % 12 == 0:
                self.pulses()
            if i % 10 == 5:
                self.appcasts(1 + i // 10)
            if i % 40 == 20:
                self.statics()
            i += 1
            self.stop_evt.wait(0.5)
        c.stop()

    def report(self, name, vtype, x, y, hdg, spd, dep=None, length=None, mode="", color=None):
        lat, lon = ll(x, y)
        s = (f"NAME={name},TYPE={vtype},TIME={time.time():.2f},X={x:.2f},Y={y:.2f},LAT={lat:.8f},LON={lon:.8f},"
             f"SPD={spd:.2f},HDG={hdg:.1f}")
        if dep is not None:
            s += f",DEPTH={dep:.2f}"
        if length:
            s += f",LENGTH={length}"
        if mode:
            s += f",MODE={mode}"
        if color:
            s += f",COLOR={color}"
        s += ",ALLSTOP=clear"
        self.c.notify("NODE_REPORT", s)
        if name == "abe":
            self.c.notify("NAV_SPEED", spd + 0.08 * math.sin(time.time() / 3))
            self.c.notify("NAV_HEADING", hdg)
            self.c.notify("NAV_X", x)
            self.c.notify("NAV_Y", y)
            self.c.notify("DESIRED_SPEED", spd)
            self.c.notify("DESIRED_HEADING", (hdg + 12) % 360)
        self.pos[name] = (x, y)
        self.hdg[name] = hdg

    def vehicles(self, t):
        th = 2.2 + (1.5 / 45.0) * t
        x, y = 120 + 45 * math.cos(th), -120 + 45 * math.sin(th)
        hdg = (90 - math.degrees(math.atan2(math.cos(th), -math.sin(th)))) % 360
        self.report("abe", "uuv", x, y, hdg, 1.5, dep=2.5 + 0.3 * math.sin(t / 7), length=2.0, mode="MODE@ACTIVE:LOITERING")

        bx, by, bh, nxt = along(LANES, 70 + 1.6 * t)
        self.report("ben", "heron", bx, by, bh, 1.6, length=4.0, mode="MODE@ACTIVE:SURVEYING", color="dodger_blue")
        nx, ny = LANES[min(nxt, len(LANES) - 1)]
        self.c.notify("VIEW_POINT", f"x={nx},y={ny},label=ben_next,vertex_color=red,vertex_size=5")

        cx, cy = 230 + 1.5 * math.sin(t / 9), -60 + 1.5 * math.cos(t / 11)
        ch = (182 + 6 * math.sin(t / 8)) % 360
        self.report("cal", "ship", cx, cy, ch, 0.1, length=12.0, mode="MODE@ACTIVE:STATION-KEEPING")
        self.c.notify("VIEW_VECTOR", f"x={cx:.1f},y={cy:.1f},ang={ch:.1f},mag=25,label=cal_hdg,edge_color=white,vertex_color=white")

        if t < 4:
            self.report("dan", "kayak", -60, -40, 300, 0.0, length=3.0, mode="MODE@INACTIVE")

    def statics(self):
        n = self.c.notify
        n("VIEW_POLYGON", "format=radial,x=120,y=-120,radius=45,pts=12,snap=1,label=abe_loiter,"
                          "edge_color=yellow,vertex_color=yellow,vertex_size=2,edge_size=1")
        n("VIEW_SEGLIST", "pts={" + ":".join(f"{x},{y}" for x, y in LANES) + "},label=ben_survey,"
                          "edge_color=white,vertex_color=dodger_blue,vertex_size=3")
        n("VIEW_MARKER", "x=0,y=0,type=gateway,width=5,label=datum")
        n("VIEW_MARKER", "x=-20,y=-30,type=diamond,width=5,color=orange,label=return_pt")
        n("VIEW_CIRCLE", "x=230,y=-60,radius=30,label=cal_zone,edge_color=aqua,fill_color=aqua,fill_transparency=0.12")
        n("VIEW_WEDGE", "x=230,y=-60,rad_low=12,rad_hgh=70,ang_low=140,ang_hgh=220,label=cal_sector,"
                        "edge_color=red,fill_color=red,fill_transparency=0.15")
        n("VIEW_TEXTBOX", 'x=-90,y=-212,msg="survey A: 4 lanes, 35 m spacing",fsize=12,mcolor=white,label=survey_note')
        n("DEPLOY_ALL", "true")
        n("PSHARE_INPUT_SUMMARY", "shoreside:localhost:9300")

    def pulses(self):
        n = self.c.notify
        x, y = self.pos.get("abe", (120, -75))
        bx, by = self.pos.get("ben", (-100, -70))
        n("VIEW_RANGE_PULSE", f"x={x:.1f},y={y:.1f},radius=60,duration=5,label=abe_ping,"
                              "edge_color=green,fill_color=green,fill_transparency=0.2")
        n("VIEW_COMMS_PULSE", f"sx={x:.1f},sy={y:.1f},tx={bx:.1f},ty={by:.1f},beam_width=14,duration=4,"
                              "label=abe2ben,fill_color=orange")
        n("NODE_BROKER_PING", f"community=abe,hostip=192.168.1.21,port_db=9001,pshare_iroutes=192.168.1.21:9201,"
                              f"timewarp=1,time={time.time():.2f}")

    def appcasts(self, it):
        t = time.time() - self.t0 + 60.0
        n = self.c.notify
        ah = self.hdg.get("abe", 0.0)
        n("APPCAST", appcast("abe", "pHelmIvP", it, [
            "Helm Summary", "  Mode:       ACTIVE:LOITERING", f"  Decision:   speed=1.50, heading={ah:.1f}, depth=2.50",
            "  Active:     loiter_abe, const_depth, avd_contacts", "  Idle:       waypt_return, station_keep",
            "  Completed:  waypt_survey", "", "Flags", "  DEPLOY=true   RETURN=false   STATION=false", "",
            "Behavior-Set Summary", "  Name         Pri  Pwt   Pcs    Cpu  Upd", "  -----------  ---  ---  ----   ----  ---",
            "  loiter_abe   100  1.0  1024   0.3  2/2", "  const_depth  100  1.0   101   0.1  0/0",
            "  avd_contacts 100  1.0     0   0.0  0/0"],
            events=[f"[{t - 20:.2f}]: Mode changed to ACTIVE:LOITERING", f"[{t - 9:.2f}]: loiter_abe: acquired loiter polygon"]))
        n("APPCAST", appcast("abe", "pNodeReporter", it, ["Node Report Summary", "  Platform:  abe (uuv)",
            f"  Reports:   {it * 20}", "  Interval:  0.50 s", "  Sources:   NAV_X/Y/HEADING/SPEED/DEPTH"]))
        n("APPCAST", appcast("abe", "uSimMarine", it, ["Simulator State", "  Thrust: 60.0   Rudder: -12.0   Elevator: 0.5",
            "  Drift:  0.00 @ 0.0", "  Buoyancy rate: 0.025"]))
        n("APPCAST", appcast("abe", "pMarinePID", it, ["PID Summary", "  heading: kp=0.40 kd=0.10 ki=0.00",
            "  speed:   kp=1.00 kd=0.00 ki=0.00", "  depth:   kp=0.50 kd=0.10 ki=0.00"]))
        n("APPCAST", appcast("ben", "pHelmIvP", it, ["Helm Summary", "  Mode:       ACTIVE:SURVEYING",
            "  Decision:   speed=1.60, heading=90.0", "  Active:     survey_lanes, avd_contacts", "  Idle:       waypt_return",
            "", "Flags", "  DEPLOY=true   RETURN=false   STATION=false"],
            events=[f"[{t - 15:.2f}]: survey_lanes: next vertex"]))
        n("APPCAST", appcast("ben", "pNodeReporter", it, ["Node Report Summary", "  Platform:  ben (heron)", f"  Reports:   {it * 20}"]))
        n("APPCAST", appcast("ben", "uSimMarine", it, ["Simulator State", "  Thrust: 45.0   Rudder: 0.0"]))
        n("APPCAST", appcast("cal", "pHelmIvP", it, ["Helm Summary", "  Mode:       ACTIVE:STATION-KEEPING",
            "  Decision:   speed=0.10, heading=182.0", "  Active:     station_keep"],
            warnings=["station_keep: outside_radius exceeded once"]))
        n("APPCAST", appcast("shoreside", "pShare", it, ["Input routes", "  localhost:9300  (udp)", "Output routes",
            f"  NODE_REPORT_LOCAL -> 192.168.1.21:9201  ({it * 31} msgs)"]))
        n("APPCAST", appcast("shoreside", "uFldShoreBroker", it, ["Bridges", "  abe  192.168.1.21:9201  DEPLOY RETURN STATION",
            "  ben  192.168.1.22:9201  DEPLOY RETURN STATION", "  cal  192.168.1.23:9201  DEPLOY RETURN STATION"]))
        n("APPCAST", appcast("shoreside", "uFldNodeComms", it, ["Node Comms", "  Range: 500 m   Policy: open",
            f"  Messages relayed: {it * 4}"], cfg_warnings=["Unhandled config line: min_rcv_interval=0"]))


# ------------------------------------------------------------------ browser

READY_JS = "() => window.umc2 && umc2.store.ready && umc2.store.vehicles.size >= 3"
TILES_JS = """() => {
  const t = [...document.querySelectorAll('img.leaflet-tile')];
  const im = [...document.querySelectorAll('img.leaflet-image-layer')];
  return t.length > 0 && t.every(i => i.classList.contains('leaflet-tile-loaded')) && im.every(i => i.complete);
}"""
POINT_JS = """([lat, lon]) => {
  const m = umc2.store.mapView.map; const p = m.latLngToContainerPoint([lat, lon]);
  const r = m.getContainer().getBoundingClientRect(); return [r.left + p.x, r.top + p.y];
}"""
VEH_JS = """(name) => {
  const v = umc2.store.vehicles.get(name); if (!v) return null;
  const m = umc2.store.mapView.map; const p = m.latLngToContainerPoint([v.lat, v.lon]);
  const r = m.getContainer().getBoundingClientRect(); return [r.left + p.x, r.top + p.y];
}"""


def xy_point(page, x, y):
    lat, lon = ll(x, y)
    return page.evaluate(POINT_JS, [lat, lon])


def settle(page, ms=700):
    page.wait_for_function(TILES_JS, timeout=90000)
    page.wait_for_timeout(ms)


def open_page(ctx, url):
    page = ctx.new_page()
    page.set_default_timeout(30000)
    page.goto(url)
    page.wait_for_function(READY_JS, timeout=30000)
    page.wait_for_timeout(1500)
    return page


def shot(page, out, name, log):
    path = os.path.join(out, name)
    page.screenshot(path=path)
    log.append(name)


def capture(web_port, out, lan, want_video, log):
    from playwright.sync_api import sync_playwright
    local_url = f"http://127.0.0.1:{web_port}/"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
        page = open_page(ctx, local_url)
        page.click('.umc-view [data-id=all]')
        settle(page, 1500)

        # widen the infocast pane with its drag handle (also proves the resizer works)
        h = page.locator("#split-infocast").bounding_box()
        page.mouse.move(h["x"] + 3, h["y"] + 300); page.mouse.down(); page.mouse.move(h["x"] + 63, h["y"] + 300, steps=8); page.mouse.up()
        settle(page, 600)
        # 01: overview with the infocast on abe/pHelmIvP and a hover tooltip on ben
        page.click('#ic-nodes tr:has-text("abe")')
        page.click('#ic-procs tr:has-text("pHelmIvP")')
        page.wait_for_timeout(800)
        bp = page.evaluate(VEH_JS, "ben")
        if bp:
            page.mouse.move(bp[0], bp[1])
            page.wait_for_timeout(300)
        shot(page, out, "01_overview.png", log)
        page.mouse.move(5, 500)

        # 02: right click on the water pins a point and opens the context popup
        px, py = xy_point(page, 20, -200)
        page.mouse.click(px, py, button="right")
        page.wait_for_timeout(400)
        shot(page, out, "02_context_popup.png", log)

        # 03: a polygon context in progress, 04: the confirm dialog with the exact post
        page.click('#popup .pi:has-text("survey")')
        page.wait_for_timeout(300)
        for vx, vy in [(70, -260), (160, -240), (110, -180)]:
            qx, qy = xy_point(page, vx, vy)
            page.mouse.click(qx, qy)
            page.wait_for_timeout(200)
        mx, my = xy_point(page, 40, -170)
        page.mouse.move(mx, my)
        page.wait_for_timeout(300)
        shot(page, out, "03_draw_polygon.png", log)
        page.keyboard.press("Enter")
        page.wait_for_timeout(400)
        shot(page, out, "04_confirm_post.png", log)
        page.click('#modal-box button:has-text("Post")')
        page.wait_for_timeout(500)

        # 05: click a vehicle -> inspector
        ap = page.evaluate(VEH_JS, "abe")
        page.mouse.click(ap[0], ap[1])
        page.wait_for_timeout(500)
        shot(page, out, "05_inspector.png", log)
        page.mouse.move(700, 850)
        page.keyboard.press("Escape")

        # 06: layers panel with the street basemap
        page.evaluate("() => { const mv = umc2.store.mapView; mv.setBasemap('osm'); for (const n of Object.keys(mv.images)) mv.setImageOpacity(n, 0.35); }")
        page.click("#btn-layers")
        settle(page, 1000)
        shot(page, out, "06_layers_osm.png", log)
        page.evaluate("() => { const mv = umc2.store.mapView; mv.setBasemap('esri_sat'); for (const n of Object.keys(mv.images)) mv.setImageOpacity(n, 1); }")
        page.keyboard.press("Escape")
        settle(page, 300)

        # 07/08: observers over the LAN address: desktop and phone
        if lan:
            lan_url = f"http://{lan}:{web_port}/"
            try:
                octx = browser.new_context(viewport={"width": 1600, "height": 1000})
                opage = open_page(octx, lan_url)
                opage.click('.umc-view [data-id=all]')
                settle(opage, 1200)
                ox, oy = xy_point(opage, 20, -200)
                opage.mouse.click(ox, oy, button="right")
                opage.wait_for_timeout(400)
                shot(opage, out, "07_observer_readonly.png", log)
                lat, lon = ll(20, -200)
                opage.evaluate("([lat, lon]) => umc2.net.send({type: 'click', context: 'station', button: 'right', lat, lon})", [lat, lon])
                opage.wait_for_timeout(600)
                octx.close()
                phone = p.devices["iPhone 13"]
                pctx = browser.new_context(**phone)
                ppage = open_page(pctx, lan_url)
                ppage.evaluate("() => umc2.store.mapView.map.setView([42.3573, -71.0868], 16.3)")
                settle(ppage, 1200)
                shot(ppage, out, "08_phone_observer.png", log)
                # unlock with the configured password
                ppage.click("#role-badge")
                ppage.fill("#modal-box input[type=password]", "takecontrol!")
                shot(ppage, out, "09_phone_unlock.png", log)
                ppage.click('#modal-box button:has-text("Unlock")')
                ppage.wait_for_function("() => umc2.store.role === 'operator'", timeout=10000)
                ppage.wait_for_timeout(500)
                # long press on the water: the touch equivalent of a right click
                lx, ly = xy_point(ppage, 60, -230)
                cdp = pctx.new_cdp_session(ppage)
                cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": lx, "y": ly}]})
                ppage.wait_for_timeout(800)
                cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                ppage.wait_for_timeout(400)
                shot(ppage, out, "10_phone_longpress.png", log)
                ppage.keyboard.press("Escape")
                ppage.click("#btn-menu")
                ppage.wait_for_timeout(300)
                shot(ppage, out, "11_phone_controls.png", log)
                # 18: phone in the light palette with the dash open
                ppage.click("#btn-theme")
                ppage.wait_for_timeout(300)
                ppage.click("#btn-menu")
                ppage.click("#btn-dash")
                ppage.wait_for_timeout(600)
                shot(ppage, out, "18_light_phone.png", log)
                pctx.close()
            except Exception as e:  # keep going; the operator shots are the core
                log.append(f"observer shots skipped: {e}")

        # 12/13: dash panel, control and status pages
        ap = page.evaluate(VEH_JS, "abe")
        page.mouse.click(ap[0], ap[1])
        page.keyboard.press("Escape")
        page.click("#btn-dash")
        page.wait_for_timeout(600)
        shot(page, out, "12_dash_control.png", log)
        page.click('.dash-tabs button:has-text("Status")')
        page.wait_for_timeout(600)
        shot(page, out, "13_dash_status.png", log)
        page.keyboard.press("Escape")

        # 19: uGraphViz with the three graphs filling in
        page.click("#btn-graphviz")
        page.wait_for_timeout(2500)
        shot(page, out, "19_graphviz.png", log)
        page.keyboard.press("Escape")

        # 17: the light palette for daylight, with the popup open
        page.keyboard.press("l")
        page.wait_for_timeout(500)
        px, py = xy_point(page, 20, -200)
        page.mouse.click(px, py, button="right")
        page.wait_for_timeout(400)
        shot(page, out, "17_light_desktop.png", log)
        page.keyboard.press("Escape")
        page.keyboard.press("l")
        page.wait_for_timeout(300)

        # 14: operator log with clients and the accepted / rejected posts
        page.click("#btn-oplog")
        page.wait_for_timeout(500)
        shot(page, out, "14_operator_log.png", log)
        page.keyboard.press("Escape")

        # 10: commander, 11: help with the operator URL and QR
        page.click("#btn-commander")
        page.wait_for_timeout(300)
        shot(page, out, "15_commander.png", log)
        page.keyboard.press("Escape")
        page.click("#btn-help")
        page.wait_for_timeout(300)
        shot(page, out, "16_help_qr.png", log)
        page.keyboard.press("Escape")
        ctx.close()

        if want_video:
            vdir = os.path.join(out, "_video")
            vctx = browser.new_context(viewport={"width": 1600, "height": 1000}, record_video_dir=vdir,
                                       record_video_size={"width": 1600, "height": 1000})
            vpage = open_page(vctx, local_url)
            vpage.click('.umc-view [data-id=all]')
            settle(vpage, 1500)
            vpage.click('#ic-nodes tr:has-text("abe")')
            vpage.wait_for_timeout(6000)
            vx, vy = xy_point(vpage, 20, -200)
            vpage.mouse.click(vx, vy, button="right")
            vpage.wait_for_timeout(1500)
            vpage.click('#popup .pi:has-text("station")')
            vpage.wait_for_timeout(3000)
            bp = vpage.evaluate(VEH_JS, "ben")
            if bp:
                vpage.mouse.move(bp[0], bp[1], steps=20)
                vpage.wait_for_timeout(2000)
            ap = vpage.evaluate(VEH_JS, "abe")
            vpage.mouse.move(ap[0], ap[1], steps=20)
            vpage.mouse.click(ap[0], ap[1])
            vpage.wait_for_timeout(2500)
            vpage.keyboard.press("Escape")
            vpage.mouse.move(ap[0], ap[1])
            for _ in range(3):
                vpage.mouse.wheel(0, -120)
                vpage.wait_for_timeout(700)
            vpage.wait_for_timeout(2500)
            vpage.mouse.move(900, 600)
            vpage.mouse.down()
            vpage.mouse.move(700, 450, steps=25)
            vpage.mouse.up()
            vpage.wait_for_timeout(4000)
            video = vpage.video
            vctx.close()
            webm = video.path()
            mp4 = os.path.join(out, "demo.mp4")
            if shutil.which("ffmpeg"):
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", webm, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                "-crf", "22", "-movflags", "+faststart", mp4], check=False)
                shutil.rmtree(vdir, ignore_errors=True)
                log.append("demo.mp4")
            else:
                shutil.move(webm, os.path.join(out, "demo.webm"))
                shutil.rmtree(vdir, ignore_errors=True)
                log.append("demo.webm")
        browser.close()


def contact_sheet(out, names):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    captions = {
        "01_overview.png": "Overview: satellite basemap, MIT_SP overlay, 4 vehicles with trails, infocast on abe/pHelmIvP, hover tooltip",
        "02_context_popup.png": "Right click (or Alt+click) pins a point and lists every context plus copy / drop / poke / center",
        "03_draw_polygon.png": "Polygon context: vertices are clicked on the map, Enter or double-click posts",
        "04_confirm_post.png": "confirm=true contexts show the exact variables that will be posted",
        "05_inspector.png": "Click a vehicle: inspector with lat/lon, x/y, mode, report age, make-active / center",
        "06_layers_osm.png": "Layers: basemap switch, tile overlays, per-kind toggles, per-community clear, theme mode",
        "07_observer_readonly.png": "Same page from another device: observer role, contexts shown but disabled",
        "08_phone_observer.png": "Phone: map first, bars folded into the menu, observer until unlocked",
        "09_phone_unlock.png": "Tap the role badge: the operator_password from the config unlocks controls on this device",
        "10_phone_longpress.png": "Unlocked phone: a long press pins the point and opens the context popup",
        "11_phone_controls.png": "Phone menu: mission buttons, actions and panels with touch-sized targets",
        "12_dash_control.png": "uDashFast: slider, heading dial with the tracked value as a needle, stepper, toggle, select, button from dash = lines, one screen",
        "13_dash_status.png": "uDashFast, Status page: gauge and readouts fed by MOOS variables or node-report fields",
        "14_operator_log.png": "Operator log: connected clients and every post with its client, including a rejected observer click",
        "15_commander.png": "Command folio: receivers x labels, shift-click tests without posting",
        "16_help_qr.png": "Help: keys, macros, operator URL and a QR code for other devices",
        "17_light_desktop.png": "Light palette (solarized-light) for daylight; the ◐ button or l flips it per device",
        "18_light_phone.png": "Phone in the light palette with uDashFast open; view bar along the bottom, pinch to zoom",
        "19_graphviz.png": "uGraphViz: speed and heading against mission time with commanded values, and an x/y state-space track; drag to zoom, Live to follow",
    }
    imgs = [(n, Image.open(os.path.join(out, n))) for n in names if n in captions and os.path.exists(os.path.join(out, n))]
    if not imgs:
        return None
    col_w, pad, cap_h = 800, 24, 54
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 15)
    except OSError:
        font = ImageFont.load_default()
    cells = []
    for n, im in imgs:
        scale = col_w / im.width
        cells.append((n, im.resize((col_w, int(im.height * scale)), Image.LANCZOS)))
    cols = 2
    rows = (len(cells) + cols - 1) // cols
    row_h = [0] * rows
    for i, (_, im) in enumerate(cells):
        row_h[i // cols] = max(row_h[i // cols], im.height + cap_h)
    W = cols * col_w + (cols + 1) * pad
    H = sum(row_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (W, H), (14, 16, 20))
    d = ImageDraw.Draw(sheet)
    y = pad
    for r in range(rows):
        for c in range(cols):
            i = r * cols + c
            if i >= len(cells):
                break
            n, im = cells[i]
            x = pad + c * (col_w + pad)
            sheet.paste(im, (x, y))
            d.text((x, y + im.height + 8), n.split(".")[0], fill=(255, 103, 32), font=font)
            d.text((x, y + im.height + 28), captions[n], fill=(220, 220, 220), font=font)
        y += row_h[r] + pad
    path = os.path.join(out, "00_contact_sheet.png")
    sheet.save(path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--out", default=os.path.join(APP_DIR, "docs", "renders"))
    ap.add_argument("--lan-ip", default=None, help="address other devices would use (default: detected)")
    ap.add_argument("--no-video", action="store_true")
    args = ap.parse_args()
    out = os.path.abspath(os.path.expanduser(args.out))
    os.makedirs(out, exist_ok=True)
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)

    db_port, web_port = free_port(), free_port()
    mission = os.path.join(work, "targ_demo.moos")
    with open(mission, "w") as f:
        f.write(MISSION.format(db=db_port, web=web_port, lat=LAT0, lon=LON0))
    moosdb = find_moosdb()
    env = dict(os.environ, PYTHONPATH=APP_DIR, PATH=os.environ.get("PATH", "") + os.pathsep + os.path.dirname(moosdb),
               UMC2_NO_BROWSER="1")
    db = subprocess.Popen([moosdb, mission], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    applog = open(os.path.join(work, "umoos_c2.log"), "w")
    app = subprocess.Popen([sys.executable, "-m", "umoos_c2", mission, "uMOOS_C2"], cwd=work, env=env,
                           stdout=applog, stderr=subprocess.STDOUT)
    scene = Scene(db_port)
    log = []
    try:
        import urllib.request
        for _ in range(80):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/config", timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        else:
            sys.exit("uMOOS_C2 did not come up; see " + applog.name)
        scene.start()
        time.sleep(3.0)
        lan = args.lan_ip or lan_ip()
        capture(web_port, out, lan, not args.no_video, log)
        sheet = contact_sheet(out, log)
        if sheet:
            log.append(os.path.basename(sheet))
    finally:
        scene.stop_evt.set()
        app.terminate()
        db.terminate()
        for proc in (app, db):
            try:
                proc.wait(3)
            except Exception:
                proc.kill()
        applog.close()
    for name in log:
        print(name if " " in name else os.path.join(out, name))


if __name__ == "__main__":
    main()
