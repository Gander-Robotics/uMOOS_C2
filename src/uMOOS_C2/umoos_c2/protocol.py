# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
The seam between the MOOS thread and the web server thread.

The MOOS thread owns the world and produces frames; it calls Hub.publish(),
which hops onto the server's asyncio loop and fans the frame out to every
client's bounded queue. Browsers send commands; the server puts them on a
thread-safe queue that the MOOS app drains each iterate. Roles are decided
here too: localhost is an operator, everyone else observes unless they
present the operator token.
"""

import asyncio
import collections
import ipaddress
import itertools
import json
import queue
import re
import secrets
import socket
import subprocess
import threading
import time

ROLE_OPERATOR = "operator"
ROLE_OBSERVER = "observer"

# Message types a client may send, by the role it needs.
OPERATOR_ONLY = {"click", "button", "action", "cmd", "poke", "clear", "center", "trail_reset",
                 "set_active", "add_context", "dash", "dash_plugin", "pointer", "survey"}
ANY_ROLE = {"select", "scope_add", "scope_remove", "watch", "unwatch", "view", "snapshot", "ping",
            "label", "history_sub", "history_unsub"}
# Handled on the server thread; they change the session, not the world.
SESSION_ONLY = {"label", "ping", "unlock", "lock", "device"}

CLIENT_QUEUE_SIZE = 64
# Easy to say and type on a tablet; missions set their own with operator_password.
DEFAULT_OPERATOR_PASSWORD = "takecontrol!"
OPLOG_SIZE = 200


def is_local_address(host):
    if not host:
        return False
    if host in ("localhost", "::1", "127.0.0.1"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_loopback
    return False


def local_addresses():
    """
    Every address this machine answers on, so a browser on the same box is
    an operator whichever of its own addresses it typed (the appcast shows
    the LAN one). Best effort: DNS for the hostname, the default-route
    address, then the OS interface listing.
    """
    ips = {"127.0.0.1", "::1", "localhost"}
    try:
        for _, _, _, _, sa in socket.getaddrinfo(socket.gethostname(), None):
            ips.add(str(sa[0]).split("%")[0])
    except OSError:
        pass
    for probe in ("10.255.255.255", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((probe, 1))
            ips.add(s.getsockname()[0])
            s.close()
        except OSError:
            pass
    for cmd in (["ip", "-o", "addr"], ["ifconfig"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for m in re.finditer(r"inet6? ([0-9a-fA-F.:]+)", out):
            ips.add(m.group(1).split("%")[0])
        break
    return ips


def _bare(host):
    h = (host or "").split("%")[0]
    return h[7:] if h.startswith("::ffff:") else h


class ClientSession:
    _ids = itertools.count(1)

    def __init__(self, websocket, host, role, label=""):
        self.id = f"c{next(ClientSession._ids)}"
        self.ws = websocket
        self.host = host
        self.role = role
        self.label = label or f"{role}@{host}"
        self.queue = asyncio.Queue(maxsize=CLIENT_QUEUE_SIZE)
        self.connected_at = time.time()
        self.last_seen = self.connected_at
        self.needs_snapshot = True
        self.dropped_frames = 0
        self.sent = 0
        self.user_agent = ""
        self.device = {}

    def can(self, msg_type):
        if msg_type in ANY_ROLE:
            return True
        if msg_type in OPERATOR_ONLY:
            return self.role == ROLE_OPERATOR
        return False

    def to_dict(self):
        return {"id": self.id, "host": self.host, "role": self.role, "label": self.label,
                "connected_at": self.connected_at, "sent": self.sent, "dropped": self.dropped_frames,
                "device": self.device, "user_agent": self.user_agent}

    def set_device(self, d):
        """What the browser reports about itself (layout.js); kept small and plain."""
        if not isinstance(d, dict):
            return
        out = {}
        for k in ("kind", "dock"):
            if isinstance(d.get(k), str):
                out[k] = d[k][:16]
        for k in ("forced", "portrait", "coarse"):
            out[k] = bool(d.get(k))
        for k in ("touch_points", "dpr"):
            if isinstance(d.get(k), (int, float)):
                out[k] = d[k]
        for k in ("screen", "viewport"):
            v = d.get(k)
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
                out[k] = [int(v[0]), int(v[1])]
        self.device = out


class Hub:
    """Shared between the MOOS thread (producer of frames, consumer of commands) and the server."""

    def __init__(self, operator_token="", allow_remote_operators=True, local_ips=None, local_operator="host"):
        self.loop = None
        self.local_ips = set(local_ips or [])
        self.local_operator = local_operator    # host: any address of this machine; loopback: 127.0.0.1 only; none
        self.clients = {}                     # id -> ClientSession (loop thread owns)
        self.commands = queue.Queue()         # browser -> MOOS thread
        self.oplog = collections.deque(maxlen=OPLOG_SIZE)
        self.operator_token = operator_token or DEFAULT_OPERATOR_PASSWORD
        self.token_from_config = bool(operator_token)
        self.allow_remote_operators = allow_remote_operators
        self._lock = threading.Lock()
        self._client_cache = []               # snapshot of client dicts for the MOOS thread
        self.stats = {"frames": 0, "dropped": 0}

    # --- roles ---

    def is_local(self, host):
        """Does this connection come from the machine running the app, under the configured policy?"""
        if self.local_operator == "none":
            return False
        if is_local_address(host):
            return True
        return self.local_operator == "host" and _bare(host) in self.local_ips

    def role_for(self, host, token):
        if self.is_local(host):
            return ROLE_OPERATOR
        if self.allow_remote_operators and token and secrets.compare_digest(token, self.operator_token):
            return ROLE_OPERATOR
        return ROLE_OBSERVER

    def try_unlock(self, session, password):
        """
        Promote a session to operator. Local sessions need no password; remote
        ones need the configured operator password, and only while remote
        operators are allowed. The point is to stop accidental taps, not to
        resist an attacker on the same network.
        """
        if self.is_local(session.host):
            ok = True
        else:
            ok = (self.allow_remote_operators and bool(password)
                  and secrets.compare_digest(str(password), self.operator_token))
        if ok:
            session.role = ROLE_OPERATOR
            self._refresh_cache()
            self.log_op(session, "unlock", "", "")
        else:
            self.log_op(session, "unlock", "", "", accepted=False,
                        reason="bad password" if self.allow_remote_operators else "remote operators disabled")
        return ok

    def lock(self, session):
        session.role = ROLE_OBSERVER
        self._refresh_cache()
        self.log_op(session, "lock", "", "")

    # --- server-thread side ---

    def attach_loop(self, loop):
        self.loop = loop

    def add_client(self, session):
        self.clients[session.id] = session
        self._refresh_cache()
        return session

    def remove_client(self, session):
        self.clients.pop(session.id, None)
        self._refresh_cache()
        self.commands.put({"type": "_disconnect", "client": session.id})

    def _refresh_cache(self):
        with self._lock:
            self._client_cache = [c.to_dict() for c in self.clients.values()]

    def submit(self, session, msg):
        """A command from a browser; validated for role here, executed on the MOOS thread."""
        mtype = msg.get("type", "")
        session.last_seen = time.time()
        if not session.can(mtype):
            self.log_op(session, mtype, msg.get("var", ""), msg.get("value", ""), accepted=False,
                        reason="read-only" if session.role != ROLE_OPERATOR else "unknown message")
            return False
        msg = dict(msg)
        msg["client"] = session.id
        msg["client_label"] = session.label
        msg["client_role"] = session.role
        self.commands.put(msg)
        return True

    def _dispatch(self, data, to):
        for client in list(self.clients.values()):
            if to is not None and client.id != to:
                continue
            try:
                client.queue.put_nowait(data)
                client.sent += 1
            except asyncio.QueueFull:
                client.dropped_frames += 1
                self.stats["dropped"] += 1
                client.needs_snapshot = True
                try:
                    client.queue.get_nowait()
                    client.queue.put_nowait(data)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    # --- MOOS-thread side ---

    def publish(self, frame, to=None):
        """Send a frame (dict) to all clients, or to one client id."""
        if self.loop is None or self.loop.is_closed():
            return
        data = json.dumps(frame, separators=(",", ":"), default=_json_default)
        self.stats["frames"] += 1
        self.loop.call_soon_threadsafe(self._dispatch, data, to)

    def pop_commands(self, limit=200):
        out = []
        while len(out) < limit:
            try:
                out.append(self.commands.get_nowait())
            except queue.Empty:
                break
        return out

    def client_summaries(self):
        with self._lock:
            return list(self._client_cache)

    def client_count(self):
        with self._lock:
            return len(self._client_cache)

    def log_op(self, session, mtype, var, value, accepted=True, reason=""):
        entry = {"time": time.time(), "client": session.id if session else "",
                 "label": session.label if session else "", "type": mtype, "var": var,
                 "value": value if isinstance(value, (int, float, str)) else str(value),
                 "accepted": accepted, "reason": reason}
        self.oplog.append(entry)
        self.publish({"type": "oplog", "entry": entry})
        return entry

    def oplog_list(self):
        return list(self.oplog)


def _json_default(o):
    if isinstance(o, (set, frozenset, collections.deque)):
        return list(o)
    if hasattr(o, "to_dict"):
        return o.to_dict()
    return str(o)
