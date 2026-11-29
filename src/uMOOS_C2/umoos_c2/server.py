# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
The HTTP and WebSocket server, run by uvicorn on its own daemon thread.

Routes:
  /                     the viewer page
  /static/...           ES modules, vendored Leaflet, shapes.json
  /ws                   live protocol (see protocol.py)
  /tiles/<src>/z/x/y.png basemap and raster tiles through TileProvider
  /img/<name>.png       background image overlays
  /api/config           hello-time configuration (public)
  /api/state            latest world snapshot as JSON (public)
  /api/clients          connected clients
  /api/oplog            operator log
  /api/poke             POST {var, value}: publish a MOOS variable (operator)
"""

import asyncio
import json
import os
import threading
import time

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from umoos_c2.protocol import ClientSession, ROLE_OPERATOR, is_local_address
from umoos_c2.scene3d import MODEL_TYPES

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TILE_HEADERS = {"Cache-Control": "public, max-age=86400"}
# The page and its modules must never be served from a stale cache: after an
# update, an old script against a new page breaks the app until a hard reload.
# no-cache still allows ETag revalidation, so unchanged files cost a 304.
NO_STORE_HEADERS = {"Cache-Control": "no-cache, must-revalidate"}


class FreshStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers.update(NO_STORE_HEADERS)
        return response


class WebServer:
    """Owns the FastAPI app, the uvicorn thread and the per-client WebSocket tasks."""

    def __init__(self, hub, hello_provider, registry, images, bind="0.0.0.0", port=8800,
                 static_dir=STATIC_DIR, scene_dir="", models=None):
        self.hub = hub
        self.hello_provider = hello_provider      # callable(role) -> dict (thread safe, config only)
        self.registry = registry
        self.images = images                      # name -> ImageLayer
        self.bind = bind
        self.port = port
        self.static_dir = static_dir
        self.scene_dir = scene_dir
        self.models = models
        self.state_json = "{}"                    # refreshed by the MOOS thread
        self._server = None
        self._thread = None
        self.started = threading.Event()
        self.error = None
        self.app = self._build_app()

    # --- lifecycle ---

    def start(self):
        import uvicorn
        config = uvicorn.Config(self.app, host=self.bind, port=self.port, log_level="warning",
                                ws="websockets-sansio", loop="asyncio", lifespan="on",
                                access_log=False)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._run, daemon=True, name="umoos_c2-web")
        self._thread.start()

    def _run(self):
        try:
            self._server.run()
        except Exception as e:
            self.error = str(e)
            self.started.set()

    def stop(self):
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def set_state_json(self, text):
        self.state_json = text

    # --- app ---

    def _build_app(self):
        app = FastAPI(title="uMOOS_C2", docs_url=None, redoc_url=None, openapi_url=None)
        hub = self.hub

        @app.on_event("startup")
        async def _startup():
            hub.attach_loop(asyncio.get_running_loop())
            self.started.set()

        @app.get("/")
        async def index():
            return FileResponse(os.path.join(self.static_dir, "index.html"), headers=NO_STORE_HEADERS)

        @app.get("/api/config")
        async def api_config(request: Request):
            role = hub.role_for(request.client.host if request.client else "",
                                request.query_params.get("token") or request.headers.get("x-operator-token", ""))
            return JSONResponse(self.hello_provider(role))

        @app.get("/api/state")
        async def api_state():
            return Response(self.state_json, media_type="application/json")

        @app.get("/api/clients")
        async def api_clients():
            return JSONResponse(hub.client_summaries())

        @app.get("/api/oplog")
        async def api_oplog():
            return JSONResponse(hub.oplog_list())

        @app.post("/api/poke")
        async def api_poke(request: Request):
            host = request.client.host if request.client else ""
            token = request.query_params.get("token") or request.headers.get("x-operator-token", "")
            role = hub.role_for(host, token)
            if role != ROLE_OPERATOR:
                return JSONResponse({"error": "operator role required"}, status_code=403)
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "json body required"}, status_code=400)
            var = str(body.get("var", "")).strip()
            if not var:
                return JSONResponse({"error": "var required"}, status_code=400)
            session = ClientSession(None, host, role, label=f"api@{host}")
            msg = {"type": "poke", "var": var, "value": body.get("value", ""),
                   "as_string": bool(body.get("as_string", False))}
            hub.submit(session, msg)
            return JSONResponse({"queued": True}, status_code=202)

        @app.get("/tiles/{source}/{z}/{x}/{y}.png")
        async def tile(source: str, z: int, x: int, y: int):
            src = self.registry.get(source)
            if src is None or src.provider is None:
                return Response(status_code=404)
            if z < src.min_zoom or z > src.max_zoom:
                return Response(status_code=404)
            try:
                data = await src.provider.get_tile(z, x, y)
            except Exception:
                data = None
            if not data:
                return Response(status_code=404)
            return Response(data, media_type=src.provider.content_type, headers=TILE_HEADERS)

        @app.get("/img/{name}.png")
        async def image(name: str):
            layer = self.images.get(name)
            if layer is None or not layer.png_path or not os.path.isfile(layer.png_path):
                return Response(status_code=404)
            return FileResponse(layer.png_path, media_type="image/png", headers=TILE_HEADERS)

        @app.get("/models/{ix}.{ext}")
        async def model(ix: int, ext: str):
            path = self.models.path(ix) if self.models else None
            if path is None or not path.lower().endswith("." + ext.lower()):
                return Response(status_code=404)
            return FileResponse(path, media_type=MODEL_TYPES.get("." + ext.lower()), headers=NO_STORE_HEADERS)

        @app.websocket("/ws")
        async def ws_endpoint(websocket: WebSocket):
            await websocket.accept()
            host = websocket.client.host if websocket.client else ""
            token = websocket.query_params.get("token", "")
            label = websocket.query_params.get("label", "")
            role = hub.role_for(host, token)
            session = ClientSession(websocket, host, role, label)
            session.user_agent = (websocket.headers.get("user-agent") or "")[:200]
            hub.add_client(session)
            hello = dict(self.hello_provider(role))
            hello.update({"type": "hello", "client_id": session.id, "role": role, "label": session.label,
                          "local": is_local_address(host), "server_time": time.time()})
            try:
                await websocket.send_text(json.dumps(hello, separators=(",", ":")))
                hub.commands.put({"type": "snapshot", "client": session.id, "client_label": session.label,
                                  "client_role": role})
                sender = asyncio.create_task(self._sender(session))
                try:
                    while True:
                        text = await websocket.receive_text()
                        try:
                            msg = json.loads(text)
                        except ValueError:
                            continue
                        if not isinstance(msg, dict):
                            continue
                        mtype = msg.get("type")
                        if mtype == "label":
                            session.label = str(msg.get("label", ""))[:40] or session.label
                            hub._refresh_cache()
                            continue
                        if mtype == "ping":
                            session.last_seen = time.time()
                            continue
                        if mtype == "device":
                            session.set_device(msg.get("device"))
                            hub._refresh_cache()
                            continue
                        if mtype in ("unlock", "lock"):
                            if mtype == "unlock":
                                ok = hub.try_unlock(session, str(msg.get("password", ""))[:128])
                                if not ok:
                                    await asyncio.sleep(1.0)     # blunt the obvious guessing loop
                            else:
                                hub.lock(session)
                                ok = True
                            try:
                                session.queue.put_nowait(self._role_json(session, ok))
                            except asyncio.QueueFull:
                                session.needs_snapshot = True
                            continue
                        if session.needs_snapshot and mtype != "snapshot":
                            pass
                        hub.submit(session, msg)
                finally:
                    sender.cancel()
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                hub.remove_client(session)

        if os.path.isdir(self.static_dir):
            app.mount("/static", FreshStaticFiles(directory=self.static_dir), name="static")
        if self.scene_dir and os.path.isdir(self.scene_dir):
            app.mount("/scene", FreshStaticFiles(directory=self.scene_dir), name="scene")
        return app

    def _role_json(self, session, ok):
        d = {"type": "role", "role": session.role, "ok": ok}
        if session.role == ROLE_OPERATOR:
            h = self.hello_provider(session.role)
            for k in ("operator_url", "allow_remote_operators"):
                if k in h:
                    d[k] = h[k]
        return json.dumps(d, separators=(",", ":"))

    async def _sender(self, session):
        ws = session.ws
        try:
            while True:
                data = await session.queue.get()
                if session.needs_snapshot and not data.startswith('{"type":"snapshot"'):
                    # a dropped frame means the client's state may have gaps; ask for a fresh snapshot
                    self.hub.commands.put({"type": "snapshot", "client": session.id,
                                           "client_label": session.label, "client_role": session.role})
                    session.needs_snapshot = False
                elif data.startswith('{"type":"snapshot"'):
                    session.needs_snapshot = False
                await ws.send_text(data)
        except (asyncio.CancelledError, WebSocketDisconnect):
            return
        except Exception:
            return
