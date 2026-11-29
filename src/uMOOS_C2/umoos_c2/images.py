# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Background images from pMarineViewer-style tiff_file/image entries.

Each image is resolved like pMarineViewer does (IVP_IMAGE_DIRS, moos-ivp
ivp/data, cwd, the mission directory), its .info gives lat/lon bounds, and
it is served to the browser as a PNG overlay (converted once and cached).
Images larger than TILE_THRESHOLD_PX pixels are tiled through the tile
registry instead, under the source name img_<stem>.
"""

import hashlib
import os
import re

from pymoos2.geodesy.info import find_image, parse_info

from umoos_c2.tiles import CACHE_ROOT

TILE_THRESHOLD_PX = 16_000_000


class ImageLayer:
    def __init__(self, ref):
        self.ref = ref
        self.name = ""
        self.image_path = ""
        self.info_path = ""
        self.info = None
        self.bounds = None
        self.width = 0
        self.height = 0
        self.png_path = ""
        self.tiled = False
        self.tile_source = ""
        self.warnings = []

    def to_dict(self):
        d = {"name": self.name, "ref": self.ref, "file": os.path.basename(self.image_path),
             "bounds": [list(self.bounds[0]), list(self.bounds[1])] if self.bounds else None,
             "width": self.width, "height": self.height, "tiled": self.tiled}
        if self.tiled:
            d["url"] = f"/tiles/{self.tile_source}/{{z}}/{{x}}/{{y}}.png"
        else:
            d["url"] = f"/img/{self.name}.png"
        if self.info:
            d["datum"] = [self.info.datum_lat, self.info.datum_lon]
        return d


def _safe_name(stem):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", stem)


def prepare_image(ref, mission_dir, geodesy, registry, cache_root=CACHE_ROOT):
    """Resolve, georeference and convert one image reference. Never raises."""
    layer = ImageLayer(ref)
    found = find_image(ref, mission_dir=mission_dir)
    if not found:
        layer.warnings.append(f"image '{ref}' not found (looked in IVP_IMAGE_DIRS, ivp/data, cwd, mission dir)")
        return layer
    layer.image_path, layer.info_path = found
    layer.name = _safe_name(os.path.splitext(os.path.basename(layer.image_path))[0])
    layer.info = parse_info(layer.info_path)
    layer.warnings.extend(layer.info.warnings)

    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(layer.image_path) as im:
            layer.width, layer.height = im.size
    except Exception as e:
        layer.warnings.append(f"cannot open image {layer.image_path}: {e}")
        return layer

    if layer.info.style == "legacy":
        layer.bounds = layer.info.bounds(layer.width, layer.height, (geodesy.lat, geodesy.lon))
    else:
        layer.bounds = layer.info.bounds()
    if not layer.bounds:
        layer.warnings.append(f"{os.path.basename(layer.info_path)} does not georeference the image")
        return layer

    if layer.width * layer.height > TILE_THRESHOLD_PX:
        layer.tiled = True
        layer.tile_source = f"img_{layer.name}"
        registry.add_raster(layer.tile_source, layer.image_path, layer.bounds,
                            title=os.path.basename(layer.image_path))
        return layer

    layer.png_path = _png_for(layer.image_path, cache_root, layer)
    return layer


def _png_for(image_path, cache_root, layer):
    """Convert to PNG once; keyed by path, size and mtime."""
    if image_path.lower().endswith(".png"):
        return image_path
    st = os.stat(image_path)
    key = hashlib.sha1(f"{image_path}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
    out_dir = os.path.join(cache_root, "images")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{key}.png")
    if os.path.isfile(out):
        return out
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(image_path) as im:
            im.convert("RGBA").save(out, format="PNG", optimize=False)
    except Exception as e:
        layer.warnings.append(f"cannot convert {image_path} to PNG: {e}")
        return ""
    return out
