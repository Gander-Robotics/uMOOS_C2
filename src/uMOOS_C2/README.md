# uMOOS_C2

Browser-based viewer and command console for MOOS-IvP, built on pymoos2.
It replaces pMarineViewer on the shoreside: the backend is a headless MOOS
app that serves a Leaflet map over HTTP and WebSocket, so the GUI runs in
any browser, on the laptop, a phone on the boat, or over VPN.

The documentation is in [`docs/`](../../docs/README.md) at the top of the
repository: install, run, configure, network and roles, uDashFast,
uGraphViz, and writing plugins. This file covers the source layout.

## Files

```
umoos_c2/app.py        MOOS app: subscriptions, mail, request cadence, posts, commands
umoos_c2/config.py     pMarineViewer-compatible configuration
umoos_c2/world.py      vehicles, geometry store, scope; lat/lon conversion and styles
umoos_c2/macros.py     $(...) expansion for contexts, buttons, actions, cmd
umoos_c2/requests.py   APPCAST_REQ / REALMCAST_REQ scheduling from client selections
umoos_c2/protocol.py   hub between the MOOS thread and the web server; roles
umoos_c2/server.py     FastAPI routes and the WebSocket endpoint (uvicorn thread)
umoos_c2/tiles.py      basemap catalog, tile providers, disk cache, raster tiling
umoos_c2/images.py     tiff/.info resolution and conversion
umoos_c2/survey.py     survey shapes (shared by every browser, never posted)
umoos_c2/survey_app.py uMOOS_C2 --survey: the web server and survey store with no MOOSDB
umoos_c2/hashing.py    MISSION_HASH in the moos-ivp format
umoos_c2/dash_plugin.py   uDashFast plugin API: items, DashPlugin, Panel
umoos_c2/plugins.py       plugin search path and --GenDashPlugin
umoos_c2/templates/dash_plugin/   plugin.py and CMakeLists.txt templates
umoos_c2/static/       the browser client (vanilla ES modules, vendored Leaflet 1.9.4)
tools/extract_shapes.py   regenerates static/shapes.json from lib_marineview/Shape_*.h
tools/replay_check.py     checks a recorded mission's X/Y against its LAT/LON
tools/demo_capture.py     renders screenshots and a short video of a synthetic scene
                          (private MOOSDB, headless Chrome via playwright)
tests/                    pytest; test_live_app.py needs MOOSDB on PATH
```

The launcher `bin/uMOOS_C2` is written by CMake (pymoos2 package-app
template). It runs the package in place with the interpreter found at
configure time.

## Tests

```
cd src/uMOOS_C2 && python -m pytest tests
```
