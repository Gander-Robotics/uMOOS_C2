// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Mouse interaction: the right-click menu, drawn contexts, plain-click
// select/inspect, hover tooltips, and the click/cursor records sent to the
// backend for $[LCLICK_*] / $[RCLICK_*] / $[CURSOR_*] and dash plugins.
import { el, toast, modal, copyText } from '../ui.js';
import { fmt, metersPerPixel } from '../geodesy.js';

const NEED = { seglist: 2, polygon: 3, circle: 1 };
const CURSOR_MS = 250;

export class Contexts {
  constructor(store, net, mapView, canvas, side) {
    this.store = store; this.net = net; this.mapView = mapView; this.canvas = canvas; this.side = side;
    this.map = mapView.map;
    this.popup = document.getElementById('popup');
    this.tooltip = document.getElementById('tooltip');
    this.modifier = store.config().modifier_key || 'alt';
    this._cursorAt = 0;
    this.map.on('contextmenu', (e) => {
      L.DomEvent.preventDefault(e.originalEvent);
      if (!this.swallowed()) this.openAt(e, 'right', this.mark(e, 'right'));
    });
    this.map.on('click', (e) => this.onClick(e));
    this.map.on('dblclick', (e) => {
      if (this.store.surveyEditor && this.store.surveyEditor.draft) { L.DomEvent.stop(e); this.store.surveyEditor.finish(); return; }
      if (this.store.ui.drawing) { L.DomEvent.stop(e); this.finishDrawing(); }
    });
    this.map.on('mousemove', (e) => this.onMove(e));
    this.map.on('mouseout', () => { this._last = null; this.tooltip.classList.add('hidden'); this.store.ui.hover = null; });
    // vehicles move under a resting cursor: keep the tooltip honest
    store.on('vehicles', () => { if (this._last && !this.store.ui.drawing) this.showTooltip(this._last); });
    this.map.on('movestart', () => this.closePopup(false));
    document.addEventListener('pointerdown', (e) => {
      if (this.swallowed()) return;
      if (!this.popup.contains(e.target) && !this.popup.classList.contains('hidden')) this.closePopup(false);
    });
    store.on('contexts', () => { if (!this.popup.classList.contains('hidden') && this.store.ui.pinned) this.renderPopup(); });

    // Touch: a long press is the right click. Done by hand with pointer events
    // so it behaves the same on iOS and Android, and the synthesized click or
    // contextmenu that follows the press is swallowed.
    this._press = null; this._swallowUntil = 0;
    const container = this.map.getContainer();
    container.addEventListener('pointerdown', (ev) => {
      if (ev.pointerType !== 'touch' || !ev.isPrimary) return;
      this.cancelPress();
      this._press = { x: ev.clientX, y: ev.clientY, timer: setTimeout(() => this.longPress(ev), 550) };
    }, { passive: true });
    container.addEventListener('pointermove', (ev) => {
      if (this._press && Math.hypot(ev.clientX - this._press.x, ev.clientY - this._press.y) > 12) this.cancelPress();
    }, { passive: true });
    for (const t of ['pointerup', 'pointercancel', 'pointerleave']) container.addEventListener(t, () => {
      this.cancelPress();
      // the browser may synthesize click/contextmenu when the finger lifts
      if (this._pressFired) { this._pressFired = false; this.swallowFor(700); }
    }, { passive: true });

    // Drawing on touch has no Enter key: a floating bar finishes or cancels.
    document.getElementById('draw-post').addEventListener('click', () => this.finishDrawing());
    document.getElementById('draw-cancel').addEventListener('click', () => this.cancel());
  }

  cancelPress() { if (this._press) { clearTimeout(this._press.timer); this._press = null; } }
  longPress(ev) {
    this._press = null;
    if (this.store.ui.drawing) return;               // vertices are plain taps while drawing
    const cp = this.map.mouseEventToContainerPoint(ev);
    const e = { latlng: this.map.containerPointToLatLng(cp), containerPoint: cp, originalEvent: ev };
    this._pressFired = true;
    this.swallowFor(3000);                          // until the finger lifts, then pointerup shortens it
    if (navigator.vibrate) { try { navigator.vibrate(15); } catch (err) {} }
    this.openAt(e, 'right', this.mark(e, 'right'));
  }
  swallowed() { return Date.now() < this._swallowUntil; }
  swallowFor(ms) {
    this._swallowUntil = Date.now() + ms;
    this.popup.style.pointerEvents = 'none';         // the lift must not pick a popup entry
    clearTimeout(this._swallowTimer);
    this._swallowTimer = setTimeout(() => { this.popup.style.pointerEvents = ''; }, ms);
  }

  onRoleChange() {
    if (!this.popup.classList.contains('hidden') && this.store.ui.pinned) this.renderPopup();
  }

  modifierHeld(ev) {
    return this.modifier === 'alt' ? ev.altKey : this.modifier === 'ctrl' ? ev.ctrlKey : this.modifier === 'shift' ? ev.shiftKey : ev.metaKey;
  }

  // ---------------------------------------------------------------- pointer records
  hitLabel(hit) {
    if (!hit) return '';
    return hit.type === 'vehicle' ? hit.id : ((this.store.geo.get(hit.id) || {}).label || '');
  }

  // One record per click or cursor sample. local_x/local_y: MOOS local grid
  // meters; canvas_*: the map element from its top left (CSS left/top);
  // window_*: clientX/clientY.
  record(e, button) {
    const size = this.map.getSize(), zoom = this.map.getZoom(), cp = e.containerPoint, ev = e.originalEvent || {};
    const { x, y } = this.store.geodesy ? this.store.geodesy.latlonToXY(e.latlng.lat, e.latlng.lng) : { x: null, y: null };
    return {
      lat: e.latlng.lat, lon: e.latlng.lng, local_x: x, local_y: y,
      canvas_left_px: cp.x, canvas_top_px: cp.y,
      canvas_left_pct: size.x ? 100 * cp.x / size.x : 0, canvas_top_pct: size.y ? 100 * cp.y / size.y : 0,
      window_left_px: ev.clientX ?? 0, window_top_px: ev.clientY ?? 0,
      canvas_width_px: size.x, canvas_height_px: size.y, zoom, m_per_px: metersPerPixel(e.latlng.lat, zoom),
      button, hit: this.hitLabel(this.canvas.hitTest(cp)),
    };
  }

  mark(e, button) {
    const p = this.record(e, button);
    this.store.ui[button === 'right' ? 'lastRightClick' : 'lastClick'] = p;
    if (this.store.isOperator()) this.net.send({ type: 'pointer', kind: 'click', point: p });
    return p;
  }

  // ---------------------------------------------------------------- clicks
  onClick(e) {
    if (this.swallowed()) return;
    const ev = e.originalEvent;
    const p = this.mark(e, 'left');
    if (this.modifierHeld(ev)) { this.openAt(e, 'left', p); return; }
    if (this.store.ui.drawing) { this.addVertex(e.latlng); return; }
    if (this.store.surveyEditor && this.store.surveyEditor.onMapClick(e)) return;
    const hit = this.canvas.hitTest(e.containerPoint);
    if (!hit) { this.closePopup(); return; }
    if (hit.type === 'vehicle') {
      if (this.store.isOperator()) this.net.send({ type: 'set_active', vname: hit.id });
      this.store.activeVname = hit.id; this.store.emit('vehicles');
      this.side.showInspector({ type: 'vehicle', vehicle: this.store.vehicles.get(hit.id) });
    } else {
      const g = this.store.geo.get(hit.id);
      if (g) this.side.showInspector({ type: 'geo', geo: g });
    }
  }

  onMove(e) {
    const d = this.store.ui.drawing;
    if (d) {
      d.cursor = [e.latlng.lat, e.latlng.lng];
      if (d.type === 'circle') { this.updateRadius(e.latlng); this.updateDrawbar(); }
      this.canvas.request();
    }
    this._last = { pt: e.containerPoint, cx: e.originalEvent.clientX, cy: e.originalEvent.clientY };
    this.showTooltip(this._last);
    const now = Date.now();
    if (this.store.isOperator() && now - this._cursorAt >= CURSOR_MS) {
      this._cursorAt = now;
      this.net.send({ type: 'pointer', kind: 'cursor', point: this.record(e, '') });
    }
  }

  showTooltip({ pt, cx, cy }) {
    const hit = this.canvas.hitTest(pt);
    if (!hit) { this.tooltip.classList.add('hidden'); this.store.ui.hover = null; return; }
    let text = '';
    if (hit.type === 'vehicle') {
      const v = this.store.vehicles.get(hit.id); if (!v) return;
      text = `${v.name} (${v.type})  hdg ${fmt(v.hdg, 1)} spd ${fmt(v.spd, 1)}${v.dep !== null && v.dep !== undefined ? ' dep ' + fmt(v.dep, 1) : ''}\n${v.mode || ''}`;
    } else {
      const g = this.store.geo.get(hit.id); if (!g) return;
      text = `${g.kind} ${g.label || ''}  ← ${g.community}${g.var ? ' ' + g.var : ''}${g.extra && g.extra.msg ? '\n' + g.extra.msg : ''}`;
    }
    this.tooltip.textContent = text;
    this.tooltip.style.left = (cx + 12) + 'px';
    this.tooltip.style.top = (cy + 12) + 'px';
    this.tooltip.classList.remove('hidden');
  }

  // ---------------------------------------------------------------- menu
  openAt(e, button, point) {
    this.store.ui.pinned = { lat: point.lat, lon: point.lon, x: point.local_x, y: point.local_y, button, label: point.hit, point };
    this.store.emit('ui');
    this.renderPopup();
    const px = e.originalEvent.clientX, py = e.originalEvent.clientY;
    this.popup.classList.remove('hidden');
    const r = this.popup.getBoundingClientRect();
    this.popup.style.left = Math.min(px, window.innerWidth - r.width - 8) + 'px';
    this.popup.style.top = Math.min(py, window.innerHeight - r.height - 8) + 'px';
  }

  // Fixed entries first, then the mission's contexts in config order, then
  // what dash plugins can capture.
  renderPopup() {
    const pin = this.store.ui.pinned; if (!pin) return;
    const op = this.store.isOperator();
    const p = this.popup; p.innerHTML = '';
    p.append(el('div', { class: 'ph', text: `${pin.lat.toFixed(6)}, ${pin.lon.toFixed(6)}\nlocal x ${fmt(pin.x, 1)}  y ${fmt(pin.y, 1)}` + (pin.label ? `\n${pin.label}` : '') }));
    const add = (text, fn) => { const i = el('div', { class: 'pi', text }); i.addEventListener('click', fn); p.append(i); };
    add('Copy lat, lon', () => { copyText(`${pin.lat.toFixed(8)},${pin.lon.toFixed(8)}`); this.closePopup(); });
    add('Copy local x, y', () => { copyText(`${fmt(pin.x, 1)},${fmt(pin.y, 1)}`); this.closePopup(); });
    add('Center here', () => { this.mapView.centerOn(pin.lat, pin.lon); this.closePopup(); });
    add('Drop point here', () => { this.store.ui.dropPoints.push({ lat: pin.lat, lon: pin.lon, label: `(${fmt(pin.x, 0)}, ${fmt(pin.y, 0)})` }); this.closePopup(); this.store.emit('ui'); });
    if (this.store.ui.dropPoints.length) add('Clear drop points', () => { this.store.ui.dropPoints = []; this.closePopup(); this.store.emit('ui'); });
    if (op && !this.store.surveyMode) add('Poke here…', () => { this.side.show('poke', { lat: pin.lat, lon: pin.lon, x: pin.x, y: pin.y }); this.closePopup(false); });

    // Survey entries: always in survey mode, and in a mission while the Survey panel is open.
    const sv = this.store.surveyEditor;
    if (op && sv && (this.store.surveyMode || this.side.current === 'survey')) {
      p.append(el('div', { class: 'sep' }));
      const at = L.latLng(pin.lat, pin.lon);
      add('Survey: point here', () => { this.closePopup(); sv.start('point', at); });
      add('Survey: seglist from here', () => { this.closePopup(); sv.start('seglist', at); });
      add('Survey: polygon from here', () => { this.closePopup(); sv.start('polygon', at); });
      add('Survey: circle centered here', () => { this.closePopup(); sv.start('circle', at); });
      const st = this.store.survey;
      if (this.store.surveyMode && st && !st.origin_fixed) add(st.origin ? 'Move origin here' : 'Set origin here', () => {
        const go = () => { this.net.send({ type: 'survey', op: 'origin', lat: pin.lat, lon: pin.lon }); this.closePopup(); };
        if (st.origin && st.shapes.length && !confirm('Move the origin? Local x/y of every shape change; lat/lon stay.')) return;
        go();
      });
    }

    const contexts = this.store.contexts || [];
    if (contexts.length) p.append(el('div', { class: 'sep' }));
    for (const c of contexts) {
      const item = el('div', { class: 'pi' + (op ? '' : ' disabled'), title: c.posts.map(x => `${x.var} = ${x.value}`).join('\n') });
      item.append(el('span', { text: c.name + (c.confirm ? '…' : '') }));
      if (c.input && c.input !== 'point') item.append(el('span', { class: 'geo', text: c.input }));
      if (op) item.addEventListener('click', () => this.chooseContext(c));
      p.append(item);
    }
    if (contexts.length && !op) p.append(el('div', { class: 'pi disabled', text: 'read-only: observers cannot post' }));

    const caps = [];
    for (const [id, info] of Object.entries((this.store.hello || {}).dash_panels || {})) {
      for (const name of info.captures || []) caps.push([id, info.label || info.title || info.plugin, name]);
    }
    if (op && caps.length) {
      p.append(el('div', { class: 'sep' }));
      for (const [id, label, name] of caps) add(`${label}: set ${name}`, () => {
        this.net.send({ type: 'dash_plugin', id, action: 'capture', name, point: pin.point });
        toast(`${label}: ${name} ← ${fmt(pin.x, 1)}, ${fmt(pin.y, 1)}`, 1500);
        this.closePopup();
      });
    }
  }

  closePopup(clearPin = true) {
    this.popup.classList.add('hidden');
    if (clearPin && !this.store.ui.drawing) { this.store.ui.pinned = null; this.store.emit('ui'); }
  }

  chooseContext(c) {
    const pin = this.store.ui.pinned; if (!pin) return;
    this.popup.classList.add('hidden');
    if (!c.input || c.input === 'point') { this.fireContext(c, L.latLng(pin.lat, pin.lon), pin.button, null); return; }
    this.store.ui.drawing = { type: c.input, context: c.name, pts: [[pin.lat, pin.lon]], cursor: null, radiusPx: 0, radiusM: 0, button: pin.button };
    document.body.classList.add('drawing');
    this.updateDrawbar();
    this.store.emit('ui');
  }

  // ---------------------------------------------------------------- drawing
  geometryOf(d) {
    const g = { pts: d.pts };
    if (d.type === 'circle') g.radius = d.radiusM;
    return g;
  }

  updateDrawbar() {
    const bar = document.getElementById('drawbar'), d = this.store.ui.drawing;
    if (!d) { bar.classList.add('hidden'); return; }
    const need = NEED[d.type] || 1;
    document.getElementById('drawbar-text').textContent = d.type === 'circle' ? `${d.context}: click to set the radius (${fmt(d.radiusM, 1)} m)`
      : `${d.context}: ${d.pts.length} ${d.type} point${d.pts.length === 1 ? '' : 's'}${d.pts.length < need ? ` (need ${need})` : ''}`;
    document.getElementById('draw-post').disabled = d.pts.length < need;
    const ctx = (this.store.contexts || []).find(c => c.name === d.context);
    document.getElementById('drawbar-preview').textContent = ctx ? this.preview(ctx, L.latLng(d.pts[0][0], d.pts[0][1]), this.geometryOf(d)) : '';
    bar.classList.remove('hidden');
  }

  addVertex(latlng) {
    const d = this.store.ui.drawing; if (!d) return;
    if (d.type === 'circle') { this.updateRadius(latlng); this.finishDrawing(); return; }
    d.pts.push([latlng.lat, latlng.lng]);
    this.updateDrawbar();
    this.store.emit('ui');
  }

  updateRadius(latlng) {
    const d = this.store.ui.drawing; if (!d || d.type !== 'circle') return;
    const c = this.store.geodesy.latlonToXY(d.pts[0][0], d.pts[0][1]);
    const p = this.store.geodesy.latlonToXY(latlng.lat, latlng.lng);
    d.radiusM = Math.hypot(p.x - c.x, p.y - c.y);
    const a = this.map.latLngToContainerPoint(d.pts[0]), b = this.map.latLngToContainerPoint(latlng);
    d.radiusPx = Math.hypot(b.x - a.x, b.y - a.y);
  }

  finishDrawing() {
    const d = this.store.ui.drawing; if (!d) return;
    const need = NEED[d.type] || 1;
    if (d.pts.length < need) { toast(`need at least ${need} points`); return; }
    const ctx = (this.store.contexts || []).find(c => c.name === d.context);
    const geometry = this.geometryOf(d);
    this.store.ui.drawing = null; document.body.classList.remove('drawing'); this.updateDrawbar();
    if (ctx) this.fireContext(ctx, L.latLng(d.pts[0][0], d.pts[0][1]), d.button, geometry);
    this.store.ui.pinned = null; this.store.emit('ui');
  }

  cancel() {
    if (this.store.ui.drawing) { this.store.ui.drawing = null; document.body.classList.remove('drawing'); this.updateDrawbar(); toast('drawing cancelled'); }
    this.closePopup();
    this.store.emit('ui');
  }

  // ---------------------------------------------------------------- posting
  fireContext(ctx, latlng, button, geometry) {
    const pin = this.store.ui.pinned;
    const msg = { type: 'click', context: ctx.name, button: button || 'left', lat: latlng.lat, lon: latlng.lng };
    if (geometry) msg.geometry = geometry;
    if (pin) { msg.point = pin.point; if (pin.label) msg.label = pin.label; }
    const send = () => { this.net.send(msg); toast(ctx.name); this.store.ui.pinned = null; this.store.emit('ui'); };
    if (ctx.confirm) {
      const body = el('div');
      body.append(el('div', { text: `Post ${ctx.posts.length} variable(s) for "${ctx.name}" at ${latlng.lat.toFixed(6)}, ${latlng.lng.toFixed(6)}?` }));
      body.append(el('pre', { text: this.preview(ctx, latlng, geometry) }));
      modal('Confirm post', body, [['Cancel', null], ['Post', send, true]]);
    } else send();
  }

  // What the posts will look like; the backend expands them for real.
  preview(ctx, latlng, geometry) {
    const g = this.store.geodesy; const { x, y } = g.latlonToXY(latlng.lat, latlng.lng);
    const closest = this.closestVehicle(x, y);
    const active = this.store.activeVname || '';
    const d1 = (v) => String(Math.round(v * 10) / 10);
    const pts = geometry ? geometry.pts.map(p => { const q = g.latlonToXY(p[0], p[1]); return `${d1(q.x)},${d1(q.y)}`; }).join(':') : '';
    const m = { XPOS: d1(x), YPOS: d1(y), X: x.toFixed(0), Y: y.toFixed(0), LOCAL_X: d1(x), LOCAL_Y: d1(y),
                LAT: latlng.lat.toFixed(8), LON: latlng.lng.toFixed(8), LATLON: `${latlng.lat.toFixed(8)},${latlng.lng.toFixed(8)}`,
                VNAME_CLOSEST: closest, UP_VNAME_CLOSEST: closest.toUpperCase(), VNAME: active, UP_VNAME: active.toUpperCase(),
                SEGLIST: pts ? `pts={${pts}}` : '', POLYGON: pts ? `pts={${pts}}` : '',
                RADIUS: geometry && geometry.radius !== undefined ? d1(geometry.radius) : '' };
    for (const [prefix, rec] of [['LCLICK_', this.store.ui.lastClick], ['RCLICK_', this.store.ui.lastRightClick]]) {
      if (!rec) continue;
      for (const [k, v] of Object.entries(rec)) if (typeof v === 'number') m[prefix + k.toUpperCase()] = String(Math.round(v * 1e8) / 1e8);
    }
    const expand = (s) => s.replace(/\$[\(\[]([A-Z_]+)[\)\]]/g, (all, k) => (k in m ? m[k] : all));
    return ctx.posts.map(p => `${expand(p.var)} = ${expand(p.value)}`).join('\n');
  }

  closestVehicle(x, y) {
    let best = '', bd = Infinity;
    for (const v of this.store.vehicles.values()) { const d = (v.x - x) ** 2 + (v.y - y) ** 2; if (d < bd) { bd = d; best = v.name; } }
    return best;
  }
}
