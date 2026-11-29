# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import asyncio

from umoos_c2.requests import RequestScheduler, APPCAST_PERIOD, DISCOVERY_TRIES
from umoos_c2.protocol import Hub, ClientSession, is_local_address, ROLE_OPERATOR, ROLE_OBSERVER


def test_scheduler_union_and_silence():
    s = RequestScheduler("uMOOS_C2", "shoreside")
    assert s.tick(100.0) == []                                  # no clients: nothing
    s.update("c1", pane="appcast", node="abe", proc="pHelmIvP", mode="events", now=100.0)
    s.update("c2", pane="appcast", node="abe", proc="pHelmIvP", mode="events", now=100.0)
    s.update("c3", pane="appcast", node="ben", proc="pNodeReporter", mode="events", now=100.0)
    posts = s.tick(100.0)
    vars_ = [v for v, _ in posts]
    assert vars_.count("APPCAST_REQ") == 3 and "APPCAST_REQ_ABE" in vars_ and "APPCAST_REQ_BEN" in vars_
    assert "APPCAST_REQ_ALL" in vars_
    bodies = [b for v, b in posts if v == "APPCAST_REQ"]
    assert any("node=abe,app=pHelmIvP" in b and "thresh=any" in b for b in bodies)
    assert any("node=all,app=all" in b and "thresh=run_warning" in b for b in bodies)
    assert s.tick(100.5) == []                                   # not due yet
    assert s.tick(100.0 + APPCAST_PERIOD) != []
    s.update("c1", pane=None, now=103.0); s.update("c2", pane=None, now=103.0); s.update("c3", pane=None, now=103.0)
    assert s.tick(200.0) == []                                   # panes hidden: silence
    s.update("c1", pane="appcast", mode="streaming", now=300.0)
    posts = s.tick(300.0)
    assert len(posts) == 2 and "node=all,app=all" in posts[0][1] and "thresh=any" in posts[0][1]
    s.drop("c1")
    assert s.tick(400.0) == []


def test_scheduler_realm_and_clusters():
    s = RequestScheduler("uMOOS_C2", "shoreside")
    s.default_flags = {"show_source": True, "wrap": False}
    s.update("c1", pane="realm", node="shoreside", proc="pRealm", mode="events", now=0.0)
    s.update("c2", pane="realm", node="abe", proc="pHelmIvP", mode="events", flags={"wrap": True}, now=0.0)
    posts = s.tick(0.0)
    d = dict(posts)
    assert d["REALMCAST_REQ"] == "client=umc2,duration=3,channel=pRealm"
    assert d["REALMCAST_REQ_ABE"] == "client=umc2,duration=3,wrap,channel=pHelmIvP"
    s.update("c3", pane="realm", cluster="mission", now=10.0)
    cp = s.cluster_posts(11.0, {"mission": ["DEPLOY", "RETURN"]})
    assert cp == [("REALMCAST_REQ_ALL", "client=umc2,duration=3,vars=DEPLOY:RETURN,force")]
    cp = s.cluster_posts(50.0, {"mission": ["DEPLOY", "RETURN"]})
    assert cp == [("REALMCAST_REQ_ALL", "client=umc2,duration=3,vars=DEPLOY:RETURN")]
    s.update("c3", cluster_var="DEPLOY", now=60.0)
    assert s.cluster_posts(61.0, {"mission": ["DEPLOY", "RETURN"]})[0][1].endswith("vars=DEPLOY,force")
    assert s.note_node("abe") and s.note_node("abe") == []


def test_discovery_scales_with_warp_and_retries_until_the_node_answers():
    s = RequestScheduler("uMOOS_C2", "shoreside")
    posts = s.note_node("abe", warp=10)
    assert [v for v, _ in posts] == ["APPCAST_REQ", "APPCAST_REQ_ABE"]
    assert "node=abe,app=all,duration=20" in posts[0][1] and "thresh=any" in posts[0][1]   # 2 real seconds at warp 10
    # nobody is viewing, yet the ask repeats every round until abe's first appcast arrives
    assert [v for v, _ in s.tick(0.0, warp=10)] == ["APPCAST_REQ", "APPCAST_REQ_ABE"]
    assert s.tick(0.5, warp=10) == []
    s.note_proc("abe", "pHelmIvP")
    assert s.tick(0.0 + APPCAST_PERIOD, warp=10) == [] and "abe" not in s.pending
    # a node that never casts is asked DISCOVERY_TRIES times, then left alone
    s.note_node("buoy")
    rounds = 1
    t = 100.0
    while s.tick(t) != []:
        rounds += 1
        t += APPCAST_PERIOD
    assert rounds == DISCOVERY_TRIES and "buoy" not in s.pending


def test_roles():
    hub = Hub(operator_token="secret", allow_remote_operators=True)
    assert is_local_address("127.0.0.1") and is_local_address("::1") and is_local_address("::ffff:127.0.0.1")
    assert not is_local_address("192.168.1.5")
    assert hub.role_for("127.0.0.1", "") == ROLE_OPERATOR
    assert hub.role_for("192.168.1.5", "") == ROLE_OBSERVER
    assert hub.role_for("192.168.1.5", "secret") == ROLE_OPERATOR
    assert hub.role_for("192.168.1.5", "wrong") == ROLE_OBSERVER
    locked = Hub(operator_token="secret", allow_remote_operators=False)
    assert locked.role_for("192.168.1.5", "secret") == ROLE_OBSERVER
    generated = Hub()
    assert generated.operator_token == "takecontrol!" and not generated.token_from_config


def test_hub_submit_enforces_roles_and_queues():
    hub = Hub(operator_token="t")
    loop = asyncio.new_event_loop()
    hub.attach_loop(loop)
    obs = ClientSession(None, "10.0.0.2", ROLE_OBSERVER, "phone")
    op = ClientSession(None, "127.0.0.1", ROLE_OPERATOR, "laptop")
    hub.add_client(obs); hub.add_client(op)
    assert hub.submit(obs, {"type": "select", "pane": "appcast"}) is True
    assert hub.submit(obs, {"type": "click", "context": "station", "lat": 1, "lon": 2}) is False
    assert hub.submit(op, {"type": "click", "context": "station", "lat": 1, "lon": 2}) is True
    cmds = hub.pop_commands()
    assert [c["type"] for c in cmds] == ["select", "click"]
    assert cmds[1]["client"] == op.id and cmds[1]["client_label"] == "laptop"
    rejected = [e for e in hub.oplog_list() if not e["accepted"]]
    assert rejected and rejected[0]["reason"] == "read-only" and rejected[0]["client"] == obs.id
    hub.publish({"type": "frame", "n": 1})
    loop.run_until_complete(asyncio.sleep(0))
    assert obs.queue.qsize() >= 1 and op.queue.qsize() >= 1
    for i in range(200):
        hub.publish({"type": "frame", "n": i})
    loop.run_until_complete(asyncio.sleep(0))
    assert obs.dropped_frames > 0 and obs.needs_snapshot
    hub.remove_client(obs)
    assert hub.pop_commands()[-1] == {"type": "_disconnect", "client": obs.id}
    loop.close()


def test_local_operator_policies():
    lan = {"192.168.1.5", "fe80::1"}
    host = Hub(operator_token="t", local_ips=lan)                       # default: host
    assert host.role_for("192.168.1.5", "") == ROLE_OPERATOR
    assert host.role_for("::ffff:192.168.1.5", "") == ROLE_OPERATOR
    assert host.role_for("fe80::1%en0", "") == ROLE_OPERATOR
    assert host.role_for("192.168.1.9", "") == ROLE_OBSERVER
    loop = Hub(operator_token="t", local_ips=lan, local_operator="loopback")
    assert loop.role_for("127.0.0.1", "") == ROLE_OPERATOR and loop.role_for("192.168.1.5", "") == ROLE_OBSERVER
    none = Hub(operator_token="t", local_ips=lan, local_operator="none")
    assert none.role_for("127.0.0.1", "") == ROLE_OBSERVER and none.role_for("127.0.0.1", "t") == ROLE_OPERATOR
    s = ClientSession(None, "127.0.0.1", ROLE_OBSERVER)
    assert not none.try_unlock(s, "") and none.try_unlock(s, "t")
    assert is_local_address("127.0.0.1")


def test_unlock_and_lock():
    hub = Hub(operator_token="secret", allow_remote_operators=True)
    remote = ClientSession(None, "192.168.1.5", hub.role_for("192.168.1.5", ""))
    assert remote.role == ROLE_OBSERVER
    assert not hub.try_unlock(remote, "nope") and remote.role == ROLE_OBSERVER
    assert not hub.try_unlock(remote, "") and remote.role == ROLE_OBSERVER
    assert hub.try_unlock(remote, "secret") and remote.role == ROLE_OPERATOR
    assert remote.can("click")
    hub.lock(remote)
    assert remote.role == ROLE_OBSERVER and not remote.can("click")
    local = ClientSession(None, "127.0.0.1", ROLE_OPERATOR)
    hub.lock(local)
    assert hub.try_unlock(local, "") and local.role == ROLE_OPERATOR
    closed = Hub(operator_token="secret", allow_remote_operators=False)
    assert not closed.try_unlock(remote, "secret")
    rejected = [e for e in hub.oplog_list() if e["type"] == "unlock" and not e["accepted"]]
    assert len(rejected) == 2 and rejected[0]["reason"] == "bad password"
