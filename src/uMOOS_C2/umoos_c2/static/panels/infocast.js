// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Infocast pane: appcast nodes/procs/cast, realmcast channels and watch
// clusters. Selections are sent to the backend, which turns the union of
// all clients' selections into APPCAST_REQ / REALMCAST_REQ traffic.
import { el } from '../ui.js';

const REALM_FLAGS = [['show_source', 'SRC'], ['show_community', 'COM'], ['show_subscriptions', 'SUBS'],
                     ['show_masked', 'MASK'], ['wrap', 'WRAP'], ['trunc', 'TRUNC'], ['utc', 'UTC']];

export class Infocast {
  constructor(store, net) {
    this.store = store; this.net = net;
    this.root = document.getElementById('infocast');
    this.nodesEl = document.getElementById('ic-nodes');
    this.procsEl = document.getElementById('ic-procs');
    this.castEl = document.getElementById('ic-cast');
    this.flagsEl = document.getElementById('ic-flags');
    this.pane = 'appcast';
    this.mode = 'events';
    this.node = ''; this.proc = ''; this.cluster = ''; this.clusterVar = '';
    this.visible = false;
    this.flags = Object.assign({}, store.config().realm_flags);
    const cfg = store.config();
    if (cfg.realmcast_channel) {
      const [a, b] = cfg.realmcast_channel.split(':');
      if ((cfg.watch_clusters || []).some(w => w.key === a)) { this.cluster = a; this.clusterVar = b || ''; }
      else { this.realmNode = a; this.realmProc = b || ''; }
    }
    this.root.querySelectorAll('[data-pane]').forEach(b => b.addEventListener('click', () => this.setPane(b.dataset.pane)));
    this.root.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => this.setMode(b.dataset.mode)));
    this.renderFlags();
    store.on('tree', () => this.renderLists());
    store.on('realm', () => this.renderLists());
    store.on('appcast', (ac) => { if (this.pane === 'appcast' && ac.node === this.node && ac.proc === this.proc) this.renderCast(); this.renderLists(); });
    store.on('realmcast', (rc) => { if (this.pane === 'realm' && rc.node === this.node && rc.proc === this.proc) this.renderCast(); });
    store.on('watch', () => { if (this.pane === 'realm' && this.cluster) this.renderCast(); this.renderLists(); });
    store.on('snapshot', () => { this.renderLists(); this.renderCast(); });
    if (cfg.appcast_viewable && window.innerWidth > 800 && !document.body.classList.contains('touch')) this.show();   // touch devices start with the map
  }

  show() { this.visible = true; this.root.classList.remove('hidden'); document.getElementById('btn-infocast').classList.add('active'); this.renderLists(); this.renderCast(); this.sendSelection(); }
  hide() { this.visible = false; this.root.classList.add('hidden'); document.getElementById('btn-infocast').classList.remove('active'); this.sendSelection(); }
  toggle() { this.visible ? this.hide() : this.show(); }
  togglePane() { this.setPane(this.pane === 'appcast' ? 'realm' : 'appcast'); }

  setPane(pane) {
    this.pane = pane;
    this.root.querySelectorAll('[data-pane]').forEach(b => b.classList.toggle('active', b.dataset.pane === pane));
    this.flagsEl.classList.toggle('hidden', pane !== 'realm');
    this.renderLists(); this.renderCast(); this.sendSelection();
  }
  toggleFlag(key) { this.flags[key] = !this.flags[key]; this.renderFlags(); this.sendSelection(); }

  setMode(mode) {
    this.mode = mode;
    this.root.querySelectorAll('[data-mode]').forEach(b => b.classList.toggle('active', b.dataset.mode === mode));
    this.sendSelection();
  }

  sendSelection() {
    const sel = { type: 'select', pane: this.visible ? this.pane : null, mode: this.mode,
                  node: this.node, proc: this.proc, cluster: this.pane === 'realm' ? this.cluster : '',
                  cluster_var: this.pane === 'realm' ? this.clusterVar : '', flags: this.flags };
    this.net.send(sel);
  }

  renderFlags() {
    this.flagsEl.innerHTML = '';
    for (const [key, label] of REALM_FLAGS) {
      const b = el('button', { text: label, class: this.flags[key] ? 'on' : '' });
      b.addEventListener('click', () => { this.flags[key] = !this.flags[key]; this.renderFlags(); this.sendSelection(); });
      this.flagsEl.append(b);
    }
  }

  // ---------------------------------------------------------------- lists
  renderLists() {
    if (!this.visible) return;
    if (this.pane === 'appcast') this.renderAppcastLists(); else this.renderRealmLists();
  }

  table(headers, rows, onRow) {
    const t = el('table');
    t.append(el('tr', {}, headers.map(h => el('th', { text: h }))));
    for (const r of rows) {
      const tr = el('tr', { class: (r.sel ? 'sel ' : '') + (r.stale ? 'stale' : '') });
      r.cells.forEach((c, i) => tr.append(el('td', { text: c, class: r.classes ? (r.classes[i] || '') : '' })));
      tr.addEventListener('click', () => onRow(r));
      t.append(tr);
    }
    return t;
  }

  renderAppcastLists() {
    const tree = this.store.tree;
    const nodes = tree.nodes || [];
    if (!this.node && nodes.length) this.node = nodes[0].node;
    const now = this.store.moosNow();
    const vc = this.store.config().vehicles;
    const rows = nodes.map(n => {
      const v = this.store.vehicles.get(n.node);
      const stale = v && (now - v.recv_time) > vc.stale_report_thresh;
      return { key: n.node, sel: n.node === this.node, stale, cells: [n.node, n.ac, n.cw, n.rw],
               classes: ['', '', n.cw ? 'cw' : '', n.rw ? 'rw' : ''] };
    });
    this.nodesEl.innerHTML = '';
    this.nodesEl.append(this.table(['Node', 'AC', 'CW', 'RW'], rows, (r) => { this.node = r.key; this.proc = ''; this.renderLists(); this.renderCast(); this.sendSelection(); this.syncActive(r.key); }));
    const procs = (tree.procs || {})[this.node] || [];
    if ((!this.proc || !procs.some(p => p.proc === this.proc)) && procs.length) this.proc = procs[0].proc;
    const prow = procs.map(p => ({ key: p.proc, sel: p.proc === this.proc, cells: [p.proc, p.ac, p.cw, p.rw],
                                   classes: ['', '', p.cw ? 'cw' : '', p.rw ? 'rw' : ''] }));
    this.procsEl.innerHTML = '';
    this.procsEl.append(this.table(['App', 'AC', 'CW', 'RW'], prow, (r) => { this.proc = r.key; this.renderLists(); this.renderCast(); this.sendSelection(); }));
  }

  syncActive(node) {
    if (this.store.vehicles.has(node) && this.store.isOperator()) this.net.send({ type: 'set_active', vname: node });
  }

  renderRealmLists() {
    const rc = this.store.realmChannels;
    const nodes = rc.nodes || [];
    if (this.realmNode && nodes.some(n => n.node === this.realmNode)) { this.node = this.realmNode; this.proc = this.realmProc; this.realmNode = null; }
    if (!this.cluster && !this.node && nodes.length) this.node = nodes[0].node;
    const rows = nodes.map(n => ({ key: n.node, kind: 'node', sel: !this.cluster && n.node === this.node, cells: [n.node, n.rc] }));
    for (const c of rc.clusters || []) rows.push({ key: c.key, kind: 'cluster', sel: this.cluster === c.key, cells: ['≡ ' + c.key, c.updates] });
    this.nodesEl.innerHTML = '';
    this.nodesEl.append(this.table(['Node / cluster', 'RC'], rows, (r) => {
      if (r.kind === 'cluster') { this.cluster = r.key; this.clusterVar = ''; }
      else { this.cluster = ''; this.node = r.key; this.proc = ''; }
      this.renderLists(); this.renderCast(); this.sendSelection();
    }));
    this.procsEl.innerHTML = '';
    if (this.cluster) {
      const c = (rc.clusters || []).find(x => x.key === this.cluster);
      const vars = c ? c.vars : [];
      const w = this.store.watch[this.cluster];
      const vrows = [{ key: '', sel: !this.clusterVar, cells: ['(all)', ''] }].concat(vars.map(v => ({
        key: v, sel: v === this.clusterVar, cells: [v, w && w.by_var && w.by_var[v] ? w.by_var[v].length : 0] })));
      this.procsEl.append(this.table(['Variable', 'Nodes'], vrows, (r) => { this.clusterVar = r.key; this.renderLists(); this.renderCast(); this.sendSelection(); }));
    } else {
      const chans = (rc.channels || {})[this.node] || [];
      if ((!this.proc || !chans.includes(this.proc)) && chans.length) this.proc = chans[0];
      const prow = chans.map(p => ({ key: p, sel: p === this.proc, cells: [p, (this.store.realmCasts.get(this.node + '|' + p) || {}).count || ''] }));
      this.procsEl.append(this.table(['Channel', ''], prow, (r) => { this.proc = r.key; this.renderLists(); this.renderCast(); this.sendSelection(); }));
    }
  }

  // ---------------------------------------------------------------- cast text
  renderCast() {
    if (!this.visible) return;
    let text = '';
    if (this.pane === 'appcast') {
      const ac = this.store.appcast(this.node, this.proc);
      text = ac ? (ac.formatted || formatAppcast(ac)) : (this.node ? `waiting for ${this.proc || 'an appcast'} on ${this.node}…` : 'no appcasts yet');
    } else if (this.cluster) {
      text = formatWatch(this.store.watch[this.cluster], this.cluster, this.clusterVar);
    } else {
      const rc = this.store.realmCasts.get(this.node + '|' + this.proc);
      text = rc ? rc.messages : (this.node ? `waiting for realmcast ${this.node}:${this.proc}…` : 'no realmcast channels yet');
    }
    this.castEl.textContent = text;
  }
}

export function formatAppcast(ac) {
  const lines = [];
  const warn = `${ac.config_warnings.length}/${ac.run_warning_total}`;
  const title = `${ac.proc} ${ac.node}`;
  const iter = `(${ac.iter})`;
  const pad = Math.max(1, 62 - warn.length - title.length - iter.length);
  lines.push('='.repeat(62), title + ' '.repeat(pad) + warn + iter, '='.repeat(62));
  if (ac.config_warnings.length) { lines.push(`Configuration Warnings: ${ac.config_warnings.length}`); ac.config_warnings.forEach((w, i) => lines.push(` [${i + 1} of ${ac.config_warnings.length}]: ${w}`)); lines.push(''); }
  if (ac.run_warning_total) { lines.push(`Runtime Warnings: ${ac.run_warning_total}`); for (const w of ac.run_warnings) lines.push(` [${w.count}]: ${w.text}`); lines.push(''); }
  lines.push(ac.messages || '');
  if (ac.events.length) { lines.push('='.repeat(67), `Most Recent Events (${ac.events.length}):`, '='.repeat(67)); lines.push(...[...ac.events].reverse()); }
  return lines.join('\n');
}

function formatWatch(w, key, variable) {
  if (!w) return `watch cluster ${key}: waiting for WATCHCAST…`;
  const pad = (s, n) => String(s === undefined || s === null ? '' : s).padEnd(n);
  const out = [];
  if (variable) {
    const rows = (w.by_var && w.by_var[variable]) || [];
    out.push(`${pad('Node', 10)} ${pad('Time', 10)} ${pad('Source', 16)} ${pad('Comm', 10)} Value`);
    out.push('-'.repeat(70));
    for (const r of rows) out.push(`${pad(r.node, 10)} ${pad(r.time === null ? '-' : Number(r.time).toFixed(2), 10)} ${pad(r.src, 16)} ${pad(r.comm, 10)} ${r.value}`);
  } else {
    const widths = w.vars.map(v => Math.max(v.length, ...w.rows.map(r => String(r[v] || '').slice(0, 40).length)));
    out.push(pad('node', 10) + ' ' + w.vars.map((v, i) => pad(v, widths[i])).join(' '));
    out.push('-'.repeat(Math.min(120, 11 + widths.reduce((a, b) => a + b + 1, 0))));
    for (const r of w.rows) out.push(pad(r.node, 10) + ' ' + w.vars.map((v, i) => pad(String(r[v] || '').slice(0, 40), widths[i])).join(' '));
  }
  out.push('', `${w.updates || 0} updates`);
  return out.join('\n');
}
