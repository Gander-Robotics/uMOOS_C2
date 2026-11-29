# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
uMOOS_C2 --survey: the same map, server and Survey panel with no MOOSDB.
Lay out points, seglists, polygons and circles and copy them as MOOS
specs, VIEW_* posts, CSV or GeoJSON. Nothing is posted and nothing is
written to disk.

    uMOOS_C2 --survey [mission.moos] [--origin=lat,lon] [--web=port]

With a mission file the origin is its LatOrigin/LongOrigin and the map
uses its uMOOS_C2 (or pMarineViewer) block for basemaps, images and the
start view. Without an origin, local x/y are off until one is set from the
right-click menu.
"""

import os
import signal
import socket
import sys
import threading
import time
import webbrowser

from pymoos2.core.MissionReader import MissionReader
from pymoos2.geodesy import LocalFrame

from umoos_c2 import __version__
from umoos_c2.config import ViewerConfig
from umoos_c2.images import prepare_image
from umoos_c2.protocol import Hub, local_addresses
from umoos_c2.scene3d import Scene3D, VehicleModels
from umoos_c2.server import WebServer
from umoos_c2.survey import SurveyStore
from umoos_c2.tiles import TileRegistry, CATALOG

PORT_TRIES = 20
# With no mission basemap lines: imagery first, then charts and street maps to check against.
SURVEY_BASEMAPS = ["esri_sat", "osm", "esri_topo", "noaa_enc", "esri_ocean", "usgs_imagery_topo"]
SURVEY_EXTRA = ["openseamap"]


def parse_origin(text):
    try:
        lat, lon = (float(v) for v in text.split(","))
    except ValueError:
        raise ValueError(f"--origin takes lat,lon in decimal degrees, got {text!r}")
    if abs(lat) > 90 or abs(lon) > 180:
        raise ValueError(f"--origin {text} is out of range")
    return lat, lon


def free_port(bind, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((bind, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


class SurveyApp:
    def __init__(self, mission="", origin=None, port=None):
        self.warnings = []
        self.mission_dir = os.path.dirname(os.path.abspath(mission)) if mission else os.getcwd()
        lines = []
        if mission:
            reader = MissionReader(mission)
            block = next((b for b in ("uMOOS_C2", "pMarineViewer") if reader.has_block(b)), None)
            lines = reader.get_config_lines(block) if block else []
            lat, lon = reader.get_value("LatOrigin", type=float), reader.get_value("LongOrigin", type=float)
            if origin is None and lat is not None and lon is not None:
                origin = (lat, lon)
        self.cfg = ViewerConfig.from_lines(lines)
        extra = []
        if not any(k.lower() == "basemap" for k, _ in lines):
            self.cfg.basemaps = list(SURVEY_BASEMAPS)
            extra = list(SURVEY_EXTRA)
        self.warnings += self.cfg.warnings
        self.survey = SurveyStore(origin)
        self.registry = TileRegistry()
        names = list(self.cfg.basemaps) + list(self.cfg.overlays)
        if "all" in names:
            names = [n for n in names if n != "all"] + list(CATALOG)
        for name in names + extra:
            if self.registry.add_catalog(name) is None:
                self.warnings.append(f"unknown basemap '{name}'")
        self.images = {}
        if origin and self.cfg.show_images:
            for ref in self.cfg.images:
                layer = prepare_image(ref, self.mission_dir, LocalFrame(*origin), self.registry)
                self.warnings += layer.warnings
                if layer.bounds:
                    self.images[layer.name] = layer
        self.scene3d = Scene3D("", self.mission_dir)
        self.models = VehicleModels([], self.mission_dir)
        self.port = port or self.cfg.web_port
        if port is None:
            for p in range(self.port, self.port + PORT_TRIES):
                if free_port(self.cfg.web_bind, p):
                    self.port = p
                    break
        self.hub = Hub(self.cfg.operator_token, self.cfg.allow_remote_operators,
                       local_ips=local_addresses(), local_operator=self.cfg.local_operator)
        self.server = WebServer(self.hub, self.hello_dict, self.registry, self.images,
                                self.cfg.web_bind, self.port, scene_dir="", models=self.models)
        self.running = True

    def hello_dict(self, role):
        o = self.survey.origin
        return {
            "app": "uMOOS_C2", "version": __version__, "community": "survey", "mode": "survey",
            "origin": {"lat": o[0], "lon": o[1]} if o else None,
            "config": self.cfg.to_dict(),
            "basemaps": [s for s in self.registry.to_list() if s["kind"] != "raster"],
            "images": [layer.to_dict() for layer in self.images.values()],
            "op_areas": [], "dash_panels": {}, "scene3d": self.scene3d.to_dict(), "vehicle_models": [],
            "url": f"http://localhost:{self.port}", "shapes": "/static/shapes.json", "warp": 1,
        }

    def status(self):
        now = time.time()
        return {"moos_time": now, "real_time": now, "warp": 1, "community": "survey", "active_vname": "",
                "db_connected": True, "survey": True, "mhash": "", "iteration": 0}

    def snapshot(self):
        return {"type": "snapshot", "status": self.status(), "vehicles": [], "geo": [], "scope": {},
                "contexts": [], "dash_state": {},
                "appcast_tree": {"type": "appcast_tree", "nodes": [], "procs": {}},
                "realm_channels": {"type": "realm_channels", "nodes": [], "channels": {}, "clusters": []},
                "oplog": self.hub.oplog_list(), "clients": self.hub.client_summaries(),
                "survey": self.survey.to_dict()}

    def handle(self, cmd):
        ctype = cmd.get("type")
        if ctype == "snapshot":
            self.hub.publish(self.snapshot(), to=cmd.get("client"))
        elif ctype == "survey":
            err = self.survey.apply(cmd)
            if err:
                self.hub.publish({"type": "error", "message": f"survey: {err}"}, to=cmd.get("client"))
            else:
                self.hub.publish(self.survey.to_dict())

    def run(self):
        self.server.start()
        if not self.server.started.wait(5.0) or self.server.error:
            sys.stderr.write(f"uMOOS_C2 --survey: web server failed on {self.cfg.web_bind}:{self.port}: "
                             f"{self.server.error or 'timeout'}\n")
            return 1
        url = f"http://localhost:{self.port}/"
        print(f"uMOOS_C2 survey: {url}")
        for w in self.warnings:
            print(f"  warning: {w}")
        if self.cfg.open_browser and not os.environ.get("UMC2_NO_BROWSER"):
            threading.Thread(target=lambda: webbrowser.open(url, new=2), daemon=True).start()
        signal.signal(signal.SIGINT, lambda *_: setattr(self, "running", False))
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        last = 0.0
        while self.running:
            for cmd in self.hub.pop_commands():
                self.handle(cmd)
            now = time.time()
            if now - last >= 1.0:
                self.hub.publish({"type": "frame", "status": self.status()})
                last = now
            time.sleep(0.05)
        self.server.stop()
        return 0
