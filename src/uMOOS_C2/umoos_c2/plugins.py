# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Where uDashFast plugins come from, and how a new one is started.

A plugin is <name>.py with one DashPlugin subclass. uMOOS_C2 looks for it,
first match wins:

  1. <mission dir>/plugins/              one-off panels kept with a mission
  2. <tree>/lib/umoos_c2_plugins/        for every <tree>/bin on PATH, the
                                         same rule pAntler uses to find apps
  3. umoos_c2/plugins/                   panels that ship with uMOOS_C2

`uMOOS_C2 --GenDashPlugin Name [author]` writes <name>/ with the plugin and
a CMakeLists.txt that copies it into the tree's lib/umoos_c2_plugins/ on
every build.
"""

import datetime
import os
import re

from umoos_c2.dash_plugin import PluginError

TREE_SUBDIR = os.path.join("lib", "umoos_c2_plugins")
BUILTIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugins")
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "dash_plugin")


def search_dirs(mission_dir, path=None):
    dirs = [os.path.join(mission_dir, "plugins")] if mission_dir else []
    for d in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        d = os.path.abspath(os.path.expanduser(d)) if d else ""
        if os.path.basename(d) == "bin":
            dirs.append(os.path.join(os.path.dirname(d), TREE_SUBDIR))
    dirs.append(BUILTIN_DIR)
    return [d for d in dict.fromkeys(dirs) if os.path.isdir(d)]


def find_plugin(name, mission_dir, path=None):
    """(file, [shadowed files]) for a plugin name; PluginError when nothing has it."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name or ""):
        raise PluginError(f"plugin name {name!r} is not a Python module name")
    dirs = search_dirs(mission_dir, path)
    hits = [f for f in (os.path.join(d, name + ".py") for d in dirs) if os.path.isfile(f)]
    if not hits:
        raise PluginError(f"plugin {name!r} not found in: {', '.join(dirs) or '(no plugin directories)'}")
    return hits[0], hits[1:]


def list_plugins(mission_dir, path=None):
    """[(name, file, shadowed)] for every plugin visible from mission_dir, in search order."""
    seen = {}
    for d in search_dirs(mission_dir, path):
        for f in sorted(os.listdir(d)):
            name, ext = os.path.splitext(f)
            if ext == ".py" and not name.startswith("_"):
                seen.setdefault(name, []).append(os.path.join(d, f))
    return [(n, files[0], files[1:]) for n, files in seen.items()]


def snake_case(name):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    return re.sub(r"\W", "_", s).lower()


def gen_dash_plugin(class_name, author="", out_root=None):
    """Write <snake_name>/{<snake_name>.py, CMakeLists.txt} from the templates. Returns the directory."""
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", class_name or ""):
        raise PluginError(f"{class_name!r}: give the plugin as a CamelCase class name, e.g. LawnmowerSurvey")
    name = snake_case(class_name)
    out_dir = os.path.join(out_root or os.getcwd(), name)
    if os.path.exists(out_dir):
        raise PluginError(f"{name}/ already exists")
    subs = {"{{CLASS}}": class_name, "{{NAME}}": name, "{{AUTHOR}}": author or "the plugin's author",
            "{{YEAR}}": str(datetime.date.today().year),
            "{{TITLE}}": re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", class_name)}
    os.makedirs(out_dir)
    for tmpl, out in (("plugin.py.tmpl", name + ".py"), ("CMakeLists.txt.tmpl", "CMakeLists.txt")):
        with open(os.path.join(TEMPLATE_DIR, tmpl)) as f:
            text = f.read()
        for k, v in subs.items():
            text = text.replace(k, v)
        with open(os.path.join(out_dir, out), "w") as f:
            f.write(text)
    return out_dir
