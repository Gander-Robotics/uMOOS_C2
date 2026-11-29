# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Tracked variables: what a dash control follows and what a graph series plots.

A descriptor is config fields, not a mini-language:

    source=NAV_SPEED                                    a plain variable: its number or string
    source=SURVEY_UPDATE, sub_var=width                 one k=v field of a string variable
    source=special@NODE_REPORT, sub_var=SPD, name=abe   a registered special: a variable carrying one
                                                        record per instance, keyed by a field (NAME)

The parser branches on `special@` and only then expects sub_var and name;
plain lines never look for them. name=active follows the active vehicle.
Specials are a registry with NODE_REPORT as the first entry. Values are
resolved here, once, on the server; the browser only sees the resolved value
under the descriptor's key.
"""

import re
from dataclasses import dataclass

VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")


@dataclass(frozen=True)
class Special:
    key_field: str              # the field that names the instance


SPECIALS = {"NODE_REPORT": Special(key_field="NAME")}


@dataclass(frozen=True)
class Tracked:
    var: str
    sub_var: str = ""
    special: str = ""           # registered kind; "" for a plain variable
    name: str = ""              # the instance of a special: a vehicle name, or "active"

    def key(self):
        """Canonical label: NAV_SPEED, SURVEY_UPDATE.width, NODE_REPORT[abe].SPD"""
        k = self.var
        if self.special:
            k += f"[{self.name}]"
        if self.sub_var:
            k += "." + self.sub_var
        return k

    def to_dict(self):
        return {"var": self.var, "sub_var": self.sub_var, "special": self.special, "name": self.name}

    @classmethod
    def from_dict(cls, d):
        var = str(d.get("var", "")).strip()
        return cls(var, str(d.get("sub_var", "")), str(d.get("special", "")), str(d.get("name", ""))) if var else None


def parse_tracked(fields):
    """
    fields: {"source": ..., "sub_var": ..., "name": ...} as written on the
    config line. Returns (Tracked, None) or (None, reason).
    """
    src = str(fields.get("source") or "").strip()
    sub = str(fields.get("sub_var") or "").strip()
    name = str(fields.get("name") or "").strip()
    if not src:
        return None, "source= missing"
    if src.lower().startswith("special@"):
        kind = src[len("special@"):].strip().upper()
        if kind not in SPECIALS:
            return None, f"unknown special {kind}; known: {', '.join(SPECIALS)}"
        if not sub:
            return None, f"special@{kind} needs sub_var="
        if not name:
            return None, f"special@{kind} needs name= (an instance, or active)"
        if not VAR_RE.match(sub):
            return None, f"bad sub_var {sub}"
        return Tracked(kind, sub, kind, name), None
    if not VAR_RE.match(src):
        return None, f"bad variable name {src}"
    if name:
        return None, "name= only applies to special@ sources"
    if sub and not VAR_RE.match(sub):
        return None, f"bad sub_var {sub}"
    return Tracked(src, sub), None


def _typed(text):
    s = text.strip()
    try:
        return float(s)
    except ValueError:
        return s


def resolve(tracked, msg, active_vname=""):
    """
    The value msg carries for the descriptor: a float when the text is a
    number, else the string; None when the message carries nothing for it
    (another instance, field absent, wrong type).
    """
    from umoos_c2.kv import kv_items
    if msg.is_double():
        return None if (tracked.sub_var or tracked.special) else float(msg.double())
    if not msg.is_string():
        return None
    text = msg.string()
    if not tracked.sub_var and not tracked.special:
        return _typed(text)
    fields = {k.lower(): v for k, v in kv_items(text) if k}
    if tracked.special:
        want = active_vname if tracked.name.lower() == "active" else tracked.name
        if not want or fields.get(SPECIALS[tracked.special].key_field.lower(), "").lower() != want.lower():
            return None
    v = fields.get(tracked.sub_var.lower())
    return None if v is None else _typed(v)
