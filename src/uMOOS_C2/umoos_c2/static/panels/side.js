// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// The right-hand panel: scope, commander, poke, operator log, layers, help,
// and the object inspector.
import { el, toast, copyText, fmtAge } from '../ui.js';
import { fmt } from '../geodesy.js';
import { Dash } from './dash.js';
import { GraphViz } from './graphviz.js';
import { currentMode, setMode, themes, activeTheme } from '../theme.js';

const LAYER_LABELS = [['vehicles', 'Vehicles'], ['trails', 'Trails'], ['trails_connect', 'Connect trails'], ['polygon', 'Polygons'],
  ['polygon_labels', 'Polygon labels'], ['seglist', 'Seglists'], ['seglist_labels', 'Seglist labels'], ['seglr', 'Seglrs'],
  ['point', 'Points'], ['point_labels', 'Point labels'], ['circle', 'Circles'], ['circle_labels', 'Circle labels'],
  ['marker', 'Markers'], ['marker_labels', 'Marker labels'], ['vector', 'Vectors'], ['range_pulse', 'Range pulses'],
  ['comms_pulse', 'Comms pulses'], ['wedge', 'Wedges'], ['oval', 'Ovals'], ['arrow', 'Arrows'], ['textbox', 'Text boxes'],
  ['grid', 'Grids'], ['oparea', 'Op area'], ['oparea_labels', 'Op area labels'], ['datum', 'Datum'], ['drop', 'Drop points']];

export class Side {
  constructor(store, net, mapView) {
    this.store = store; this.net = net; this.mapView = mapView;
    this.root = document.getElementById('side');
    this.title = document.getElementById('side-title');
    this.body = document.getElementById('side-body');
    this.current = null; this.visible = false;
    this.dash = new Dash(store, net);
    this.graphviz = new GraphViz(store, net);
    store.on('scope', () => this.current === 'scope' && this.renderScope());
    store.on('oplog', () => this.current === 'oplog' && this.renderOplog());
    store.on('clients', () => this.current === 'oplog' && this.renderOplog());
    store.on('layers', () => this.current === 'layers' && this.renderLayers());
    for (const evt of ['survey', 'survey_sel']) store.on(evt, () => this.current === 'survey' && this.survey.render());
    store.on('vehicles', () => this.visible && this.current === 'inspector' && this.inspect && this.inspect.type === 'vehicle' && this.refreshInspector());
    store.on('geo', () => this.visible && this.current === 'inspector' && this.inspect && this.inspect.type === 'geo' && this.refreshInspector());
  }

  show(name, arg) {
    if (this.visible && this.current === name && name !== 'poke' && name !== 'inspector') { this.hide(); return; }
    if (this.current === 'graphviz' && name !== 'graphviz') this.graphviz.unmount();
    this.current = name; this.visible = true;
    this.root.classList.remove('hidden');
    document.querySelectorAll('#topbar .tb').forEach(b => b.classList.toggle('active', b.id === 'btn-' + name));
    const titles = { scope: 'Scope', commander: 'Commander', dash: 'uDashFast', graphviz: 'uGraphViz', poke: 'uPokeDB', oplog: 'Operator log', layers: 'Layers', help: 'Keys and macros', inspector: 'Inspector', survey: 'Survey' };
    this.title.textContent = titles[name] || name;
    this.body.innerHTML = '';
    ({ scope: () => this.renderScope(), commander: () => this.renderCommander(), dash: () => this.body.append(this.dash.build()), graphviz: () => this.body.append(this.graphviz.build()), poke: () => this.renderPoke(arg),
       oplog: () => this.renderOplog(), layers: () => this.renderLayers(), help: () => this.renderHelp(),
       inspector: () => this.renderInspector(), survey: () => this.body.append(this.survey.build()) }[name] || (() => {}))();
  }
  rerender() { if (this.visible && this.current) { const n = this.current; this.visible = false; this.current = null; this.show(n); } }
  hide() { if (this.current === 'graphviz') this.graphviz.unmount(); this.visible = false; this.current = null; this.inspect = null; this.root.classList.add('hidden'); document.querySelectorAll('#topbar .tb').forEach(b => { if (b.id !== 'btn-infocast') b.classList.remove('active'); }); }

  // ---------------------------------------------------------------- scope
  renderScope() {
    this.body.innerHTML = '';
    const form = el('div', { class: 'rowbtns' });
    const input = el('input', { placeholder: 'variable to watch…', style: 'flex:1' });
    const addBtn = el('button', { text: 'Watch' });
    const add = () => { const v = input.value.trim().toUpperCase(); if (!v) return; this.net.send({ type: 'scope_add', var: v }); input.value = ''; };
    addBtn.addEventListener('click', add); input.addEventListener('keydown', (e) => { if (e.key === 'Enter') add(); });
    form.append(input, addBtn);
    this.body.append(form);
    const t = el('table', { class: 'grid' });
    t.append(el('tr', {}, ['Variable', 'Value', 'Time', 'Source', ''].map(h => el('th', { text: h }))));
    const vars = [...this.store.scope.keys()].sort();
    for (const v of vars) {
      const e = this.store.scope.get(v);
      const val = e.value === null || e.value === undefined ? '—' : String(e.value);
      const tr = el('tr', {}, [el('td', { text: v }), el('td', { class: 'val', text: val.length > 160 ? val.slice(0, 160) + '…' : val, title: val }),
                               el('td', { text: e.time === null || e.time === undefined ? '' : Number(e.time).toFixed(2) }),
                               el('td', { text: e.source ? `${e.source}${e.community ? '@' + e.community : ''}` : '' })]);
      const rm = el('button', { text: '×', title: 'stop watching' });
      rm.addEventListener('click', () => this.net.send({ type: 'scope_remove', var: v }));
      tr.append(el('td', {}, rm));
      tr.querySelector('.val').addEventListener('click', () => copyText(val));
      t.append(tr);
    }
    this.body.append(t);
    if (!vars.length) this.body.append(el('p', { text: 'No scope variables. Add one above or with scope = VAR in the config.' }));
  }

  // ---------------------------------------------------------------- commander
  renderCommander() {
    this.body.innerHTML = '';
    const items = this.store.config().cmd_items || [];
    if (!items.length) { this.body.append(el('p', { text: 'No cmd = ... items configured.' })); return; }
    const op = this.store.isOperator();
    const labels = [...new Set(items.map(i => i.label))];
    const receivers = new Set();
    for (const i of items) for (const r of i.receivers) receivers.add(r);
    const order = ['all', 'shore', 'local'];
    const recv = [...receivers].filter(r => r !== 'each').sort((a, b) => (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) - (order.indexOf(b) === -1 ? 99 : order.indexOf(b)) || a.localeCompare(b));
    const t = el('table', { class: 'grid cmd-grid' });
    t.append(el('tr', {}, [el('th', { text: 'Receiver' })].concat(labels.map(l => el('th', { text: l })))));
    for (const r of recv) {
      const tr = el('tr', {}, [el('td', { text: r })]);
      for (const l of labels) {
        const applicable = items.filter(i => i.label === l && (i.receivers.includes(r) || (r === 'all' && i.receivers.includes('all'))));
        const td = el('td');
        if (applicable.length) {
          const b = el('button', { text: l, title: applicable.map(i => `${i.var} = ${i.sval !== null && i.sval !== undefined ? i.sval : i.dval}`).join('\n') });
          if (applicable[0].color) { b.style.borderColor = applicable[0].color; }
          b.disabled = !op;
          b.addEventListener('click', (e) => { this.net.send({ type: 'cmd', label: l, receiver: r, test: e.shiftKey }); toast(`${l} → ${r}${e.shiftKey ? ' (test)' : ''}`); });
          td.append(b);
        }
        tr.append(td);
      }
      t.append(tr);
    }
    this.body.append(el('p', { class: 'test', text: 'Shift-click posts a test entry to the log without publishing.' }), t);
  }

  // ---------------------------------------------------------------- poke
  renderPoke(prefill) {
    this.body.innerHTML = '';
    const op = this.store.isOperator();
    const varIn = el('input', { placeholder: 'VARIABLE', style: 'width:100%;margin-bottom:4px' });
    const valIn = el('input', { placeholder: 'value (number posts as double; quote to force string)', style: 'width:100%;margin-bottom:4px' });
    if (prefill) valIn.value = `lat=${prefill.lat.toFixed(8)},lon=${prefill.lon.toFixed(8)},x=${fmt(prefill.x, 1)},y=${fmt(prefill.y, 1)}`;
    const asStr = el('input', { type: 'checkbox', id: 'poke-str' });
    const go = el('button', { text: 'Poke', class: 'ubtn' });
    go.disabled = !op;
    const send = () => {
      const v = varIn.value.trim(); if (!v) return;
      let value = valIn.value; let as_string = asStr.checked;
      if (value.length >= 2 && value[0] === '"' && value[value.length - 1] === '"') { value = value.slice(1, -1); as_string = true; }
      this.net.send({ type: 'poke', var: v.toUpperCase(), value, as_string });
      toast(`${v.toUpperCase()} = ${value}`);
    };
    go.addEventListener('click', send); valIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
    this.body.append(varIn, valIn, el('label', { class: 'rowbtns' }, [asStr, ' post as string']), go);
    if (!op) this.body.append(el('p', { text: 'Observers cannot poke.' }));
    varIn.focus();
  }

  // ---------------------------------------------------------------- oplog
  renderOplog() {
    this.body.innerHTML = '';
    const clients = this.store.clients || [];
    const ct = el('table', { class: 'grid' });
    ct.append(el('tr', {}, ['Client', 'Role', 'Host', 'Device', 'Sent', 'Dropped'].map(h => el('th', { text: h }))));
    const dev = (c) => { const d = c.device || {}; if (!d.kind) return ''; return `${d.kind}${d.forced ? '*' : ''} ${d.portrait ? 'portrait' : 'landscape'} ${(d.viewport || []).join('×')} @${d.dpr || 1}`; };
    for (const c of clients) {
      const tr = el('tr', { title: c.user_agent || '' }, [c.label, c.role, c.host, dev(c), c.sent, c.dropped].map(x => el('td', { text: String(x) })));
      ct.append(tr);
    }
    this.body.append(el('h4', { text: `Clients (${clients.length})` }), ct);
    const me = el('div', { class: 'rowbtns' });
    const lab = el('input', { value: this.net.label, placeholder: 'your label' });
    const setb = el('button', { text: 'Set label' });
    setb.addEventListener('click', () => { this.net.setLabel(lab.value.trim() || this.net.label); toast('label set'); });
    me.append(lab, setb);
    this.body.append(me);
    const log = el('div', { class: 'oplog' });
    const entries = [...this.store.oplog].reverse();
    for (const e of entries) {
      const t = new Date(e.time * 1000).toISOString().slice(11, 19);
      log.append(el('div', { class: 'ent' + (e.accepted ? '' : ' rej'),
                             text: `${t} ${e.label || e.client} ${e.type} ${e.var}${e.var ? ' = ' : ''}${String(e.value).slice(0, 120)}${e.accepted ? '' : '  [' + e.reason + ']'}` }));
    }
    this.body.append(el('h4', { text: `Posts (${entries.length})` }), log);
  }

  // ---------------------------------------------------------------- layers
  renderLayers() {
    this.body.innerHTML = '';
    const mv = this.mapView; const wrap = el('div', { class: 'layers' });
    const groups = new Map();
    for (const [name, layer] of Object.entries(mv.basemaps)) {
      const g = layer._umc2.group || 'Basemaps';
      (groups.get(g) || groups.set(g, []).get(g)).push([name, layer]);
    }
    wrap.append(el('h4', { text: 'Basemap' }));
    for (const [g, list] of groups) {
      if (groups.size > 1) wrap.append(el('div', { class: 'layer-group', text: g }));
      for (const [name, layer] of list) {
        const r = el('input', { type: 'radio', name: 'basemap' }); r.checked = mv.currentBasemapName === name;
        r.addEventListener('change', () => mv.setBasemap(name));
        wrap.append(el('label', { title: layer._umc2.attribution || '' }, [r, layer._umc2.title]));
      }
    }
    const tiles = Object.entries(mv.overlays);
    if (tiles.length) wrap.append(el('h4', { text: 'Tile overlays' }));
    for (const [name, layer] of tiles) {
      const c = el('input', { type: 'checkbox' }); c.checked = mv.hasLayer(name);
      c.addEventListener('change', () => mv.toggleOverlay(name, c.checked));
      wrap.append(el('label', {}, [c, layer._umc2.title]));
    }
    const imgs = Object.entries(mv.images);
    if (imgs.length) wrap.append(el('h4', { text: 'Images' }));
    for (const [name, layer] of imgs) {
      const c = el('input', { type: 'checkbox' }); c.checked = mv.hasLayer(name);
      c.addEventListener('change', () => mv.toggleOverlay(name, c.checked));
      const op = el('input', { type: 'range', min: 0, max: 1, step: 0.05, value: layer.options.opacity === undefined ? 1 : layer.options.opacity });
      op.addEventListener('input', () => mv.setImageOpacity(name, Number(op.value)));
      wrap.append(el('label', {}, [c, layer._umc2.file || name, op]));
    }
    wrap.append(el('h4', { text: 'MOOS layers' }));
    for (const [key, label] of LAYER_LABELS) {
      const c = el('input', { type: 'checkbox' }); c.checked = this.store.layers[key] !== false && (key !== 'trails_connect' || this.store.layers[key] === true);
      c.addEventListener('change', () => { this.store.layers[key] = c.checked; this.store.emit('layers'); });
      wrap.append(el('label', {}, [c, label]));
    }
    const gridOp = el('input', { type: 'range', min: 0, max: 1, step: 0.05,
      value: this.store.ui.gridOpacity !== undefined ? this.store.ui.gridOpacity : this.store.config().grid_opaqueness });
    gridOp.addEventListener('input', () => { this.store.ui.gridOpacity = Number(gridOp.value); this.store.emit('ui'); });
    wrap.append(el('label', {}, ['Grid opacity', gridOp]));
    wrap.append(el('h4', { text: 'Communities' }));
    const comms = [...new Set([...this.store.geo.values()].map(g => g.community))].sort();
    for (const comm of comms) {
      const row = el('div', { class: 'rowbtns' }, [el('span', { text: comm, style: 'min-width:80px' })]);
      if (this.store.isOperator()) {
        const b = el('button', { text: 'clear shapes' }); b.addEventListener('click', () => this.net.send({ type: 'clear', vname: comm }));
        const t = el('button', { text: 'reset trail' }); t.addEventListener('click', () => this.net.send({ type: 'trail_reset', vname: comm }));
        row.append(b, t);
      }
      wrap.append(row);
    }
    const sel = el('select');
    for (const m of ['off', 'active', 'fleet', 'device']) sel.append(el('option', { value: m, text: m === 'off' ? 'Follow: off' : `Follow: ${m}` }));
    sel.value = this.store.ui.follow || 'off';
    sel.addEventListener('change', () => { this.store.ui.follow = sel.value; this.store.emit('ui'); this.mapView.updateViewControl(); this.mapView.follow(); });
    const dev = el('input', { type: 'checkbox' }); dev.checked = this.store.ui.showDevice !== false;
    dev.addEventListener('change', () => { this.store.ui.showDevice = dev.checked; this.store.emit('ui'); });
    const d = this.store.ui.device;
    wrap.append(el('h4', { text: 'View' }), el('label', {}, [sel]),
                el('label', {}, [dev, 'Device position' + (d ? ` (${d.source})` : ' (none yet: press Me)')]));
    const cfg = this.store.config();
    wrap.append(el('h4', { text: 'Theme' }));
    for (const m of ['dark', 'light', 'auto']) {
      const r = el('input', { type: 'radio', name: 'theme-mode' }); r.checked = currentMode() === m;
      r.addEventListener('change', () => { setMode(m); this.renderLayers(); });
      const which = m === 'auto' ? 'follow the device' : `${cfg['theme_' + m] || ''}`;
      wrap.append(el('label', {}, [r, `${m}  (${which})`]));
    }
    wrap.append(el('p', { class: 'mono', style: 'font-size:11px;color:var(--muted)', text: `active: ${activeTheme()}. Palettes: ${Object.keys(themes()).join(', ')}. Set theme_dark / theme_light in the config.` }));
    this.body.append(wrap);
  }

  // ---------------------------------------------------------------- help
  renderHelp() {
    const hello = this.store.hello;
    const lines = [
      ['Right click, or ' + (this.store.config().modifier_key || 'alt') + ' + click', 'pin a point and open the context popup (left or right button)'],
      ['Click', 'select a vehicle or inspect a shape'],
      ['Double-click / Enter', 'finish a line or polygon context'],
      ['Escape', 'cancel drawing, deselect the survey shape, close panels'], ['Backspace', 'survey drawing: remove the last vertex'],
      ['i / o', 'zoom in / out'], ['Arrows', 'pan (Alt: slow, Ctrl: very slow)'], ['0, Ctrl+Z', 'back to the mission origin'], ['D', 'center on this device'], ['L', 'go to a typed lat, lon or local x, y'], ['3', '3D scene view (scene3d)'],
      ['f / z', 'fit the fleet with a buffer / fit everything'], ['c, Ctrl+C', 'center on the fleet / the active vehicle'], ['F', 'cycle follow: off, active, fleet, device'],
      ['Long press (touch)', 'same as right click'],
      ['Role badge', 'tap to lock or unlock controls (operator_password in the config)'],
      ['p s j m t g u', 'toggle polygons, seglists, points, markers, trails, grids, op area (shift: labels)'],
      ['Alt+V, Alt+C, C', 'toggle vectors, circles, circle labels'], ['% # @', 'toggle seglrs, range pulses, comms pulses'],
      ['d, r, R', 'toggle datum, drop points; clear the last drop point'], ['b', 'toggle image overlays'],
      ['n, N', 'cycle vehicle name mode; names off'], ['v', 'cycle active vehicle'], ['Ctrl+V', 'toggle vehicles'],
      ['+ - \\', 'vehicle size larger, smaller, actual'], ['< >', 'trail points smaller, larger'], ['( )', 'trails shorter, longer'],
      ['Ctrl+G, Alt+G', 'grid more, less opaque'], ['Ctrl+M, Alt+M', 'markers smaller, larger'], ['Ctrl+Alt+M', 'marker size reset'],
      ['Ctrl+9, Alt+K', 'clear all history'], ['Ctrl+K', 'clear the active vehicle history'],
      ['A, /, Ctrl+/', 'add scope variable, previous scope, cycle scopes'], ['Ctrl+Space, E, S', 'infocast paused, events, streaming'], ['k, w', 'realmcast masked, wrap'],
      ['Ctrl+A', 'infocast pane'], ['a', 'appcast / realmcast'], ['Space', 'commander'], ['x', 'uDashFast'], ['V', 'uGraphViz'], ['l', 'light / dark theme'],
    ];
    const t = el('table', { class: 'grid' });
    for (const [k, v] of lines) t.append(el('tr', {}, [el('td', { class: 'val', text: k }), el('td', { text: v })]));
    const macros = '$(LAT) $(LON) $(LATLON) $(XPOS) $(YPOS) $(LOCAL_X) $(LOCAL_Y) $(X) $(Y) $(VNAME) $(UP_VNAME) $(VNAME_CLOSEST) $(UP_VNAME_CLOSEST) $(HDG) $(BRG) $(DIST) $(IX) $(BIX) $(UTC) $(LABEL) $(CANVAS_LEFT_PCT) $(CANVAS_TOP_PCT) ...  drawn: $(SEGLIST) $(POLYGON) $(RADIUS)  stored: $(LCLICK_*) $(RCLICK_*) $(CURSOR_*)';
    this.body.innerHTML = '';
    this.body.append(t, el('h4', { text: 'Context macros' }), el('p', { class: 'mono', text: macros }));
    if (hello.operator_url) {
      this.body.append(el('h4', { text: 'Operator access for other devices' }), el('p', { class: 'mono val', text: hello.operator_url }));
      const b = el('button', { text: 'Copy operator URL' }); b.addEventListener('click', () => copyText(hello.operator_url));
      this.body.append(b, qr(hello.operator_url));
    }
    this.body.append(el('h4', { text: 'About' }), el('p', { text: `${hello.app} ${hello.version} · community ${hello.community} · origin ${hello.origin ? `${hello.origin.lat}, ${hello.origin.lon} (${hello.origin.utm_zone || ''})` : 'none'}` }));
  }

  // ---------------------------------------------------------------- inspector
  showInspector(target) { this.inspect = target; this.show('inspector'); }

  // The values refresh in place on every frame; the buttons are built once
  // so a click is never lost to a rebuilt element.
  renderInspector() {
    const t = this.inspect; this.body.innerHTML = '';
    if (!t) return;
    this.body.append(this.inspectorRows(t));
    if (t.type === 'vehicle') {
      const name = t.vehicle.name;
      const cur = () => this.store.vehicles.get(name) || t.vehicle;
      if (this.store.isOperator()) {
        const b = el('button', { text: 'Make active' }); b.addEventListener('click', () => this.net.send({ type: 'set_active', vname: name }));
        const tr = el('button', { text: 'Reset trail' }); tr.addEventListener('click', () => this.net.send({ type: 'trail_reset', vname: name }));
        const c = el('button', { text: 'Center' }); c.addEventListener('click', () => { const v = cur(); this.mapView.centerOn(v.lat, v.lon); });
        this.body.append(el('div', { class: 'rowbtns' }, [b, tr, c]));
      }
    } else {
      const g = this.store.geo.get(t.geo.id) || t.geo;
      this.body.append(el('h4', { text: 'Spec' }), el('pre', { class: 'spec', text: g.spec || '' }));
      const cp = el('button', { text: 'Copy spec' }); cp.addEventListener('click', () => { const cur = this.store.geo.get(t.geo.id) || t.geo; copyText(cur.spec || ''); });
      const row2 = el('div', { class: 'rowbtns' }, [cp]);
      if (this.store.isOperator()) {
        const rm = el('button', { text: `Clear all ${g.kind} from ${g.community}` });
        rm.addEventListener('click', () => this.net.send({ type: 'clear', vname: g.community, shape: g.kind, stype: '' }));
        row2.append(rm);
      }
      this.body.append(row2);
    }
  }

  refreshInspector() {
    const t = this.inspect; if (!t) return;
    const old = this.body.querySelector('dl.kv');
    if (!old) { this.renderInspector(); return; }
    old.replaceWith(this.inspectorRows(t));
    if (t.type === 'geo') {
      const g = this.store.geo.get(t.geo.id) || t.geo;
      const pre = this.body.querySelector('pre.spec'); if (pre) pre.textContent = g.spec || '';
    }
  }

  inspectorRows(t) {
    const dl = el('dl', { class: 'kv' });
    const row = (k, v) => dl.append(el('dt', { text: k }), el('dd', { text: v === null || v === undefined ? '—' : String(v) }));
    if (t.type === 'vehicle') {
      const v = this.store.vehicles.get(t.vehicle.name) || t.vehicle;
      this.title.textContent = `Vehicle ${v.name}`;
      row('type', `${v.type}${v.raw_type && v.raw_type !== v.type ? ' (' + v.raw_type + ')' : ''}`);
      row('lat, lon', `${v.lat.toFixed(8)}, ${v.lon.toFixed(8)}`); row('x, y', `${fmt(v.x, 2)}, ${fmt(v.y, 2)}`);
      row('heading', fmt(v.hdg, 1)); row('speed', fmt(v.spd, 2)); row('depth', v.dep); row('length', v.length);
      row('mode', v.mode); row('allstop', v.allstop); row('group', v.group); row('vsource', v.vsource);
      row('report time', new Date(v.report_time * 1000).toISOString()); row('age', fmtAge(this.store.moosNow() - v.recv_time));
      row('reports', v.reports);
      for (const [k, val] of Object.entries(v.properties || {})) row(k, val);
    } else {
      const g = this.store.geo.get(t.geo.id) || t.geo;
      this.title.textContent = `${g.kind} ${g.label || ''}`;
      row('variable', g.var); row('community', g.community); row('label', g.label);
      if (g.extra) for (const [k, v] of Object.entries(g.extra)) row(k, Array.isArray(v) ? v.join(' | ') : v);
      row('time', g.time ? new Date(g.time * 1000).toISOString() : '—'); row('duration', g.duration);
      row('revision', g.rev);
      const gm = g.geom;
      if (gm.type === 'path') row('vertices', gm.pts.length);
      if (gm.lat !== undefined) row('lat, lon', `${gm.lat.toFixed(8)}, ${gm.lon.toFixed(8)}`);
      if (gm.x !== undefined) row('x, y', `${fmt(gm.x, 2)}, ${fmt(gm.y, 2)}`);
      if (gm.radius !== undefined) row('radius', gm.radius);
    }
    return dl;
  }
}

// Tiny QR code (version 1-10, byte mode, ECC L) so an operator URL can be
// scanned from another device without any network dependency.
function qr(text) {
  try {
    const m = qrMatrix(text);
    const n = m.length, cell = Math.max(2, Math.floor(200 / n));
    const cv = el('canvas', { width: n * cell + 16, height: n * cell + 16, style: 'background:#fff;margin:6px 0;display:block' });
    const ctx = cv.getContext('2d'); ctx.fillStyle = '#000';
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (m[y][x]) ctx.fillRect(8 + x * cell, 8 + y * cell, cell, cell);
    return cv;
  } catch (e) { return el('p', { text: '(QR unavailable: ' + e.message + ')' }); }
}

// --- minimal QR encoder (byte mode, ECC level L) ---------------------------
const EC_CODEWORDS_L = [0, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18];
const EC_BLOCKS_L = [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4];
const DATA_CODEWORDS_L = [0, 19, 34, 55, 80, 108, 136, 156, 194, 232, 274];
function gfMul(a, b) { let r = 0; while (b) { if (b & 1) r ^= a; a <<= 1; if (a & 0x100) a ^= 0x11d; b >>= 1; } return r; }
function rsGenerator(n) { let g = [1]; for (let i = 0; i < n; i++) { const ng = new Array(g.length + 1).fill(0); for (let j = 0; j < g.length; j++) { ng[j] ^= g[j]; ng[j + 1] ^= gfMul(g[j], gfPow(i)); } g = ng; } return g; }
const GF_EXP = (() => { const t = [1]; for (let i = 1; i < 255; i++) t.push(gfMul(t[i - 1], 2)); return t; })();
function gfPow(i) { return GF_EXP[i % 255]; }
function rsEncode(data, n) { const g = rsGenerator(n); const res = new Array(n).fill(0); for (const d of data) { const f = d ^ res[0]; res.shift(); res.push(0); for (let i = 0; i < n; i++) res[i] ^= gfMul(g[i + 1], f); } return res; }
function qrMatrix(text) {
  const bytes = new TextEncoder().encode(text);
  let ver = 1; while (ver <= 10 && DATA_CODEWORDS_L[ver] < bytes.length + 3) ver++;
  if (ver > 10) throw new Error('text too long');
  const n = 17 + 4 * ver, dataCw = DATA_CODEWORDS_L[ver];
  const bits = [];
  const push = (v, len) => { for (let i = len - 1; i >= 0; i--) bits.push((v >> i) & 1); };
  push(4, 4); push(bytes.length, ver < 10 ? 8 : 16); for (const b of bytes) push(b, 8); push(0, Math.min(4, dataCw * 8 - bits.length));
  while (bits.length % 8) bits.push(0);
  const data = []; for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  for (let p = 0xec; data.length < dataCw; p ^= 0xfd) data.push(p);
  const blocks = EC_BLOCKS_L[ver], ecPer = EC_CODEWORDS_L[ver];
  const short = Math.floor(dataCw / blocks), extra = dataCw % blocks;
  const dblocks = [], eblocks = []; let off = 0;
  for (let b = 0; b < blocks; b++) { const len = short + (b >= blocks - extra ? 1 : 0); const d = data.slice(off, off + len); off += len; dblocks.push(d); eblocks.push(rsEncode(d, ecPer)); }
  const seq = [];
  for (let i = 0; i < short + 1; i++) for (const d of dblocks) if (i < d.length) seq.push(d[i]);
  for (let i = 0; i < ecPer; i++) for (const e of eblocks) seq.push(e[i]);
  const m = Array.from({ length: n }, () => new Array(n).fill(null));
  const setFinder = (r, c) => { for (let y = -1; y <= 7; y++) for (let x = -1; x <= 7; x++) { const yy = r + y, xx = c + x; if (yy < 0 || xx < 0 || yy >= n || xx >= n) continue; const on = (y >= 0 && y <= 6 && (x === 0 || x === 6)) || (x >= 0 && x <= 6 && (y === 0 || y === 6)) || (y >= 2 && y <= 4 && x >= 2 && x <= 4); m[yy][xx] = on ? 1 : 0; } };
  setFinder(0, 0); setFinder(0, n - 7); setFinder(n - 7, 0);
  for (let i = 8; i < n - 8; i++) { m[6][i] = i % 2 === 0 ? 1 : 0; m[i][6] = i % 2 === 0 ? 1 : 0; }
  if (ver >= 2) { const pos = n - 7; for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) m[pos + y][pos + x] = (Math.max(Math.abs(x), Math.abs(y)) !== 1) ? 1 : 0; }
  for (let i = 0; i < 8; i++) { m[8][i] = m[8][i] ?? 0; m[i][8] = m[i][8] ?? 0; m[8][n - 1 - i] = 0; m[n - 1 - i][8] = 0; }
  m[8][8] = 0; m[n - 8][8] = 1;
  const allBits = []; for (const b of seq) for (let i = 7; i >= 0; i--) allBits.push((b >> i) & 1);
  let bi = 0, up = true;
  for (let col = n - 1; col > 0; col -= 2) {
    if (col === 6) col--;
    for (let k = 0; k < n; k++) { const row = up ? n - 1 - k : k; for (const c of [col, col - 1]) { if (m[row][c] === null) { const bit = bi < allBits.length ? allBits[bi++] : 0; m[row][c] = bit ^ (((row + c) % 2) === 0 ? 1 : 0); } } }
    up = !up;
  }
  // format info for ECC L, mask 0: 0b111011111000100
  const fmtBits = 0b111011111000100;
  for (let i = 0; i < 15; i++) {
    const bit = (fmtBits >> (14 - i)) & 1;
    if (i < 6) m[8][i] = bit; else if (i < 8) m[8][i + 1] = bit; else m[8][n - 15 + i] = bit;
    if (i < 8) m[n - 1 - i][8] = bit; else if (i < 9) m[7][8] = bit; else m[14 - i][8] = bit;
  }
  return m.map(r => r.map(v => v || 0));
}
