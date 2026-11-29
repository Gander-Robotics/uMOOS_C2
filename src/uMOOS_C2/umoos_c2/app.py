# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
uMOOS_C2: the MOOS side of the browser viewer.

Subscribes to everything pMarineViewer does, keeps the world model, answers
browser commands, drives appcast/realmcast requests from what browsers are
viewing, and publishes frames to the web server thread.
"""

import json
import os
import socket
import string
import threading
import time
import webbrowser

from pymoos2 import AppCastingMOOSApp, ACTable
from pymoos2.core.strutil import is_number, parse_kv, strip_quotes, to_bool
from pymoos2.core.time import moos_time, get_moos_time_warp
from pymoos2.casts import (
    parse_appcast, parse_realmcast, parse_realm_summary, parse_watchcast, AppCastRepo, RealmRepo,
)
from pymoos2.geodesy import LocalFrame
from pymoos2.geodesy.info import find_image

from umoos_c2 import __version__
from umoos_c2.config import ViewerConfig, Context, _css
from umoos_c2.dash_plugin import Panel, PluginError, Context as PluginContext
from umoos_c2.hashing import mission_hash, mission_hash_short
from umoos_c2.kv import KVMemory, kv_keys, merge_kv
from umoos_c2.tracked import resolve
from umoos_c2.history import HistoryStore
from umoos_c2.images import prepare_image
from umoos_c2.plugins import find_plugin
from umoos_c2.pointer import Point, Pointer, unresolved
from umoos_c2.macros import dash_number, ClickContext, expand_click_post, expand_button_post, expand_cmd_value, typed_value, expand_dash_post
from umoos_c2.protocol import Hub, ROLE_OPERATOR, local_addresses
from umoos_c2.requests import RequestScheduler
from umoos_c2.scene3d import Scene3D, VehicleModels
from umoos_c2.server import WebServer
from umoos_c2.survey import SurveyStore
from umoos_c2.tiles import TileRegistry, CATALOG
from umoos_c2.world import Ledger, GeoStore, ScopeStore, geo_to_dict, op_areas

VIEW_VARS = [
    "VIEW_POLYGON", "VIEW_SEGLIST", "VIEW_SEGLR", "VIEW_POINT", "VIEW_VECTOR", "VIEW_CIRCLE",
    "VIEW_OVAL", "VIEW_ARROW", "VIEW_WEDGE", "VIEW_MARKER", "VIEW_TEXTBOX", "VIEW_RANGE_PULSE",
    "VIEW_COMMS_PULSE", "MARKER",
]
GRID_VARS = ["VIEW_GRID", "VIEW_GRID_DELTA", "GRID_CONFIG", "GRID_DELTA"]
CONTROL_VARS = ["PMV_CENTER", "PMV_CLEAR", "PMV_MENU_CONTEXT", "PMV_CONFIG", "TRAIL_RESET",
                "PHI_HOST_IP", "BLOCK_HEARTBEAT", "RESET_MHASH", "UMC2_CENTER", "UMC2_CLEAR"]
CAST_VARS = ["APPCAST", "REALMCAST", "WATCHCAST", "REALMCAST_CHANNELS"]

MHASH_PERIOD = 16.0
BEAT_PERIOD = 4.0
REGION_INFO_EVERY = 100


class MOOSC2(AppCastingMOOSApp):

    SYNOPSIS = ("Browser-based replacement for pMarineViewer: serves a Leaflet map of node "
                "reports and VIEW_* geometry over WebSocket, with appcasting, realmcasting, "
                "buttons, actions, the command folio and mouse contexts. Accepts an existing "
                "pMarineViewer configuration block unchanged.")

    VERSION = __version__

    SUBSCRIPTIONS = [
        "NODE_REPORT, NODE_REPORT_LOCAL (or node_report_variable)  vehicle state",
        "VIEW_POLYGON, VIEW_SEGLIST, VIEW_SEGLR, VIEW_POINT, VIEW_VECTOR, VIEW_CIRCLE, VIEW_OVAL,",
        "VIEW_ARROW, VIEW_WEDGE, VIEW_MARKER, VIEW_TEXTBOX, VIEW_RANGE_PULSE, VIEW_COMMS_PULSE",
        "APPCAST, REALMCAST, REALMCAST_CHANNELS, WATCHCAST",
        "PMV_CENTER, PMV_CLEAR, PMV_MENU_CONTEXT, TRAIL_RESET, BLOCK_HEARTBEAT, RESET_MHASH, PHI_HOST_IP",
        "<scope and watched variables>",
    ]

    PUBLICATIONS = [
        "APPCAST_REQ, APPCAST_REQ_<NODE>, REALMCAST_REQ, REALMCAST_REQ_<NODE>, REALMCAST_REQ_ALL",
        "MISSION_HASH, MHASH, REGION_INFO, HELM_MAP_CLEAR, PMV_CONNECT, UMC2_URL",
        "MVIEWER_LCLICK, MVIEWER_RCLICK, MVIEWER_UNHANDLED_MAIL",
        "<beat_flag, connection_posting, button, action, context and cmd posts>",
    ]

    EXAMPLE_CONFIG = """\
ProcessConfig = uMOOS_C2
{
  AppTick    = 10
  CommsTick  = 20

  // Web server. Localhost browsers are operators; others observe unless
  // they present operator_password (default takecontrol!, shown in the appcast).
  web_bind = 0.0.0.0
  web_port = 8800
  // operator_password = takecontrol!
  // allow_remote_operators = true

  // Map. The view starts at LatOrigin/LongOrigin unless start_view is given.
  basemap  = esri_sat           // first basemap is the default; repeatable
  basemap  = osm
  overlay  = openseamap
  image    = MIT_SP.tif          // tiff_file / tiff_file_b work too
  start_zoom = 16
  // start_view = lat=42.3584, lon=-71.0876, zoom=16

  // Vehicles (pMarineViewer keys)
  vehicles_shape_scale = 1.5
  vehicles_name_mode   = names+depth
  stale_report_thresh  = 10
  stale_remove_thresh  = 18
  trails_length        = 100

  // Infocast
  appcast_viewable = true
  watch_cluster = key=mission, vars=DEPLOY:MOOS_MANUAL_OVERRIDE:RETURN:STATION:MODE

  scope  = DEPLOY_ALL
  action = STATION_ALL = false
  action = STATION_ALL = true

  button_1 = DEPLOY # DEPLOY_ALL=true # MOOS_MANUAL_OVERRIDE_ALL=false # color=light_green
  button_2 = RETURN # RETURN_ALL=true

  // Contexts: hold the modifier key (default alt) and click, or right click,
  // to pin a point and pick one. $(LAT) $(LON) $(XPOS) $(YPOS) $(UP_VNAME_CLOSEST) ...
  right_context[station] = STATION_$[UP_VNAME_CLOSEST] = true
  left_context[survey] = SURVEY_UPDATE_ALL = points=$[POLYGON]
  left_context[transit] = WAYPOINT_UPDATE_ALL = points=$[SEGLIST]

  cmd = label=DEPLOY, var=DEPLOY, sval=true, receivers=all:abe:ben
}"""

    def __init__(self):
        super().__init__()
        self.cfg = None
        self.geodesy = None
        self.ledger = None
        self.geo = None
        self.scope = None
        self.ac_repo = AppCastRepo()
        self.realm_repo = RealmRepo()
        self.scheduler = None
        self.registry = TileRegistry()
        self.images = {}
        self.hub = None
        self.server = None
        self.mhash = ""
        self.lclick_ix = 0
        self.rclick_ix = 0
        self.bclick_ix = 0
        self.cmd_pid_letter = 0
        self.cmd_pid_count = 0
        self.block_heartbeat = False
        self.host_ip = ""
        self.watched = set()
        self.history = None
        self.history_subs = set()      # client ids with uGraphViz open
        self.history_path = ""
        self.last_history_save = 0.0
        self.last_frame_real = 0.0
        self.last_slow_real = 0.0
        self.last_beat_real = 0.0
        self.last_mhash_real = 0.0
        self.tree_dirty = False
        self.realm_dirty = False
        self.watch_dirty = set()
        self.mission_dir = ""
        self.unhandled = 0
        self.posts = 0
        self.frames = 0
        self.panels = {}               # dash id -> Panel (type=plugin lines)
        self.pointer = Pointer()
        self.panel_info = {}           # dash id -> layout and source, for hello
        self.panel_vars = {}           # variable -> [dash id]
        self.panel_meta = {}           # dash id -> plugin, label, file
        self.panel_rev = {}            # dash id -> layout revision in panel_info
        self.panels_registered = False
        self.panels_dirty = set()

    # ------------------------------------------------------------------
    # Startup
    # ------------------------------------------------------------------

    def on_startup(self):
        self.mission_dir = os.path.dirname(os.path.abspath(self.m_mission_file)) if self.m_mission_file else os.getcwd()
        self.cfg = ViewerConfig.from_lines(self.config_lines())
        for w in self.cfg.warnings:
            self.report_config_warning(w)

        lat = self.global_config("LatOrigin", type=float)
        lon = self.global_config("LongOrigin", type=float)
        if lat is None or lon is None:
            self.report_run_warning("LatOrigin/LongOrigin missing from the mission file; using 0,0")
            lat, lon = 0.0, 0.0
        self.geodesy = LocalFrame(lat, lon)

        self.ledger = Ledger(self.geodesy, self.cfg.position_source, self.cfg.history_size)
        self.geo = GeoStore(self.geodesy)
        self.survey = SurveyStore((lat, lon), origin_fixed=True)
        self.scope = ScopeStore()
        for var in self.cfg.scopes:
            self.scope.ensure(var)
        if self.cfg.device_position_var:
            self.scope.ensure(self.cfg.device_position_var)
        # tracked variables (tracked.py): what dash controls follow and graph series plot. Each
        # descriptor is resolved once per message here; dash ones become scope entries under
        # their key, graph ones feed the history store.
        self.tracked_by_var = {}
        for w in self.cfg.dash:
            if w.tracked:
                self.tracked_by_var.setdefault(w.tracked.var, []).append(w.tracked)
                self.scope.ensure(w.tracked.key())
        self._load_panels()
        # merge posts need the last full value of their variable: follow it like a scope
        # variable (names with a vehicle macro are only learned from our own posts)
        self.kvmem = KVMemory()
        for var in self.merge_vars():
            self.scope.ensure(var)

        # uGraphViz history: every series named by a graph or a history line
        self.history = HistoryStore(self.cfg.history_seconds, self.cfg.history_points)
        for g in self.cfg.graphs:
            for t in g.series:
                self.history.add(t)
        if self.cfg.history_file.lower() not in ("off", "false", "none", "no"):
            self.history_path = (self.cfg.history_file if self.cfg.history_file != "default"
                                 else os.path.join("/tmp", "umoos_c2", f"history_{self.m_community}_{self.cfg.web_port}.json"))
            if os.path.isfile(self.history_path):
                n = self.history.load(self.history_path, moos_time())
                if n:
                    self.report_event(f"history: reloaded {n} points from {self.history_path}")

        for wc in self.cfg.watch_clusters:
            self.realm_repo.add_watch_cluster(wc.key, wc.variables)
        if self.cfg.realmcast_channel:
            self.realm_repo.set_on_start_preferences(self.cfg.realmcast_channel)

        self.scheduler = RequestScheduler(self.m_app_name, self.m_community)
        self.scheduler.default_flags = dict(self.cfg.realm_flags)

        names = list(self.cfg.basemaps) + list(self.cfg.overlays)
        if "all" in names:
            names = [n for n in names if n != "all"] + list(CATALOG)
        for name in names:
            if self.registry.add_catalog(name) is None:
                self.report_config_warning(f"unknown basemap '{name}'; known: {', '.join(sorted(CATALOG))}")
        if self.cfg.images and not self.cfg.show_images:
            self.report_config_warning(f"image/tiff_file ({', '.join(self.cfg.images)}) not drawn: the map is a web basemap; "
                                       "set show_images = true to overlay them")
        for ref in (self.cfg.images if self.cfg.show_images else []):
            layer = prepare_image(ref, self.mission_dir, self.geodesy, self.registry)
            for w in layer.warnings:
                self.report_config_warning(w)
            if layer.bounds:
                self.images[layer.name] = layer

        self.scene3d = Scene3D(self.cfg.scene3d, self.mission_dir)
        self.models = VehicleModels(self.cfg.vehicle_models, self.mission_dir)
        for w in self.scene3d.warnings + self.models.warnings:
            self.report_config_warning(w)

        self.op_areas, bad_vertices = op_areas(self.cfg.op_vertices, self.geodesy)
        for line in bad_vertices:
            self.report_config_warning(f"Bad op_vertex: {line}")

        now = moos_time()
        for spec in self.cfg.markers:
            status, _, warning = self.geo.add("VIEW_MARKER", spec, self.m_community, now)
            if warning:
                self.report_config_warning(warning)

        self.lclick_ix = self.cfg.lclick_ix_start
        self.rclick_ix = self.cfg.rclick_ix_start
        self.mhash = mission_hash()

        self.hub = Hub(self.cfg.operator_token, self.cfg.allow_remote_operators,
                       local_ips=local_addresses(), local_operator=self.cfg.local_operator)
        self.server = WebServer(self.hub, self.hello_dict, self.registry, self.images,
                                self.cfg.web_bind, self.cfg.web_port,
                                scene_dir=self.scene3d.dir, models=self.models)
        self.server.start()
        if not self.server.started.wait(5.0) or self.server.error:
            self.report_run_warning(f"web server failed to start on {self.cfg.web_bind}:{self.cfg.web_port}: "
                                    f"{self.server.error or 'timeout'}")
        self.host_ip = self._lan_ip()
        self.dbg_print("startup complete; url=%s", self.url())
        if self.cfg.open_browser and not self.server.error:
            self._open_browser(f"http://localhost:{self.cfg.web_port}/")

    def _open_browser(self, url):
        """
        pMarineViewer pops a window; this pops the operator's browser once,
        on the machine running the app. Skipped where nothing could show it
        (a Linux box with no display) or when UMC2_NO_BROWSER is set, so a
        field shoreside launched over ssh stays quiet.
        """
        if os.environ.get("UMC2_NO_BROWSER"):
            return
        import sys
        if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) \
                and not os.environ.get("BROWSER"):
            self.dbg_print("no display; not opening a browser")
            return

        def go():
            try:
                ok = webbrowser.open(url, new=2)
                self.dbg_print("browser open %s -> %s", url, ok)
            except Exception as e:  # never let a browser problem touch the MOOS loop
                self.dbg_print("browser open failed: %s", e)
        threading.Thread(target=go, name="umc2-browser", daemon=True).start()

    def _load_panels(self):
        ctx = PluginContext(self.m_app_name, self.m_community, lambda: self.ledger.active_vname, moos_time,
                            pointer=self.pointer, frame=lambda: self.geodesy)
        for w in self.cfg.dash:
            if w.type != "plugin":
                continue
            try:
                path, shadowed = find_plugin(w.plugin, self.mission_dir)
                panel = Panel(path, w.settings, ctx)
            except PluginError as e:
                self.report_config_warning(f"dash plugin {w.plugin}: {e}")
                continue
            for other in shadowed:
                self.report_config_warning(f"dash plugin {w.plugin}: using {path}, not {other}")
            self.panels[w.id] = panel
            self.panel_meta[w.id] = {"plugin": w.plugin, "label": w.label, "file": path}
            self._refresh_panel_info(w.id)
            self.dbg_print("dash plugin %s (%s) from %s", w.id, w.plugin, path)

    def _refresh_panel_info(self, pid):
        """The panel's layout for hellos, and its variables, after a load or a re-layout."""
        panel = self.panels[pid]
        info = panel.to_dict()
        for item in info["items"]:
            if item.get("color"):
                item["color"] = _css(item["color"])
        self.panel_info[pid] = {**info, **self.panel_meta[pid]}
        self.panel_rev[pid] = panel.rev
        for var in panel.variables():
            ids = self.panel_vars.setdefault(var, [])
            if pid not in ids:
                ids.append(pid)
                if self.panels_registered:
                    self.register(var)

    def merge_vars(self):
        names = set()
        for w in self.cfg.dash:
            if w.merge:
                names.update(w.vars)
        for c in self.cfg.contexts.values():
            if c.merge:
                names.update(v for v, _ in c.posts)
        return sorted(v for v in names if "$" not in v)

    def notify(self, key, value, time_val=-1.0, src_aux=""):
        """Every post also feeds the merge memory, so a slider can edit what a button or a click just sent."""
        self.kvmem.record(key, value)
        return super().notify(key, value, time_val, src_aux)

    def register_variables(self):
        for var in VIEW_VARS + GRID_VARS + CONTROL_VARS + CAST_VARS:
            self.register(var)
        for var in self.cfg.node_report_vars:
            self.register(var)
        extra = [self.cfg.device_position_var] if self.cfg.device_position_var else []
        extra += sorted(self.tracked_by_var)
        extra += sorted(self.history.vars())
        extra += sorted(self.panel_vars)
        for var in list(self.cfg.scopes) + extra + sorted(self.watched):
            self.register(var)
        self.panels_registered = True

    # ------------------------------------------------------------------
    # Hello / URL helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _lan_ip():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except OSError:
            try:
                return socket.gethostbyname(socket.gethostname())
            except OSError:
                return "127.0.0.1"

    def url(self):
        host = self.host_ip or "localhost"
        return f"http://{host}:{self.cfg.web_port}"

    def hello_dict(self, role):
        """Config the browser needs at connect time. Runs on the server thread; reads config only."""
        d = {
            "app": self.m_app_name,
            "version": __version__,
            "community": self.m_community,
            "origin": {"lat": self.geodesy.lat, "lon": self.geodesy.lon,
                       "utm_zone": self.geodesy.utm_zone},
            "config": self.cfg.to_dict(),
            "basemaps": [s for s in self.registry.to_list() if s["kind"] != "raster"],
            "images": [layer.to_dict() for layer in self.images.values()],
            "op_areas": self.op_areas,
            "dash_panels": self.panel_info,
            "scene3d": self.scene3d.to_dict(),
            "vehicle_models": self.models.entries,
            "url": self.url(),
            "shapes": "/static/shapes.json",
            "warp": get_moos_time_warp(),
        }
        if role == ROLE_OPERATOR:
            d["operator_url"] = f"{self.url()}/?token={self.hub.operator_token}"
            d["allow_remote_operators"] = self.hub.allow_remote_operators
        return d

    # ------------------------------------------------------------------
    # Mail
    # ------------------------------------------------------------------

    def _community_ok(self, community):
        if self.cfg.match_names and community not in self.cfg.match_names:
            return False
        if community in self.cfg.ignore_names:
            return False
        return True

    def on_new_mail(self, mail):
        now = moos_time()
        for msg in mail:
            key = msg.name
            community = msg.community or self.m_community
            if not self._community_ok(community):
                continue
            handled = False
            if key in self.cfg.node_report_vars:
                handled = self._mail_node_report(msg, now)
            elif key == "APPCAST":
                handled = self._mail_appcast(msg, now)
            elif key == "REALMCAST":
                rc = parse_realmcast(msg.string())
                self.realm_repo.add_realmcast(rc, now)
                self.hub.publish({"type": "realm", "cast": rc.to_dict()})
                handled = True
            elif key == "REALMCAST_CHANNELS":
                rs = parse_realm_summary(msg.string())
                if self.realm_repo.add_realm_summary(rs):
                    self.realm_dirty = True
                handled = True
            elif key == "WATCHCAST":
                wc = parse_watchcast(msg.string())
                if self.realm_repo.add_watchcast(wc, now):
                    self.watch_dirty.add(wc.var)
                handled = True
            elif key in VIEW_VARS:
                handled = self._mail_geo(key, msg, community, now)
            elif key == "VIEW_GRID":
                handled = self._mail_geo(key, msg, community, now)
            elif key == "VIEW_GRID_DELTA":
                handled = self._mail_grid_delta(msg.string(), community, now)
            elif key in GRID_VARS:
                handled = True            # accepted, not drawn (see README)
            elif key in ("PMV_CENTER", "UMC2_CENTER"):
                handled = self._mail_center(msg.string())
            elif key in ("PMV_CLEAR", "UMC2_CLEAR"):
                handled = self._mail_clear(msg.string())
            elif key == "PMV_MENU_CONTEXT":
                handled = self._mail_menu_context(msg.string())
            elif key == "PMV_CONFIG":
                handled = True
            elif key == "TRAIL_RESET":
                self._trail_reset(msg.string().strip() or "all")
                handled = True
            elif key == "BLOCK_HEARTBEAT":
                self.block_heartbeat = to_bool(msg.string() if msg.is_string() else str(msg.double() != 0))
                handled = True
            elif key == "RESET_MHASH":
                self.mhash = mission_hash()
                self.last_mhash_real = 0.0
                handled = True
            elif key == "PHI_HOST_IP":
                ip = msg.string().strip()
                if ip:
                    self.host_ip = ip
                    self.hub.local_ips.add(ip)
                handled = True
            if key in self.scope.vars or key in self.watched:
                self.scope.update(msg, self.m_start_time)
                if msg.is_string():
                    self.kvmem.record(key, msg.string())
                handled = True
            for t in self.tracked_by_var.get(key, ()):
                k = t.key()
                if k != key:                      # a plain tracked variable is the scope entry itself
                    v = resolve(t, msg, self.ledger.active_vname)
                    if v is not None:
                        self.scope.put(k, v, msg, self.m_start_time)
                        handled = True
            if key in self.panel_vars:
                self._mail_panels(key, msg)
                handled = True
            if key in self.history.by_var:
                if self.history.ingest(msg, self.ledger.active_vname):
                    handled = True
            if not handled:
                self.unhandled += 1
                self.notify("MVIEWER_UNHANDLED_MAIL", f"Unhandled Mail: var={key}, src={msg.src}")
                self.report_run_warning(f"Unhandled mail: {key}")

    def _mail_panels(self, key, msg):
        value = msg.string() if msg.is_string() else msg.double()
        for pid in self.panel_vars[key]:
            try:
                self.panels[pid].mail(key, value)
            except Exception as e:
                self.report_run_warning(f"dash plugin {pid} on_mail({key}): {type(e).__name__}: {e}")
            self.panels_dirty.add(pid)

    def _mail_node_report(self, msg, now):
        vehicle, warning = self.ledger.process_report(msg.string(), now)
        if warning:
            self.report_run_warning(warning)
        if vehicle is None:
            return False
        if vehicle.reports == 1:
            for var, val in self.scheduler.note_node(vehicle.name, get_moos_time_warp()):
                self.notify(var, val)
            self.report_event(f"New vehicle: {vehicle.name} ({vehicle.vtype})")
        return True

    def _mail_appcast(self, msg, now):
        ac = parse_appcast(msg.string())
        if not ac.proc:
            return False
        new_node, new_proc = self.ac_repo.add_appcast(ac, now)
        self.tree_dirty = True          # AC/CW/RW counts change with every cast; the tree goes out on the slow tick
        if new_node or new_proc:
            self.scheduler.note_proc(ac.node, ac.proc)
            for var, val in self.scheduler.note_node(ac.node, get_moos_time_warp()):
                self.notify(var, val)
        self.hub.publish({"type": "appcast", "cast": ac.to_dict(),
                          "formatted": ac.get_formatted_string(True)})
        return True

    def _mail_geo(self, key, msg, community, now):
        status, obj, warning = self.geo.add(key, msg.string(), community, now)
        if warning and status == "ignore":
            self.report_run_warning(warning)
            return False
        return True

    def _post_log_the_image(self):
        if not self.cfg.log_the_image:
            return
        for ref in self.cfg.images:
            for path in find_image(ref, mission_dir=self.mission_dir) or ():
                self.notify("PLOGGER_CMD", f"COPY_FILE_REQUEST={path}")

    def _mail_grid_delta(self, text, community, now):
        if self.geo.grid_delta(text, community, now):
            return True
        self.report_run_warning(f"invalid VIEW_GRID_DELTA: {text[:80]}")
        return False

    def _mail_center(self, text):
        kv = dict(parse_kv(text))
        ctl = {"type": "control", "action": "center"}
        if is_number(kv.get("lat") or "") and is_number(kv.get("lon") or ""):
            ctl["lat"], ctl["lon"] = float(kv["lat"]), float(kv["lon"])
        elif is_number(kv.get("x") or "") and is_number(kv.get("y") or ""):
            ctl["lat"], ctl["lon"] = self.geodesy.to_latlon(float(kv["x"]), float(kv["y"]))
        elif kv.get("vname"):
            ctl["vname"] = kv["vname"]
        if is_number(kv.get("zoom") or ""):
            ctl["zoom"] = float(kv["zoom"])
        if len(ctl) == 2:
            return False
        self.hub.publish(ctl)
        return True

    def _mail_clear(self, text):
        kv = dict(parse_kv(text))
        allowed = {"vname", "shape", "stype"}
        if any(k not in allowed for k in kv):
            return False
        self.geo.clear(kv.get("vname"), kv.get("shape"), kv.get("stype"))
        return True

    def _mail_menu_context(self, text):
        """side=left|right, menukey=<key>, post="VAR=val" (pMarineViewer runtime contexts)."""
        kv = dict(parse_kv(text, quoted=True))
        side = (kv.get("side") or "any").lower()
        key = kv.get("menukey") or kv.get("key") or ""
        post = strip_quotes(kv.get("post") or "")
        if not key or "=" not in post:
            return False
        var, val = post.split("=", 1)
        ctx = self.cfg.contexts.get(key)
        if ctx is None:
            ctx = Context(name=key, side=side, source="runtime")
        if not ctx.add_posts([(var.strip(), val.strip())]):
            self.report_run_warning(f"PMV_MENU_CONTEXT {key}: {ctx.error}")
            return False
        self.cfg.contexts[key] = ctx
        self.hub.publish({"type": "config_update", "contexts": [c.to_dict() for c in self.cfg.contexts.values()]})
        return True

    def _trail_reset(self, vname):
        if vname == "all":
            for name in self.ledger.names():
                self.ledger.clear_trail(name)
            self.geo.clear(vname="all")
        else:
            self.ledger.clear_trail(vname)
            self.geo.remove_community(vname)
        self.notify("HELM_MAP_CLEAR", 0.0)

    # ------------------------------------------------------------------
    # Iterate
    # ------------------------------------------------------------------

    def iterate(self):
        now = moos_time()
        now_real = time.time()

        if self.m_iteration == 1:
            self.notify("HELM_MAP_CLEAR", 0.0)
            self.notify("PMV_CONNECT", 0.0)
            for var, val in self.cfg.connection_postings:
                self._post_typed(var, val, "connection_posting")
            self.notify("UMC2_URL", self.url())
            self._post_log_the_image()

        for cmd in self.hub.pop_commands():
            try:
                self._handle_command(cmd, now)
            except Exception as e:
                self.report_run_warning(f"command {cmd.get('type')} failed: {type(e).__name__}: {e}")

        self.geo.expire(now)
        self._remove_stale(now)

        for var, val in self.scheduler.tick(now_real, get_moos_time_warp()):
            self.notify(var, val)
        clusters = {k: c.variables for k, c in self.realm_repo.clusters.items()}
        for var, val in self.scheduler.cluster_posts(now_real, clusters):
            self.notify(var, val)

        if now_real - self.last_frame_real >= 1.0 / self.cfg.frame_rate:
            self._publish_frame(now, now_real)
            self.last_frame_real = now_real

        if now_real - self.last_slow_real >= 1.0:
            self._slow_tick(now, now_real)
            self.last_slow_real = now_real

        if self.cfg.beat_flags and not self.block_heartbeat and now_real - self.last_beat_real >= BEAT_PERIOD:
            for var, val in self.cfg.beat_flags:
                self._post_typed(var, val, "beat_flag")
            self.last_beat_real = now_real

        if now_real - self.last_mhash_real >= MHASH_PERIOD:
            if self.cfg.mission_hash_var.lower() != "off":
                self.notify(self.cfg.mission_hash_var, f"mhash={self.mhash},utc={now:.2f}")
            if self.cfg.mhash_short_var.lower() != "off":
                self.notify(self.cfg.mhash_short_var, mission_hash_short(self.mhash))
            self.last_mhash_real = now_real

        if self.m_iteration <= 50 or self.m_iteration % REGION_INFO_EVERY == 0:
            self._post_region_info()

    def _remove_stale(self, now):
        if self.cfg.stale_remove_thresh < 0:
            return
        thresh = self.cfg.stale_report_thresh + self.cfg.stale_remove_thresh
        for name in self.ledger.stale_names(now, thresh):
            self.ledger.remove(name)
            self.geo.remove_community(name)
            self.ac_repo.remove_node(name)
            self.tree_dirty = True
            self.notify("HELM_MAP_CLEAR", 0.0)
            self.hub.publish({"type": "vehicle_remove", "name": name})
            self.report_event(f"Removed stale vehicle: {name}")

    def _post_region_info(self):
        imgs = ",".join(f"img_file={os.path.basename(l.image_path)}" for l in self.images.values())
        info = f"lat_datum={self.geodesy.lat:.6f},lon_datum={self.geodesy.lon:.6f},"
        info += imgs if imgs else "no_img_files"
        self.notify("REGION_INFO", info)

    def _status(self, now, now_real):
        return {"moos_time": now, "real_time": now_real, "warp": get_moos_time_warp(),
                "community": self.m_community, "active_vname": self.ledger.active_vname,
                "db_connected": bool(self.m_comms and self.m_comms.is_connected),
                "mhash": self.mhash, "iteration": self.m_iteration}

    def _publish_frame(self, now, now_real):
        changed = self.ledger.drain_changed()
        ups, rems = self.geo.drain()
        scope = self.scope.drain()
        panels = self._drain_panels()
        if not (changed or ups or rems or scope or panels) and self.frames % int(max(1, self.cfg.frame_rate)) != 0:
            self.frames += 1
            return
        frame = {"type": "frame", "status": self._status(now, now_real)}
        if changed:
            frame["vehicles"] = [self.ledger.get(n).to_dict() for n in changed if self.ledger.get(n)]
        if ups:
            frame["geo_upsert"] = [geo_to_dict(o, self.geodesy) for o in ups]
        if rems:
            frame["geo_remove"] = rems
        if scope:
            frame["scope"] = scope
        if panels:
            frame["dash_state"] = panels
        series = self.history.drain_frame()          # always drained; sent only while someone graphs
        if series and self.history_subs:
            frame["series"] = series
        self.hub.publish(frame)
        self.frames += 1

    def _slow_tick(self, now, now_real):
        self.history.tick(now)
        if self.history_path and now_real - self.last_history_save >= 15.0:
            self.last_history_save = now_real
            try:
                self.history.save(self.history_path)
            except OSError as e:
                self.report_run_warning(f"history save failed: {e}")
        if self.tree_dirty:
            self.hub.publish(self._tree_dict())
            self.tree_dirty = False
        if self.realm_dirty:
            self.hub.publish(self._realm_summary_dict())
            self.realm_dirty = False
        if self.watch_dirty:
            for key, cluster in self.realm_repo.clusters.items():
                if any(v in cluster.variables for v in self.watch_dirty):
                    self.hub.publish({"type": "watch", "key": key, "vars": list(cluster.variables),
                                      "rows": cluster.rows(), "updates": cluster.update_count,
                                      "by_var": {v: cluster.rows(v) for v in cluster.variables}})
            self.watch_dirty.clear()
        self.hub.publish({"type": "clients", "clients": self.hub.client_summaries()})
        self.server.set_state_json(json.dumps(self._snapshot_dict(now, now_real, with_casts=False),
                                              separators=(",", ":"), default=str))

    def _history_snapshot(self, keys=None):
        return {"type": "history_snapshot", "t0": self.m_start_time, "retention": self.history.retention,
                "series": self.history.snapshot(2000, keys),
                "catalog": [s.to_dict() for s in self.history.series.values()]}

    def _tree_dict(self):
        return {"type": "appcast_tree", "nodes": self.ac_repo.node_summary(),
                "procs": {n: self.ac_repo.proc_summary(n) for n in self.ac_repo.nodes()}}

    def _realm_summary_dict(self):
        return {"type": "realm_channels", "nodes": self.realm_repo.node_summary(),
                "channels": {n: self.realm_repo.channels(n) for n in self.realm_repo.nodes()},
                "clusters": self.realm_repo.cluster_summary()}

    def _snapshot_dict(self, now, now_real, with_casts=True):
        snap = {
            "type": "snapshot",
            "status": self._status(now, now_real),
            "vehicles": [v.to_dict(with_trail=True) for v in self.ledger.vehicles.values()],
            "geo": [geo_to_dict(o, self.geodesy) for o in self.geo.all()],
            "scope": self.scope.all(),
            "contexts": [c.to_dict() for c in self.cfg.contexts.values()],
            "dash_state": {pid: self._panel_state(pid) for pid in self.panels},
            "appcast_tree": self._tree_dict(),
            "realm_channels": self._realm_summary_dict(),
            "oplog": self.hub.oplog_list(),
            "clients": self.hub.client_summaries(),
            "survey": self.survey.to_dict(),
        }
        if with_casts:
            snap["appcasts"] = [ac.to_dict() for node in self.ac_repo.nodes()
                                for ac in (self.ac_repo.get(node, p) for p in self.ac_repo.procs(node)) if ac]
            snap["watch"] = {k: {"vars": list(c.variables), "rows": c.rows(),
                                 "by_var": {v: c.rows(v) for v in c.variables}}
                             for k, c in self.realm_repo.clusters.items()}
        return snap

    # ------------------------------------------------------------------
    # Browser commands (run on the MOOS thread)
    # ------------------------------------------------------------------

    def _handle_command(self, cmd, now):
        ctype = cmd.get("type")
        cid = cmd.get("client", "")
        label = cmd.get("client_label", cid)
        aux = f"umc2={label}"

        if ctype == "snapshot":
            self.hub.publish(self._snapshot_dict(now, time.time()), to=cid)
        elif ctype == "survey":
            err = self.survey.apply(cmd)
            if err:
                self.hub.publish({"type": "error", "message": f"survey: {err}"}, to=cid)
            else:
                self.hub.publish(self.survey.to_dict())
        elif ctype == "_disconnect":
            self.scheduler.drop(cid)
            self.history_subs.discard(cid)
        elif ctype == "history_sub":
            self.history_subs.add(cid)
            self.hub.publish(self._history_snapshot(), to=cid)
        elif ctype == "history_unsub":
            self.history_subs.discard(cid)
        elif ctype == "select":
            self._cmd_select(cmd, cid, now)
        elif ctype in ("scope_add", "watch"):
            var = str(cmd.get("var", "")).strip()
            if var:
                self.scope.ensure(var)
                if var not in self.watched and var not in self.cfg.scopes:
                    self.watched.add(var)
                    self.register(var)
        elif ctype in ("scope_remove", "unwatch"):
            var = str(cmd.get("var", "")).strip()
            if var in self.watched:
                self.watched.discard(var)
                self.unregister(var)
            if var not in self.cfg.scopes:
                self.scope.remove(var)
        elif ctype == "pointer":
            self._cmd_pointer(cmd, now, cid)
        elif ctype == "click":
            self._cmd_click(cmd, now, aux, label)
        elif ctype == "button":
            self._cmd_button(cmd, now, aux, label)
        elif ctype == "action":
            self._cmd_action(cmd, now, aux, label)
        elif ctype == "cmd":
            self._cmd_folio(cmd, aux, label)
        elif ctype == "dash":
            self._cmd_dash(cmd, now, aux, label)
        elif ctype == "dash_plugin":
            self._cmd_dash_plugin(cmd, now, aux, label)
        elif ctype == "poke":
            var = str(cmd.get("var", "")).strip()
            raw = cmd.get("value", "")
            if var:
                if cmd.get("as_string") or not isinstance(raw, (int, float)) and not is_number(str(raw)):
                    value = str(raw)
                else:
                    value = float(raw)
                self.notify(var, value, src_aux=aux)
                self.posts += 1
                self.hub.log_op(_Op(cid, label), "poke", var, value)
        elif ctype == "clear":
            self.geo.clear(cmd.get("vname"), cmd.get("shape"), cmd.get("stype"))
            self.hub.log_op(_Op(cid, label), "clear", cmd.get("vname") or "all", cmd.get("shape") or "all")
        elif ctype == "trail_reset":
            self._trail_reset(str(cmd.get("vname") or "all"))
            self.hub.log_op(_Op(cid, label), "trail_reset", cmd.get("vname") or "all", "")
        elif ctype == "set_active":
            if self.ledger.set_active(str(cmd.get("vname", ""))):
                self.hub.publish({"type": "control", "action": "active", "vname": self.ledger.active_vname})
        elif ctype == "add_context":
            spec = str(cmd.get("spec", ""))
            if self.cfg._h_context(spec):
                self.hub.publish({"type": "config_update",
                                  "contexts": [c.to_dict() for c in self.cfg.contexts.values()]})
                self.hub.log_op(_Op(cid, label), "add_context", "", spec)
        elif ctype == "center":
            pass    # browser-local; accepted for symmetry
        elif ctype == "view":
            pass

    def _cmd_select(self, cmd, cid, now):
        changes = {k: cmd[k] for k in self.scheduler.FIELDS if k in cmd}
        sel = self.scheduler.update(cid, now=time.time(), **changes)
        if sel.pane == "appcast" and sel.node and sel.proc:
            ac = self.ac_repo.get(sel.node, sel.proc)
            if ac is not None:
                self.hub.publish({"type": "appcast", "cast": ac.to_dict(),
                                  "formatted": ac.get_formatted_string(True)}, to=cid)
        if sel.pane == "realm" and sel.node and sel.proc:
            rc = self.realm_repo.get(sel.node, sel.proc)
            if rc is not None:
                self.hub.publish({"type": "realm", "cast": rc.to_dict()}, to=cid)

    def _click_context(self, cmd, now):
        lat = float(cmd.get("lat"))
        lon = float(cmd.get("lon"))
        x, y = self.geodesy.to_xy(lat, lon)
        sx, sy = round(x, 1), round(y, 1)
        active = self.ledger.active()
        geometry = cmd.get("geometry") or {}
        pts_xy = [self.geodesy.to_xy(float(p[0]), float(p[1])) for p in geometry.get("pts", []) if len(p) >= 2]
        point = Point.from_msg({**(cmd.get("point") or {}), "lat": lat, "lon": lon}, self.geodesy.to_xy, now,
                               str(cmd.get("client") or ""))
        return ClickContext(
            x=sx, y=sy, lat=lat, lon=lon, utc=now, ix=0, bix=self.bclick_ix,
            vname_closest=self.ledger.closest(sx, sy), active_vname=self.ledger.active_vname,
            active_x=active.x if active else None, active_y=active.y if active else None,
            label=str(cmd.get("label") or ""), pts_xy=pts_xy, radius=geometry.get("radius"),
            point=point, pointer=self.pointer.macros(),
        )

    def _cmd_pointer(self, cmd, now, cid):
        """The operator's cursor (about 4 Hz over the map) or a click; kept here, never posted."""
        kind = str(cmd.get("kind", ""))
        point = Point.from_msg(cmd.get("point"), self.geodesy.to_xy, now, cid)
        if kind == "cursor":
            self.pointer.update("cursor", point)
            return
        if kind != "click" or point.button not in ("left", "right"):
            return
        self.pointer.update(point.button, point)
        for pid, panel in self.panels.items():
            try:
                panel.click(point.button, point)
            except Exception as e:
                self.report_run_warning(f"dash plugin {pid} on_click: {type(e).__name__}: {e}")
            self.panels_dirty.add(pid)

    def _refused(self, op, what, posts):
        """True, logged, when a post still holds a cursor/click macro: that click has not happened yet."""
        names = {"CURSOR": "cursor", "LCLICK": "left click", "RCLICK": "right click"}
        for var, value in posts:
            missing = unresolved(value)
            if missing:
                self.hub.log_op(op, what, var, value, accepted=False,
                                reason=f"no {names[missing[0].split('_')[0]]} yet for $[{missing[0]}]")
                return True
        return False

    def _cmd_click(self, cmd, now, aux, label):
        name = str(cmd.get("context", ""))
        button = str(cmd.get("button", "left"))
        ctx = self._click_context(cmd, now)
        if button == "right":
            self.rclick_ix += 1
            ctx.ix = self.rclick_ix
            self.notify("MVIEWER_RCLICK", self._click_report(ctx), src_aux=aux)
        else:
            self.lclick_ix += 1
            ctx.ix = self.lclick_ix
            self.notify("MVIEWER_LCLICK", self._click_report(ctx), src_aux=aux)
        self.bclick_ix += 1
        context = self.cfg.contexts.get(name)
        if context is None:
            self.hub.log_op(_Op(cmd.get("client"), label), "click", name, "unknown context", accepted=False,
                            reason="unknown context")
            return
        op = _Op(cmd.get("client"), label)
        posts = [expand_click_post(var, raw, ctx) for var, raw in context.posts]
        if self._refused(op, "click:" + name, posts):
            return
        for pvar, value in posts:
            if context.merge:
                value = self._merged(pvar, value, context.base, op, "click:" + name)
                if value is None:
                    continue
            self.notify(pvar, value, src_aux=aux)
            self.posts += 1
            self.hub.log_op(op, "click:" + name, pvar, value)

    def _click_report(self, ctx):
        return (f"x={ctx.x:.1f},y={ctx.y:.1f},lat={ctx.lat:.8f},lon={ctx.lon:.8f},"
                f"vname={ctx.active_vname},counter={ctx.ix}")

    def _cmd_button(self, cmd, now, aux, label):
        btn = next((b for b in self.cfg.buttons.values() if b.id == str(cmd.get("id", ""))), None)
        if btn is None:
            return
        op, what = _Op(cmd.get("client"), label), "button:" + (btn.label or btn.id)
        pointer = self.pointer.macros()
        posts = [expand_button_post(var, raw, self.ledger.active_vname, now, self.bclick_ix + i, pointer)
                 for i, (var, raw) in enumerate(btn.posts)]
        if self._refused(op, what, posts):
            return
        for pvar, value in posts:
            self.notify(pvar, value, src_aux=aux)
            self.bclick_ix += 1
            self.posts += 1
            self.hub.log_op(op, what, pvar, value)

    def _cmd_dash(self, cmd, now, aux, label):
        wid = str(cmd.get("id", ""))
        widget = next((w for w in self.cfg.dash if w.id == wid), None)
        if widget is None:
            self.hub.log_op(_Op(cmd.get("client"), label), "dash", wid, "unknown widget", accepted=False,
                            reason="unknown widget")
            return
        op = _Op(cmd.get("client"), label)
        what = "dash:" + (widget.label or widget.id)
        posts = expand_dash_post(widget, cmd.get("value"), self.ledger.active_vname, now, self.pointer.macros())
        if self._refused(op, what, posts):
            return
        for pvar, pval in posts:
            if widget.merge:
                pval = self._merged(pvar, pval, widget.base, op, what)
                if pval is None:
                    continue
            self.notify(pvar, pval, src_aux=aux)
            self.posts += 1
            self.hub.log_op(op, what, pvar, pval)

    def _panel_state(self, pid):
        panel = self.panels[pid]
        if panel.rev != self.panel_rev.get(pid):
            self._refresh_panel_info(pid)
            state = self._panel_state_only(pid)
            state["layout"] = self.panel_info[pid]
            return state
        return self._panel_state_only(pid)

    def _panel_state_only(self, pid):
        try:
            return self.panels[pid].state()
        except Exception as e:
            return {"values": dict(self.panels[pid].values), "preview": f"preview(): {type(e).__name__}: {e}",
                    "status": str(self.panels[pid].plugin.status or "")}

    def _drain_panels(self):
        out = {pid: self._panel_state(pid) for pid in self.panels_dirty if pid in self.panels}
        self.panels_dirty.clear()
        return out

    def _cmd_dash_plugin(self, cmd, now, aux, label):
        """One operator input on a plugin panel: a control change or a button press."""
        pid = str(cmd.get("id", ""))
        panel = self.panels.get(pid)
        op = _Op(cmd.get("client"), label)
        if panel is None:
            self.hub.log_op(op, "dash", pid, "unknown plugin panel", accepted=False, reason="unknown panel")
            return
        what = "plugin:" + (next((w.label for w in self.cfg.dash if w.id == pid), "") or panel.plugin.title or pid)
        name = str(cmd.get("name", ""))
        try:
            if cmd.get("action") == "press":
                posts = panel.press(name)
                what += ":" + name
            elif cmd.get("action") == "capture":
                point = Point.from_msg(cmd.get("point"), self.geodesy.to_xy, now, str(cmd.get("client") or ""))
                panel.capture(name, point)
                self.hub.log_op(op, what + ":capture", name, f"lat={point.lat:.8f},lon={point.lon:.8f},"
                                f"x={point.local_x:.1f},y={point.local_y:.1f}")
                posts = []
            else:
                posts = panel.change(name, cmd.get("value"))
        except Exception as e:
            self.report_run_warning(f"dash plugin {pid} {cmd.get('action')} {name}: {type(e).__name__}: {e}")
            self.hub.log_op(op, what, name, str(cmd.get("value", "")), accepted=False, reason=f"{type(e).__name__}: {e}")
            posts = []
        for var, value in posts:
            self.notify(var, value, src_aux=aux)
            self.posts += 1
            self.hub.log_op(op, what, var, value)
        self.panels_dirty.add(pid)

    def _merged(self, var, fields, base, op, what):
        """
        The last full value of var with `fields` (a k=v string) replaced; the
        configured base when no value carrying those keys has been seen yet.
        None, logged as refused, when there is nothing to merge into.
        """
        text = fields if isinstance(fields, str) else dash_number(fields)
        keys = kv_keys(text)
        found = self.kvmem.base_for(var, keys) if keys else None
        if found is None and base:
            found = base
        if found is None:
            self.hub.log_op(op, what, var, text, accepted=False,
                            reason=f"nothing to merge into: no {var} with {','.join(sorted(keys))} seen yet and no base=")
            return None
        return merge_kv(found, text)

    def _cmd_action(self, cmd, now, aux, label):
        var = str(cmd.get("var", ""))
        value = str(cmd.get("value", ""))
        menu_key = str(cmd.get("menu_key", "") or "")
        pairs = [(a.var, a.value) for a in self.cfg.actions
                 if (menu_key and a.menu_key == menu_key) or (a.var == var and a.value == value)]
        op, pointer = _Op(cmd.get("client"), label), self.pointer.macros()
        posts = [expand_button_post(pvar, raw, self.ledger.active_vname, now, self.bclick_ix + i, pointer)
                 for i, (pvar, raw) in enumerate(pairs)]
        if self._refused(op, "action", posts):
            return
        for pvar, pval in posts:
            self.notify(pvar, pval, src_aux=aux)
            self.bclick_ix += 1
            self.posts += 1
            self.hub.log_op(op, "action", pvar, pval)

    def _cmd_folio(self, cmd, aux, label):
        want = str(cmd.get("label", ""))
        receiver = str(cmd.get("receiver", ""))
        test = bool(cmd.get("test", False))
        if not want or not receiver:
            return
        letter = string.ascii_uppercase[self.cmd_pid_letter % 26]
        self.cmd_pid_letter += 1
        for item in self.cfg.cmd_items:
            if item.label != want or (receiver not in item.receivers and receiver not in ("all", "shore", "local")):
                continue
            if receiver in ("local", "shore"):
                var = item.var
            else:
                var = f"{item.var}_{receiver.upper()}"
            if item.dval is not None:
                value = item.dval
            else:
                value = expand_cmd_value(item.sval, receiver, self.pointer.macros())
                if self._refused(_Op(cmd.get("client"), label), "cmd:" + want, [(var, value)]):
                    continue
            self.cmd_pid_count += 1
            pid = f"pid={letter}{self.cmd_pid_count}"
            if not test:
                self.notify(var, value, src_aux=f"{pid},{aux}")
                self.posts += 1
            self.hub.log_op(_Op(cmd.get("client"), label), "cmd:" + want + (" (test)" if test else ""), var, value,
                            accepted=not test, reason="test post" if test else "")

    def _post_typed(self, var, raw, why):
        value, _ = typed_value(str(raw))
        self.notify(var, value)
        self.posts += 1

    # ------------------------------------------------------------------
    # Appcast and shutdown
    # ------------------------------------------------------------------

    def build_report(self):
        self.report(f"URL: http://localhost:{self.cfg.web_port}  (this machine)   LAN: {self.url()}   mission hash: {self.mhash}")
        if self.hub.allow_remote_operators:
            self.report(f"Operator URL: {self.url()}/?token={self.hub.operator_token}"
                        + ("" if self.hub.token_from_config else "   (default password)"))
        else:
            self.report("Remote operators: disabled (localhost only)")
        self.report(f"Origin: {self.geodesy.lat:.6f}, {self.geodesy.lon:.6f} ({self.geodesy.utm_zone})")
        self.report("")
        tab = ACTable(["Client", "Role", "Host", "Pane", "Node", "Proc", "Sent", "Dropped"])
        sels = self.scheduler.summary()
        for c in self.hub.client_summaries():
            s = sels.get(c["id"], {})
            tab.add(c["label"], c["role"], c["host"], s.get("pane") or "-", s.get("node") or "-",
                    s.get("proc") or "-", c["sent"], c["dropped"])
        self.report(tab)
        self.report("")
        tab2 = ACTable(["Vehicles", "Shapes", "Scopes", "Frames", "Posts", "AC reqs", "RC reqs", "Unhandled"])
        tab2.add(len(self.ledger.vehicles), len(self.geo.objects), len(self.scope.vars), self.frames,
                 self.posts, self.scheduler.stats["appcast_reqs"], self.scheduler.stats["realm_reqs"],
                 self.unhandled)
        self.report(tab2)
        counts = ", ".join(f"{k}={v}" for k, v in sorted(self.geo.counts_by_kind.items()) if v)
        self.report(f"Shapes by kind: {counts or 'none'}")
        if self.panels:
            tab3 = ACTable(["Dash plugin", "Label", "File"])
            for w in self.cfg.dash:
                if w.id in self.panels:
                    tab3.add(w.plugin, w.label or "-", self.panel_info[w.id]["file"])
            self.report("")
            self.report(tab3)
        if self.pointer.left or self.pointer.right:
            tab4 = ACTable(["Pointer", "Lat", "Lon", "Local x", "Local y", "Hit", "Client"])
            for kind in ("left", "right"):
                p = getattr(self.pointer, kind)
                if p is not None:
                    tab4.add(f"last {kind} click", f"{p.lat:.6f}", f"{p.lon:.6f}", f"{p.local_x:.1f}", f"{p.local_y:.1f}",
                             p.hit or "-", p.client)
            self.report("")
            self.report(tab4)
        imgs = ", ".join(f"{l.name}({'tiled' if l.tiled else 'overlay'})" for l in self.images.values())
        self.report(f"Images: {imgs or 'none'}   Basemaps: {', '.join(self.cfg.basemaps)}")
        return True

    def _shutdown(self):
        if self.history is not None and self.history_path:
            try:
                self.history.save(self.history_path)
            except OSError:
                pass
        if self.server is not None:
            self.server.stop()
        super()._shutdown()


class _Op:
    """Minimal stand-in for a ClientSession when logging from the MOOS thread."""

    def __init__(self, cid, label):
        self.id = cid or ""
        self.label = label or ""
