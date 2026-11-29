<p align="center">
  <img src="assets/logo/umoos_c2-banner.gif" alt="uMOOS_C2" width="100%">
</p>

# uMOOS_C2

A browser C2 console for MOOS-IvP. It reads pMarineViewer configuration
blocks unchanged and serves the map, appcasts, realmcasts, buttons,
contexts, the command folio, uDashFast controls and uGraphViz graphs to any
browser on the network: laptops, tablets and phones. Built on
[pymoos2](https://pypi.org/project/pymoos2/).

Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander
Robotics, Inc. Licensed under the GNU AGPL v3 or later with the uMOOS_C2
plugin exception (see `LICENSE`): plugins are exempt from the AGPL and may
be licensed under any terms, open or closed. The plugin interface, the
example plugin and the plugin templates are MIT-licensed. Changes to
uMOOS_C2 itself stay under the AGPL, including when a modified version is
served to others over a network.

## Intent

uMOOS_C2 is an intellectual descendant of pMarineViewer, part of MOOS-IvP
by Dr. Michael Benjamin at MIT. It reimplements much of pMarineViewer's
behavior, configuration, and ideas, within pymoos2. While nearly all of its code
is new, two files are derived from MOOS-IvP and credited in NOTICE: the
vehicle outlines (`shapes.json`, from `lib_marineview`) and the map
projection (`geodesy.js`, ported from `MOOSGeodesy`). It exists to add
capabilities that were impractical to build in C++ and FLTK or by forking
pMarineViewer, including at least:

1. Dynamic map rendering and a wider choice of map layers, with no GeoTIFF
   files required.
2. uDashFast: custom C2 dashboards that are quick to build.
3. uGraphViz: better real-time graphs and visualization of an agent's state.
4. Remote monitoring and C2 from any client that can reach the server over
   a network.

It is open under the AGPL in the spirit of the work it builds on.

## Layout

```
README.md  LICENSE  NOTICE  CONTRIBUTING.md
AGENTS.md                  instructions for AI coding agents: plugins and changes
docs/                      install, run, configure, network, uDashFast, uGraphViz, plugins
assets/logo/               logo (SVG + PNG: banner (and animated GIF), wordmark, with code background, plain, transparent mark)
CMakeLists.txt  build.sh  clean.sh
src/uMOOS_C2/              the app: umoos_c2/ (package), tools/, tests/, README.md
src/dash_plugins/          example plugin (lawnmower_survey)
missions/                  example missions 01-03 and check_headless.py
bin/  lib/                 build output (bin/uMOOS_C2, lib/umoos_c2_plugins/)
```

## Setup

Requirements: MOOS-IvP built and on `PATH`; Python with pymoos2, FastAPI,
uvicorn, websockets and Pillow (for example `~/dev/moos/venv`).

```
cd ~/dev/moos
git clone https://github.com/Gander-Robotics/uMOOS_C2.git
cd uMOOS_C2 && ./build.sh
```

Add the tree to `~/.zshrc` with the other MOOS trees:

```
PATH=$PATH:~/dev/moos/uMOOS_C2/bin
```

If an older tree also built a `bin/uMOOS_C2`, remove that launcher so it
cannot shadow this one.

The build finds pymoos2 in the active virtualenv, `../venv`, or `python3` on
`PATH`; `PYMOOS2_PYTHON=<python> ./build.sh` picks one explicitly.

## Use

In a mission, replace `pMarineViewer` with `uMOOS_C2` in the Antler list
and the `ProcessConfig` block; the existing block works as it is. The
viewer is at `http://localhost:8800`. Other devices observe until unlocked
with the operator password (default `takecontrol!`, set
`operator_password` in the block). Full documentation: [`docs/`](docs/README.md).
Example missions: `missions/README`.

## Plugins

`uMOOS_C2 --GenDashPlugin Name` writes a plugin and its CMake file
([`docs/plugins.md`](docs/plugins.md) walks through one). Plugins
are found in the mission's `plugins/` folder, in
`<tree>/lib/umoos_c2_plugins/` for every tree whose `bin` is on `PATH`, and
in `umoos_c2/plugins/`. A plugin can live in your own repository and stay
yours, under any license. `--GenDashPlugin` writes it with your name and
an MIT header you can change.

## Tests

```
cd src/uMOOS_C2 && python -m pytest tests
cd missions && python check_headless.py      # needs MOOS-IvP on PATH
```
