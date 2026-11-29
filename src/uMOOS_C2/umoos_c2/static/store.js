// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Client-side state and a tiny event bus. Everything the panels and the map
// render comes from here; the WebSocket handler calls apply().
export class Store {
  constructor() {
    this.listeners = new Map();
    this.hello = null;
    this.role = 'observer';
    this.clientId = '';
    this.status = null;
    this.statusRecv = 0;         // performance.now()/1000 when status arrived
    this.vehicles = new Map();   // name -> vehicle dict (+ trail array)
    this.geo = new Map();        // id -> geo dict
    this.scope = new Map();      // var -> entry
    this.appcasts = new Map();   // node -> Map(proc -> cast)
    this.tree = { nodes: [], procs: {} };
    this.realmChannels = { nodes: [], channels: {}, clusters: [] };
    this.realmCasts = new Map(); // node|proc -> cast
    this.watch = {};             // key -> {vars, rows, by_var}
    this.oplog = [];
    this.clients = [];
    this.history = new Map();    // series key -> {t: [], v: []} (MOOS time, value)
    this.historyT0 = 0;
    this.historyRetention = 0;
    this.contexts = [];
    this.dashState = {};         // plugin panel id -> {values, preview, status}
    this.selection = { pane: null, node: '', proc: '', mode: 'events', cluster: '', cluster_var: '', flags: {} };
    this.activeVname = '';
    this.layers = {};
    this.ready = false;
    this.lastFrameRecv = 0;
    this.survey = null;          // survey shapes and origin (survey.py)
  }

  on(evt, fn) { (this.listeners.get(evt) || this.listeners.set(evt, []).get(evt)).push(fn); return fn; }
  emit(evt, data) { for (const fn of this.listeners.get(evt) || []) fn(data); }

  moosNow() {
    if (!this.status) return 0;
    const dt = performance.now() / 1000 - this.statusRecv;
    return this.status.moos_time + dt * (this.status.warp || 1);
  }

  config() { return this.hello ? this.hello.config : null; }

  apply(msg) {
    switch (msg.type) {
      case 'hello':
        this.hello = msg; this.role = msg.role; this.clientId = msg.client_id;
        this.contexts = msg.config.contexts || [];
        this.layers = Object.assign({}, msg.config.layers || {});
        this.selection.flags = Object.assign({}, msg.config.realm_flags || {});
        this.emit('hello', msg);
        break;
      case 'snapshot':
        this._status(msg.status);
        this.vehicles.clear();
        for (const v of msg.vehicles) { v.trail = v.trail || []; this.vehicles.set(v.name, v); }
        this.geo.clear();
        for (const g of msg.geo) this.geo.set(g.id, g);
        this.scope.clear();
        for (const [k, e] of Object.entries(msg.scope || {})) this.scope.set(k, e);
        this.contexts = msg.contexts || this.contexts;
        this.dashState = msg.dash_state || {};
        this.tree = msg.appcast_tree || this.tree;
        this.realmChannels = msg.realm_channels || this.realmChannels;
        if (msg.appcasts) for (const ac of msg.appcasts) this._storeAppcast(ac);
        if (msg.watch) this.watch = msg.watch;
        this.oplog = msg.oplog || [];
        this.clients = msg.clients || [];
        if (msg.survey) this.survey = msg.survey;
        this.ready = true;
        this.emit('snapshot', msg); this.emit('vehicles'); this.emit('geo'); this.emit('scope');
        this.emit('tree'); this.emit('realm'); this.emit('oplog'); this.emit('contexts'); this.emit('status');
        this.emit('dash_state', Object.keys(this.dashState));
        if (msg.survey) this.emit('survey');
        break;
      case 'frame':
        this._status(msg.status);
        this.lastFrameRecv = performance.now();
        if (msg.vehicles) {
          for (const v of msg.vehicles) {
            const old = this.vehicles.get(v.name);
            const trail = old ? old.trail : [];
            if (!old || old.report_time !== v.report_time) trail.push([v.report_time, v.lat, v.lon]);
            if (trail.length > 5000) trail.splice(0, trail.length - 5000);
            v.trail = trail;
            this.vehicles.set(v.name, v);
          }
          this.emit('vehicles');
        }
        if (msg.geo_upsert || msg.geo_remove) {
          for (const g of msg.geo_upsert || []) this.geo.set(g.id, g);
          for (const id of msg.geo_remove || []) this.geo.delete(id);
          this.emit('geo');
        }
        if (msg.scope) {
          for (const [k, e] of Object.entries(msg.scope)) { if (e === null) this.scope.delete(k); else this.scope.set(k, e); }
          this.emit('scope');
        }
        if (msg.dash_state) {
          Object.assign(this.dashState, msg.dash_state);
          this.emit('dash_state', Object.keys(msg.dash_state));
        }
        if (msg.series) {
          for (const [k, s] of Object.entries(msg.series)) {
            let h = this.history.get(k);
            if (!h) { h = { t: [], v: [] }; this.history.set(k, h); }
            for (let i = 0; i < s.t.length; i++) { h.t.push(s.t[i]); h.v.push(s.v[i]); }
            if (h.t.length > 20000) { h.t.splice(0, h.t.length - 20000); h.v.splice(0, h.v.length - 20000); }
          }
          this.emit('history');
        }
        this.emit('frame');
        break;
      case 'vehicle_remove':
        this.vehicles.delete(msg.name); this.emit('vehicles'); break;
      case 'appcast':
        this._storeAppcast(msg.cast, msg.formatted); this.emit('appcast', msg.cast); break;
      case 'appcast_tree':
        this.tree = msg; this.emit('tree'); break;
      case 'realm':
        this.realmCasts.set(msg.cast.node + '|' + msg.cast.proc, msg.cast); this.emit('realmcast', msg.cast); break;
      case 'realm_channels':
        this.realmChannels = msg; this.emit('realm'); break;
      case 'watch':
        this.watch[msg.key] = { vars: msg.vars, rows: msg.rows, by_var: msg.by_var, updates: msg.updates };
        this.emit('watch', msg.key); break;
      case 'oplog':
        this.oplog.push(msg.entry); if (this.oplog.length > 200) this.oplog.shift(); this.emit('oplog', msg.entry); break;
      case 'clients':
        this.clients = msg.clients; this.emit('clients'); break;
      case 'config_update':
        if (msg.contexts) { this.contexts = msg.contexts; this.emit('contexts'); } break;
      case 'control':
        this.emit('control', msg); break;
      case 'history_snapshot':
        this.historyT0 = msg.t0; this.historyRetention = msg.retention;
        for (const [k, s] of Object.entries(msg.series || {})) this.history.set(k, { t: s.t.slice(), v: s.v.slice() });
        this.historyCatalog = msg.catalog || [];
        this.emit('history'); break;
      case 'role':
        this.role = msg.role;
        if (this.hello) {
          if (msg.operator_url) this.hello.operator_url = msg.operator_url;
          else if (msg.role !== 'operator') delete this.hello.operator_url;
        }
        this.emit('role', msg); break;
      case 'survey':
        this.survey = msg; this.emit('survey'); break;
      case 'error':
        this.emit('error', msg); break;
      default:
        break;
    }
  }

  _status(st) {
    if (!st) return;
    this.status = st; this.statusRecv = performance.now() / 1000;
    if (st.active_vname !== undefined) this.activeVname = st.active_vname;
    this.emit('status');
  }

  _storeAppcast(ac, formatted) {
    if (!this.appcasts.has(ac.node)) this.appcasts.set(ac.node, new Map());
    if (formatted) ac.formatted = formatted;
    this.appcasts.get(ac.node).set(ac.proc, ac);
  }

  appcast(node, proc) { const m = this.appcasts.get(node); return m ? m.get(proc) : null; }
  activeVehicle() { return this.vehicles.get(this.activeVname) || null; }
  isOperator() { return this.role === 'operator'; }
}
