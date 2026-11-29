# Install

## Requirements

- MOOS-IvP built and on `PATH` (`MOOSDB`, `pAntler`, `nsplug` and the
  apps your missions run).
- Python 3 with pymoos2, FastAPI, uvicorn, websockets and Pillow. Tested
  with Python 3.12 on macOS and 3.14 on Ubuntu.
- CMake 3.10 or newer.
- A browser on any device that will view the map. Nothing is installed on
  those devices.
- Internet access the first time an area is viewed, for basemap tiles.
  After that the area works offline (see [Offline maps](#offline-maps)).

## Python environment

A virtual environment next to the MOOS trees is the simplest setup; the
build finds it on its own.

```
cd ~/dev/moos
python3 -m venv venv
venv/bin/pip install pymoos2 fastapi uvicorn websockets pillow
```

## Build

```
cd ~/dev/moos
git clone https://github.com/Gander-Robotics/uMOOS_C2.git
cd uMOOS_C2 && ./build.sh
```

The build writes:

```
bin/uMOOS_C2                 the launcher
lib/umoos_c2_plugins/        the example plugin (lawnmower_survey)
```

The build looks for a Python that can import pymoos2 in this order: the
active virtual environment, `../venv` (next to this repository), then
`python3` on `PATH`. To choose one explicitly:

```
PYMOOS2_PYTHON=/path/to/python ./build.sh
```

If none of them has pymoos2, the build stops and names the interpreter it
tried.

`bin/uMOOS_C2` is a short shell script that runs the package in place with
the interpreter found at build time. Nothing is copied or compiled, so
pulling new source takes effect without a rebuild. Rebuild when the
interpreter changes or a plugin in a tree changes (plugins are copied into
`lib/umoos_c2_plugins/` by the build).

## Add it to PATH

Add the tree to `~/.zshrc` (or `~/.bashrc`) with your other MOOS trees:

```
PATH=$PATH:~/dev/moos/uMOOS_C2/bin
```

pAntler finds `uMOOS_C2` on `PATH` like any MOOS app. uMOOS_C2 also uses
`PATH` to find plugins: for every `<tree>/bin` on `PATH` it looks in
`<tree>/lib/umoos_c2_plugins/`, so a tree's plugins are found as soon as
that tree is on `PATH` (see [plugins.md](plugins.md)).

If another tree also has a `bin/uMOOS_C2`, remove it so it cannot shadow
this one. `which -a uMOOS_C2` lists every copy.

## Check the install

```
uMOOS_C2 --version
uMOOS_C2 --help
uMOOS_C2 --survey --origin=42.358456,-71.087589
```

The last command starts the map with no MOOSDB and opens it in the
browser at `http://localhost:8800`. Ctrl+C stops it.

Then run a full mission:

```
cd ~/dev/moos/uMOOS_C2/missions/02_c2_single
./launch.sh 4
```

The tests:

```
cd ~/dev/moos/uMOOS_C2/src/uMOOS_C2 && python -m pytest tests
cd ~/dev/moos/uMOOS_C2/missions && python check_headless.py      # runs missions 02, 03 and 01 headless
```

## Launcher settings

| Environment variable | Effect |
|---|---|
| `PYMOOS2_PYTHON_OVERRIDE` | Run with this Python instead of the one found at build time |
| `PYMOOS2_LAUNCH_LOG` | Append the app's stderr to this file. pAntler discards stderr, so this is where a crash at startup shows up |
| `UMC2_NO_BROWSER=1` | Do not open a browser at startup (same as `open_browser = false`) |

## Offline maps

The uMOOS_C2 server fetches basemap tiles, not the browsers, and caches
every tile it serves under `~/.cache/umoos_c2/tiles/`. Browse the
operating area once at the zoom levels you need while the shoreside
machine has internet access. In the field, tablets and phones on a
hotspot with no internet still get those tiles from the cache.

## Updating

```
cd ~/dev/moos/uMOOS_C2
git pull
./build.sh
```

## Removing

Delete the repository folder, the `PATH` line, and optionally
`~/.cache/umoos_c2/` (tile and image cache) and `/tmp/umoos_c2/` (graph
history).
