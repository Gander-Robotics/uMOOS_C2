# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
3D scene and vehicle model files named in the config.

A scene is a world-box site bundle (a directory with index.html and
meta.json); vehicle models are glTF/GLB files in the asset frame
(+Y up, -Z forward, X starboard, origin at the waterline for surface craft).
Paths may be absolute, start with ~ or $VAR, or be relative to the mission
directory.
"""

import json
import os

MODEL_TYPES = {".glb": "model/gltf-binary", ".gltf": "model/gltf+json"}


def resolve(path, mission_dir):
    p = os.path.expanduser(os.path.expandvars(path))
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(mission_dir, p))


class Scene3D:
    def __init__(self, ref, mission_dir):
        self.ref = ref
        self.dir = ""
        self.title = ""
        self.warnings = []
        if not ref:
            return
        d = resolve(ref, mission_dir)
        if os.path.isfile(d):
            d = os.path.dirname(d)
        if not os.path.isfile(os.path.join(d, "index.html")) or not os.path.isfile(os.path.join(d, "meta.json")):
            self.warnings.append(f"scene3d {ref}: no index.html + meta.json in {d}")
            return
        try:
            with open(os.path.join(d, "meta.json")) as f:
                self.title = json.load(f).get("title", "")
        except (OSError, ValueError) as e:
            self.warnings.append(f"scene3d {ref}: bad meta.json ({e})")
            return
        self.dir = d

    def to_dict(self):
        return {"url": "/scene/index.html", "title": self.title} if self.dir else None


class VehicleModels:
    def __init__(self, specs, mission_dir):
        self.files = []
        self.entries = []
        self.warnings = []
        for spec in specs:
            path = resolve(spec["file"], mission_dir)
            ext = os.path.splitext(path)[1].lower()
            if ext not in MODEL_TYPES:
                self.warnings.append(f"vehicle_model {spec['file']}: not a .glb or .gltf file")
                continue
            if not os.path.isfile(path):
                self.warnings.append(f"vehicle_model {spec['file']}: not found ({path})")
                continue
            ix = len(self.files)
            self.files.append(path)
            e = {k: v for k, v in spec.items() if k != "file"}
            e["url"] = f"/models/{ix}{ext}"
            self.entries.append(e)

    def path(self, ix):
        return self.files[ix] if 0 <= ix < len(self.files) else None
