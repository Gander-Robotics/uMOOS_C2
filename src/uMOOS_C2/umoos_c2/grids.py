# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Convex search grids: VIEW_GRID specs and VIEW_GRID_DELTA updates.

Cells are the lattice squares over the polygon's bounding box that touch the
polygon, numbered column by column from the low x, low y corner. Updates
address cells by that number, so the numbering has to match the publisher's.
"""

import math

from pymoos2.core.strutil import is_number
from pymoos2.dtos.geometry.XYObject import XYObject

_LATTICES = {}
_LATTICE_CACHE_SIZE = 16


def _bite(text, sep):
    head, found, tail = text.partition(sep)
    return head.strip(), tail.strip() if found else ""


def _convex_sign(pts):
    """+1 or -1 for a convex polygon's winding, 0 if it is not convex."""
    n = len(pts)
    sign = 0
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        cx, cy = pts[(i + 2) % n]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if cross:
            s = 1 if cross > 0 else -1
            if sign and s != sign:
                return 0
            sign = s
    return sign


def _touches(xlo, xhi, ylo, yhi, pts, sign):
    """True if the closed cell and the closed convex polygon share a point."""
    corners = ((xlo, ylo), (xhi, ylo), (xhi, yhi), (xlo, yhi))
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        if all(sign * ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) < 0 for x, y in corners):
            return False
    return True


def _lattice(pts, size):
    """(xlow, ylow, nx, ny, cols, rows), or None when the box is smaller than a cell."""
    key = (tuple(pts), size)
    if key in _LATTICES:
        return _LATTICES[key]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    xlow, ylow = min(xs), min(ys)
    xlen, ylen = max(xs) - xlow, max(ys) - ylow
    if xlen < size or ylen < size:
        return None
    nx = int(math.floor(xlen / size)) + (1 if xlen - math.floor(xlen / size) * size > 0 else 0)
    ny = int(math.floor(ylen / size)) + (1 if ylen - math.floor(ylen / size) * size > 0 else 0)
    sign = _convex_sign(pts)
    cols, rows = [], []
    for i in range(nx):
        for j in range(ny):
            x, y = i * size + xlow, j * size + ylow
            if _touches(x, x + size, y, y + size, pts, sign):
                cols.append(i)
                rows.append(j)
    result = (xlow, ylow, nx, ny, cols, rows)
    if len(_LATTICES) >= _LATTICE_CACHE_SIZE:
        _LATTICES.pop(next(iter(_LATTICES)))
    _LATTICES[key] = result
    return result


class ConvexGrid(XYObject):
    KIND = "grid"

    def _init_fields(self):
        self.x0 = self.y0 = self.cell_size = 0.0
        self.nx = self.ny = 0
        self.cols, self.rows = [], []
        self.cell_vars = []
        self.init_vals = []
        self.vals = []
        self.min_limit, self.max_limit = {}, {}

    def valid(self):
        return bool(self.cols)

    def _set(self, ix, cix, value):
        if ix >= len(self.cols) or cix >= len(self.cell_vars):
            return
        if cix in self.max_limit:
            value = min(value, self.max_limit[cix])
        if cix in self.min_limit:
            value = max(value, self.min_limit[cix])
        self.vals[cix][ix] = value

    def _limits(self, entries, into):
        for entry in entries:
            parts = entry.split(":")
            for var, value in zip(parts[0::2], parts[1::2]):
                if var.strip() in self.cell_vars and is_number(value):
                    into[self.cell_vars.index(var.strip())] = float(value)

    def apply_delta(self, mode, updates):
        """Applies all updates or none. A blank variable means the first one."""
        resolved = []
        for ix, var, value in updates:
            cix = 0 if not var else (self.cell_vars.index(var) if var in self.cell_vars else -1)
            if cix < 0 or ix < 0 or ix >= len(self.cols):
                return False
            resolved.append((ix, cix, value))
        for ix, cix, value in resolved:
            if mode == "delta":
                self.vals[cix][ix] += value
            elif mode == "replace":
                self.vals[cix][ix] = value
        return True

    def scale(self):
        """Color range of the first variable: its limits, else the cells that have left their initial value."""
        if 0 in self.min_limit and 0 in self.max_limit:
            return self.min_limit[0], self.max_limit[0]
        changed = [v for v in self.vals[0] if v != self.init_vals[0]]
        if not changed:
            return self.init_vals[0], self.init_vals[0]
        return min(changed), max(changed)


def parse_grid(spec):
    """A ConvexGrid from a VIEW_GRID spec; invalid (valid() False) on a bad spec."""
    grid = ConvexGrid()
    pts, size, init_val = [], 10.0, 0.0
    cell_vars, init_vals, cells, mins, maxs = [], [], [], [], []
    rest = spec.strip()
    while rest:
        left, rest = _bite(rest, "=")
        if left == "pts":
            body, rest = _bite(rest, "}")
            if not body.startswith("{") or (rest and not rest.startswith(",")):
                return grid
            rest = rest[1:].strip()
            for vertex in body[1:].split(":"):
                coords = vertex.split(",")
                if len(coords) < 2 or not is_number(coords[0].strip()) or not is_number(coords[1].strip()):
                    return grid
                pts.append((float(coords[0]), float(coords[1])))
            continue
        right, rest = _bite(rest, ",")
        if left == "cell_size":
            if not is_number(right) or float(right) <= 0:
                return grid
            size = float(right)
        elif left == "init_val":
            if not is_number(right):
                return grid
            init_val = float(right)
        elif left == "cell_vars":
            parts = right.split(":")
            for var, value in zip(parts[0::2], parts[1::2]):
                if not var or not is_number(value):
                    return grid
                cell_vars.append(var)
                init_vals.append(float(value))
        elif left == "cell":
            cells.append(right)
        elif left == "cell_min":
            mins.append(right)
        elif left == "cell_max":
            maxs.append(right)
        else:
            grid.set_param(left, right)

    if len(pts) < 3 or not _convex_sign(pts):
        return grid
    lattice = _lattice(pts, size)
    if lattice is None:
        return grid
    grid.x0, grid.y0, grid.nx, grid.ny, grid.cols, grid.rows = lattice
    grid.cell_size = size
    grid.cell_vars = cell_vars or ["v"]
    grid.init_vals = init_vals or [init_val]
    grid.vals = [[v] * len(grid.cols) for v in grid.init_vals]
    grid._limits(mins, grid.min_limit)
    grid._limits(maxs, grid.max_limit)
    for entry in cells:
        parts = entry.split(":")
        if not parts[0].isdigit():
            continue
        ix = int(parts[0])
        for var, value in zip(parts[1::2], parts[2::2]):
            if var in grid.cell_vars and is_number(value):
                grid._set(ix, grid.cell_vars.index(var), float(value))
    return grid


def parse_delta(text):
    """(label, mode, [(ix, var, value)]) from a VIEW_GRID_DELTA, or None if malformed."""
    label, rest = _bite(text, "@")
    mode = "delta"
    if "@" in rest:
        mode, rest = _bite(rest, "@")
        if mode not in ("delta", "avg", "replace"):
            return None
    updates = []
    for update in filter(None, (u.strip() for u in rest.split(":"))):
        parts = [p.strip() for p in update.split(",")]
        if len(parts) == 2:
            parts.insert(1, "")
        if len(parts) != 3 or not parts[0].isdigit() or not is_number(parts[2]):
            return None
        updates.append((int(parts[0]), parts[1], float(parts[2])))
    if not label or not updates:
        return None
    return label, mode, updates
