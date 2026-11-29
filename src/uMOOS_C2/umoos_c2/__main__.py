# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Entry point for uMOOS_C2.

pAntler runs:   uMOOS_C2 <mission.moos> [<alias>]
By hand:        python -m umoos_c2 <mission.moos> [--alias=<name>] [-h|-e|-i|-v]
Plugins:        uMOOS_C2 --GenDashPlugin Name [author] | --plugins | --check-plugin name [k=v ...]
Survey:         uMOOS_C2 --survey [mission.moos] [--origin=lat,lon] [--web=port]
"""

import os
import sys

from pymoos2 import run
from umoos_c2.app import MOOSC2

PROC_NAME = "uMOOS_C2"


def show_help():
    print(
        f"{'=' * 60}\n"
        f"Usage: {PROC_NAME} file.moos [OPTIONS]\n"
        f"{'=' * 60}\n"
        f"\n"
        f"SYNOPSIS:\n"
        f"  {MOOSC2.SYNOPSIS}\n"
        f"\n"
        f"Options:\n"
        f"  --alias=<ProcessName>\n"
        f"      Launch {PROC_NAME} with the given process name.\n"
        f"  --example, -e\n"
        f"      Display example MOOS configuration block.\n"
        f"  --help, -h\n"
        f"      Display this help message.\n"
        f"  --interface, -i\n"
        f"      Display MOOS publications and subscriptions.\n"
        f"  --version, -v\n"
        f"      Display release version.\n"
        f"\n"
        f"uDashFast plugins:\n"
        f"  --GenDashPlugin Name [author]\n"
        f"      Write name/ here: the plugin and a CMakeLists.txt that copies it into\n"
        f"      the tree's lib/umoos_c2_plugins/ on every build.\n"
        f"  --plugins\n"
        f"      List the plugins visible from this directory, in search order.\n"
        f"  --check-plugin name [key=value ...]\n"
        f"      Load a plugin with those settings and print its grid and preview.\n"
        f"\n"
        f"Survey (no MOOSDB):\n"
        f"  --survey [file.moos] [--origin=lat,lon] [--web=port]\n"
        f"      Lay out points, seglists, polygons and circles on the map and copy\n"
        f"      them as MOOS specs, VIEW_* posts, CSV or GeoJSON. The origin comes\n"
        f"      from the mission's LatOrigin/LongOrigin, else --origin, else the\n"
        f"      right-click menu. Nothing is posted or written to disk.\n"
        f"\n"
        f"Note: a second positional argument is taken as the run alias,\n"
        f"      which is how pAntler launches apps."
    )


def show_interface():
    subs = "\n".join(f"  {s}" for s in MOOSC2.SUBSCRIPTIONS)
    pubs = "\n".join(f"  {p}" for p in MOOSC2.PUBLICATIONS)
    print(
        f"{'=' * 60}\n"
        f"Interface for: {PROC_NAME}\n"
        f"{'=' * 60}\n"
        f"\n"
        f"SUBSCRIPTIONS:\n"
        f"{subs}\n"
        f"\n"
        f"PUBLICATIONS:\n"
        f"{pubs}"
    )


def gen_dash_plugin(args):
    from umoos_c2.plugins import gen_dash_plugin as gen
    from umoos_c2.dash_plugin import PluginError
    if not args:
        sys.stderr.write("Usage: uMOOS_C2 --GenDashPlugin Name [author]\n")
        return 2
    try:
        out = gen(args[0], " ".join(args[1:]))
    except PluginError as e:
        sys.stderr.write(f"{PROC_NAME}: {e}\n")
        return 1
    name = os.path.basename(out)
    print(f"Generated {name}/")
    rows = [(f"{name}/{name}.py", "plugin class (edit this)"),
            (f"{name}/CMakeLists.txt", "copies it into lib/umoos_c2_plugins/ on every build")]
    width = max(len(r[0]) for r in rows)
    for path, what in rows:
        print(f"  {path.ljust(width)}  {what}")
    print()
    print("Next steps:")
    print(f"  1. Edit {name}.py: layout() and the handlers")
    print(f"  2. Add to the CMakeLists.txt one level up:  ADD_SUBDIRECTORY({name})")
    print(f"  3. ./build.sh, then in the uMOOS_C2 block:  dash = type=plugin, name={name}")
    print(f"  4. Check it without a mission:  {PROC_NAME} --check-plugin {name}")
    return 0


def list_dash_plugins():
    from umoos_c2.plugins import list_plugins, search_dirs
    dirs = search_dirs(os.getcwd())
    print("Search order:")
    for d in dirs:
        print(f"  {d}")
    found = list_plugins(os.getcwd())
    print()
    if not found:
        print("No plugins found.")
    for name, path, shadowed in found:
        print(f"  {name:24s} {path}")
        for other in shadowed:
            print(f"  {'':24s} (hidden) {other}")
    return 0


def check_dash_plugin(args):
    from umoos_c2.plugins import find_plugin
    from umoos_c2.dash_plugin import Panel, PluginError, Context
    if not args:
        sys.stderr.write("Usage: uMOOS_C2 --check-plugin name [key=value ...]\n")
        return 2
    settings = dict(a.split("=", 1) for a in args[1:] if "=" in a)
    try:
        path, shadowed = find_plugin(args[0], os.getcwd())
        panel = Panel(path, {k.lower(): v for k, v in settings.items()}, Context(app_name=PROC_NAME))
    except PluginError as e:
        sys.stderr.write(f"{PROC_NAME}: {e}\n")
        return 1
    rows, cols = panel.plugin.grid
    print(f"{args[0]}  ({panel.plugin.title or '-'}, {rows}x{cols})  {path}")
    for other in shadowed:
        print(f"  hides {other}")
    for (r, c), item in sorted(panel.items.items()):
        d = item.to_dict()
        what = d.get("text") or d.get("label") or d.get("name") or ""
        extra = ""
        if d.get("name") in panel.values:
            extra = f" = {panel.values[d['name']]!r}"
        if d.get("track"):
            extra += f"  (tracks {d['track']}{', live' if d.get('live') else ''})"
        print(f"  {f'{r}x{c}':6s} {d['kind']:8s} {'x'.join(map(str, item.span)):5s} {what}{extra}")
    print(f"  watches:  {', '.join(panel.variables()) or '-'}")
    print("  preview:  " + panel.preview().replace("\n", "\n            "))
    return 0


def parse_args(argv):
    mission = None
    alias = PROC_NAME
    positionals = []
    for arg in argv:
        if arg in ("--help", "-h"):
            return None, alias, "help"
        if arg in ("--example", "-e"):
            return None, alias, "example"
        if arg in ("--interface", "-i"):
            return None, alias, "interface"
        if arg in ("--version", "-v"):
            return None, alias, "version"
        if arg.startswith("--alias="):
            alias = arg[len("--alias="):]
        elif not arg.startswith("-"):
            positionals.append(arg)
    if positionals:
        mission = positionals[0]
    if len(positionals) > 1:
        alias = positionals[1]
    return mission, alias, None


def survey(args):
    from umoos_c2.survey_app import SurveyApp, parse_origin
    mission, origin, port = "", None, None
    try:
        for arg in args:
            if arg.startswith("--origin="):
                origin = parse_origin(arg[len("--origin="):])
            elif arg.startswith("--web="):
                port = int(arg[len("--web="):])
            elif not arg.startswith("-") and not mission:
                mission = arg
            else:
                raise ValueError(f"unknown argument {arg!r}")
    except ValueError as e:
        sys.stderr.write(f"{PROC_NAME} --survey: {e}\n")
        return 2
    if mission and not os.path.isfile(mission):
        sys.stderr.write(f"{PROC_NAME} --survey: mission file not found: {mission}\n")
        return 2
    return SurveyApp(mission, origin, port).run()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--survey":
        return survey(argv[1:])
    if argv and argv[0] == "--GenDashPlugin":
        return gen_dash_plugin(argv[1:])
    if argv and argv[0] == "--plugins":
        return list_dash_plugins()
    if argv and argv[0] == "--check-plugin":
        return check_dash_plugin(argv[1:])
    mission, alias, action = parse_args(argv)
    if action == "help" or (action is None and mission is None):
        show_help()
        return 0
    if action == "example":
        print(MOOSC2.EXAMPLE_CONFIG)
        return 0
    if action == "interface":
        show_interface()
        return 0
    if action == "version":
        print(f"{PROC_NAME} v{MOOSC2.VERSION} (pymoos2)")
        return 0
    if not os.path.isfile(mission):
        sys.stderr.write(f"{PROC_NAME}: mission file not found: {mission}\n")
        return 2
    run(MOOSC2, alias, mission)
    return 0


if __name__ == "__main__":
    sys.exit(main())
