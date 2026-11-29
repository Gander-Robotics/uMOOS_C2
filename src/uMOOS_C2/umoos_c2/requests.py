# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Appcast and realmcast request scheduling.

pMarineViewer asks for appcasts every 2 s whether or not anyone looks.
uMOOS_C2 asks for exactly what connected browsers are viewing: the union of
their (node, proc) selections, plus the cheap run-warning sweep, and nothing
at all when no client is connected.
"""

from pymoos2.casts.realmcast import build_appcast_req, build_realmcast_req

APPCAST_PERIOD = 2.0        # real seconds between appcast request rounds
REALM_PERIOD = 1.0
APPCAST_DURATION = 3.0      # MOOS seconds each request stays alive on the producer
REALM_DURATION = 3.0
CLUSTER_FORCE_SECS = 30.0   # ask for a full WATCHCAST refresh for this long after selecting
DISCOVERY_DURATION = 2.0    # real seconds a newly seen node is asked to cast; scaled by the time warp
DISCOVERY_TRIES = 5         # rounds a node is asked before it is given up as not appcasting


class Selection:
    __slots__ = ("pane", "node", "proc", "mode", "cluster", "cluster_var", "flags", "since")

    def __init__(self):
        self.pane = None             # "appcast", "realm" or None (pane hidden)
        self.node = ""
        self.proc = ""
        self.mode = "events"         # events, streaming, paused
        self.cluster = ""
        self.cluster_var = ""
        self.flags = {}
        self.since = 0.0

    def to_dict(self):
        return {"pane": self.pane, "node": self.node, "proc": self.proc, "mode": self.mode,
                "cluster": self.cluster, "cluster_var": self.cluster_var}


class RequestScheduler:
    def __init__(self, app_name, community, client_tag="umc2"):
        self.app_name = app_name
        self.community = community
        self.client_tag = client_tag
        self.selections = {}         # client_id -> Selection
        self.next_appcast = 0.0
        self.next_realm = 0.0
        self.known_nodes = set()
        self.known_procs = set()     # (node, proc)
        self.pending = {}            # node -> discovery rounds sent, until its first appcast arrives
        self.next_discovery = 0.0
        self.stats = {"appcast_reqs": 0, "realm_reqs": 0}
        self.default_flags = {}

    # --- selections ---

    FIELDS = ("pane", "node", "proc", "mode", "cluster", "cluster_var", "flags")

    def update(self, client_id, now=0.0, **changes):
        """Apply the given selection fields (a key present with None clears it)."""
        sel = self.selections.get(client_id)
        if sel is None:
            sel = Selection()
            self.selections[client_id] = sel
        changed = False
        for attr, val in changes.items():
            if attr not in self.FIELDS:
                continue
            if attr == "pane" and val in ("", "none", "off"):
                val = None
            if attr == "mode" and val not in ("events", "streaming", "paused"):
                val = "events"
            if attr == "flags":
                val = dict(val or {})
            if attr in ("node", "proc", "cluster", "cluster_var") and val is None:
                val = ""
            if getattr(sel, attr) != val:
                setattr(sel, attr, val)
                changed = True
        if changed:
            sel.since = now
            self.next_appcast = 0.0
            self.next_realm = 0.0
        return sel

    def drop(self, client_id):
        self.selections.pop(client_id, None)

    def summary(self):
        return {cid: s.to_dict() for cid, s in self.selections.items()}

    # --- discovery ---

    def note_node(self, node, warp=1.0):
        """
        Request posts for a node seen for the first time (a node report or a
        first appcast). Every app on it is asked with thresh=any so the node
        shows up with all its processes even when nothing is wrong. The ask is
        repeated by tick() until the node answers: the request duration is in
        MOOS seconds, so under a time warp one short ask can expire before a
        slow-ticking app has iterated once, and after that the periodic rounds
        only ask for run warnings, which a healthy vehicle never has.
        """
        if node in self.known_nodes:
            return []
        self.known_nodes.add(node)
        self.pending[node] = 0
        return self._discovery_posts(node, warp)

    def note_proc(self, node, proc):
        self.known_procs.add((node, proc))
        self.pending.pop(node, None)

    def _discovery_posts(self, node, warp):
        self.pending[node] = self.pending.get(node, 0) + 1
        duration = DISCOVERY_DURATION * max(1.0, float(warp or 1.0))
        return self._appcast_posts(node, "all", duration, f"{self.app_name}:{self.community}:new", "any")

    # --- periodic ---

    def tick(self, now_real, warp=1.0):
        """All request posts due now, as (var, value) pairs."""
        posts = []
        if self.pending and now_real >= self.next_discovery:
            for node in list(self.pending):
                if self.pending[node] >= DISCOVERY_TRIES:
                    del self.pending[node]
                    continue
                posts += self._discovery_posts(node, warp)
            self.next_discovery = now_real + APPCAST_PERIOD
        if not self.selections:
            return posts
        if now_real >= self.next_appcast:
            posts += self._appcast_round()
            self.next_appcast = now_real + APPCAST_PERIOD
        if now_real >= self.next_realm:
            posts += self._realm_round(now_real)
            self.next_realm = now_real + REALM_PERIOD
        return posts

    def _appcast_posts(self, node, app, duration, key, thresh):
        body = build_appcast_req(node, app, duration, key, thresh)
        self.stats["appcast_reqs"] += 1
        posts = [("APPCAST_REQ", body)]
        suffix = "ALL" if node == "all" else node.upper()
        posts.append((f"APPCAST_REQ_{suffix}", body))
        return posts

    def _appcast_round(self):
        posts = []
        pairs = set()
        any_events = False
        any_streaming = False
        for sel in self.selections.values():
            if sel.pane != "appcast" or sel.mode == "paused":
                continue
            if sel.mode == "streaming":
                any_streaming = True
            else:
                any_events = True
                if sel.node and sel.proc:
                    pairs.add((sel.node, sel.proc))
        tag = f"{self.app_name}:{self.community}"
        if any_streaming:
            posts += self._appcast_posts("all", "all", APPCAST_DURATION, tag, "any")
        else:
            for node, proc in sorted(pairs):
                posts += self._appcast_posts(node, proc, APPCAST_DURATION, f"{tag}:{node}:{proc}", "any")
            if any_events:
                posts += self._appcast_posts("all", "all", APPCAST_DURATION, f"{tag}gen", "run_warning")
        return posts

    def _realm_round(self, now_real):
        posts = []
        channels = {}
        clusters = {}
        for sel in self.selections.values():
            if sel.pane != "realm" or sel.mode == "paused":
                continue
            flags = dict(self.default_flags)
            flags.update(sel.flags)
            if sel.cluster:
                key = (sel.cluster, sel.cluster_var)
                force = (now_real - sel.since) < CLUSTER_FORCE_SECS
                clusters[key] = (flags, force or clusters.get(key, (None, False))[1])
            elif sel.node and sel.proc:
                channels[(sel.node, sel.proc)] = flags
        for (node, proc), flags in sorted(channels.items()):
            body = build_realmcast_req(self.client_tag, REALM_DURATION, channel=proc, **flags)
            var = "REALMCAST_REQ" if node == self.community else f"REALMCAST_REQ_{node.upper()}"
            posts.append((var, body))
            self.stats["realm_reqs"] += 1
        return posts

    def cluster_posts(self, now_real, cluster_vars_by_key):
        """REALMCAST_REQ_ALL posts for selected clusters; cluster_vars_by_key maps key -> [vars]."""
        posts = []
        wanted = {}
        for sel in self.selections.values():
            if sel.pane != "realm" or sel.mode == "paused" or not sel.cluster:
                continue
            variables = [sel.cluster_var] if sel.cluster_var else list(cluster_vars_by_key.get(sel.cluster, []))
            if not variables:
                continue
            force = (now_real - sel.since) < CLUSTER_FORCE_SECS
            key = tuple(variables)
            wanted[key] = wanted.get(key, False) or force
        for variables, force in wanted.items():
            posts.append(("REALMCAST_REQ_ALL", build_realmcast_req(self.client_tag, REALM_DURATION,
                                                                  variables=list(variables), force=force)))
            self.stats["realm_reqs"] += 1
        return posts
