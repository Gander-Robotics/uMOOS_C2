# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
k=v string editing for merge posts.

A behavior update such as a lawnmower spec has to be reposted whole:
`points=format=lawnmower,label=A,x=91,y=-135,width=250,...`. A dash slider
that only owns `width` therefore reposts the last full value of the variable
with that one field replaced. KVMemory remembers recent values of variables
by the set of keys each carried, so the base for a merge is the newest value
that has every field about to be replaced (a `speed=1.5` post to the same
variable never becomes the base for a `width=` edit).
"""

from umoos_c2.config import split_fields

KEEP_PER_VAR = 20


def kv_items(text):
    """[(key or None, value-or-token)] for a comma list, keeping unknown tokens."""
    items = []
    for tok in split_fields(str(text)):
        if "=" in tok:
            k, v = tok.split("=", 1)
            items.append((k.strip(), v.strip()))
        else:
            items.append((None, tok))
    return items


def kv_keys(text):
    return {k.lower() for k, _ in kv_items(text) if k}


def merge_kv(base, updates):
    """
    The base string with every key in `updates` replaced (case-insensitive
    key match, base order kept) and new keys appended. Both are k=v comma lists.
    """
    ups = [(k, v) for k, v in kv_items(updates) if k]
    upd = {k.lower(): (k, v) for k, v in ups}
    out, done = [], set()
    for k, v in kv_items(base):
        if k is None:
            out.append(v)
        elif k.lower() in upd:
            out.append(f"{k}={upd[k.lower()][1]}")
            done.add(k.lower())
        else:
            out.append(f"{k}={v}")
    for k, v in ups:
        if k.lower() not in done:
            out.append(f"{k}={v}")
            done.add(k.lower())
    return ",".join(out)


class KVMemory:
    """Recent k=v values per variable, newest last, bounded per variable."""

    def __init__(self, keep=KEEP_PER_VAR):
        self.keep = keep
        self._vals = {}      # var -> [(keys, text)]

    def record(self, var, value):
        if not isinstance(value, str) or "=" not in value:
            return False
        keys = kv_keys(value)
        if not keys:
            return False
        lst = self._vals.setdefault(var, [])
        lst.append((keys, value))
        del lst[:-self.keep]
        return True

    def base_for(self, var, keys):
        """Newest value of var carrying every key in keys, else None."""
        want = {k.lower() for k in keys}
        for ks, text in reversed(self._vals.get(var, [])):
            if want <= ks:
                return text
        return None

    def latest(self, var):
        lst = self._vals.get(var)
        return lst[-1][1] if lst else None
