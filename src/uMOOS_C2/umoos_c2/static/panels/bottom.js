// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// The strip under the map, in the spirit of pMarineViewer's bottom panel:
// a row of labeled readout boxes for the active vehicle, a scope line with
// a variable menu, and the user buttons.
import { el, copyText } from '../ui.js';
import { fmt } from '../geodesy.js';

const CELLS = [['VName', 'name'], ['Type', 'type'], ['X(m)', 'x'], ['Y(m)', 'y'], ['Lat', 'lat'], ['Lon', 'lon'],
               ['Spd', 'spd'], ['Hdg', 'hdg'], ['Dep(m)', 'dep'], ['Age(s)', 'age'], ['Mode', 'mode']];

export class Bottom {
  constructor(store, net, side) {
    this.store = store; this.net = net; this.side = side;
    this.cells = {};
    const wrap = document.getElementById('readout-cells');
    wrap.innerHTML = '';
    for (const [label, key] of CELLS) {
      const out = el('output', { text: '—' });
      this.cells[key] = out;
      wrap.append(el('span', { class: 'ro-cell ro-' + key }, [el('label', { text: label }), out]));
    }
    this.line = document.getElementById('vehicle-line');
    this.sel = document.getElementById('scope-var');
    this.sTime = document.getElementById('scope-time');
    this.sSrc = document.getElementById('scope-src');
    this.sVal = document.getElementById('scope-val');
    this.sel.addEventListener('change', () => { try { localStorage.setItem('umc2.scopevar', this.sel.value); } catch (e) {} this.renderScope(); });
    this.sVal.addEventListener('click', () => copyText(this.sVal.title || this.sVal.textContent));
    const open = () => { const v = store.activeVehicle(); if (v) side.showInspector({ type: 'vehicle', vehicle: v }); };
    this.line.addEventListener('click', open); wrap.addEventListener('click', open);
    store.on('vehicles', () => this.renderVehicle());
    store.on('status', () => this.renderVehicle());
    store.on('scope', () => this.renderScope());
    store.on('snapshot', () => this.renderScope());
    setInterval(() => this.renderVehicle(), 750);
    this.renderVehicle(); this.renderScope();
  }

  renderVehicle() {
    const v = this.store.activeVehicle();
    if (!v) {
      for (const k in this.cells) this.cells[k].textContent = '—';
      this.line.textContent = this.store.vehicles.size ? 'no active vehicle: click one' : 'no vehicles';
      return;
    }
    const age = this.store.moosNow() - v.recv_time;
    const dep = v.dep === null || v.dep === undefined ? '—' : fmt(v.dep, 1);
    const vals = { name: v.name, type: v.type, x: fmt(v.x, 1), y: fmt(v.y, 1), lat: v.lat.toFixed(6), lon: v.lon.toFixed(6),
                   spd: fmt(v.spd, 2), hdg: fmt(v.hdg, 1), dep, age: fmt(age, 0), mode: v.mode || '' };
    for (const k in vals) this.cells[k].textContent = vals[k];
    this.cells.age.classList.toggle('stale', age > this.store.config().vehicles.stale_report_thresh);
    this.line.innerHTML = `<b>${v.name}</b> <span class="mono">${v.type}  hdg ${fmt(v.hdg, 1)}  spd ${fmt(v.spd, 1)}` +
      `${dep !== '—' ? '  dep ' + dep : ''}  x ${fmt(v.x, 1)} y ${fmt(v.y, 1)}  age ${fmt(age, 0)}s</span>`;
  }

  renderScope() {
    const vars = [...this.store.scope.keys()].sort();
    document.getElementById('scope-row').classList.toggle('hidden', vars.length === 0);
    if (!vars.length) return;
    let want = this.sel.value;
    if (!want) { try { want = localStorage.getItem('umc2.scopevar') || ''; } catch (e) {} }
    const have = [...this.sel.options].map(o => o.value);
    if (have.length !== vars.length || have.some((v, i) => v !== vars[i])) {
      this.sel.innerHTML = '';
      for (const v of vars) this.sel.append(el('option', { value: v, text: v }));
    }
    this.sel.value = vars.includes(want) ? want : vars[0];
    const e = this.store.scope.get(this.sel.value);
    this.sTime.textContent = e && e.time !== null && e.time !== undefined ? Number(e.time).toFixed(2) : '';
    this.sSrc.textContent = e && e.source ? `${e.source}${e.community ? '@' + e.community : ''}` : '';
    const val = e && e.value !== null && e.value !== undefined ? String(e.value) : '—';
    this.sVal.textContent = val.length > 240 ? val.slice(0, 240) + '…' : val;
    this.sVal.title = val;
  }
}
