// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Survey shapes on the map and their editing. The backend holds the shapes
// (survey.py); this draws them as Leaflet vectors and sends a whole shape
// back when an edit ends.
//
// Drawing: click adds a vertex, double-click or Enter finishes, Backspace
// removes the last one, Esc cancels. A circle is its center, then a click
// for the radius. Editing the selected shape: drag a vertex, drag or click
// a midpoint to insert one, right-click a vertex to delete it, drag the
// center handle to move the whole shape.
import { planar, measure, fmtLen, fmtArea, bearing, num } from '../survey_fmt.js';
import { toast } from '../ui.js';

const NEED = { point: 1, seglist: 2, polygon: 3, circle: 1 };
const KIND_NAME = { point: 'point', seglist: 'seglist', polygon: 'polygon', circle: 'circle' };

function icon(cls, size, html = '') { return L.divIcon({ className: cls, iconSize: [size, size], iconAnchor: [size / 2, size / 2], html }); }

export class SurveyEditor {
  constructor(store, net, mapView) {
    this.store = store; this.net = net; this.mapView = mapView; this.map = mapView.map;
    this.map.createPane('survey').style.zIndex = 450;
    this.map.createPane('surveyHandles').style.zIndex = 640;
    this.shapes = L.layerGroup().addTo(this.map);
    this.handles = L.layerGroup().addTo(this.map);
    this.draftLayer = L.layerGroup().addTo(this.map);
    this.draft = null; this.cursor = null;
    this.bar = document.getElementById('surveybar');
    this.barText = document.getElementById('surveybar-text');
    document.getElementById('survey-done').addEventListener('click', () => this.finish());
    document.getElementById('survey-undo').addEventListener('click', () => this.undo());
    document.getElementById('survey-cancel').addEventListener('click', () => this.cancel());
    this.map.on('mousemove', (e) => { if (this.draft) { this.cursor = e.latlng; this.renderDraft(); } });
    store.on('survey', () => { if (this.selected() === null) store.ui.surveySel = null; this.render(); });
    store.on('role', () => this.render());
  }

  state() { return this.store.survey || { shapes: [], origin: null }; }
  selected() { const id = this.store.ui.surveySel; return this.state().shapes.find(s => s.id === id) || null; }
  P(ref) { return planar(this.store.geodesy, ref); }
  canEdit() { return this.store.isOperator(); }
  send(msg) { this.net.send(Object.assign({ type: 'survey' }, msg)); }

  snap(latlng) {
    const step = this.store.ui.surveySnap || 0, g = this.store.geodesy;
    if (!step || !g) return latlng;
    const { x, y } = g.latlonToXY(latlng.lat, latlng.lng);
    const p = g.xyToLatlon(Math.round(x / step) * step, Math.round(y / step) * step);
    return L.latLng(p.lat, p.lon);
  }

  select(id) {
    this.store.ui.surveySel = id; this.render(); this.store.emit('survey_sel');
  }

  // ---------------------------------------------------------------- shapes
  render() {
    this.shapes.clearLayers(); this.byId = new Map();
    const sel = this.store.ui.surveySel;
    for (const s of this.state().shapes) {
      if (s.hidden) continue;
      const on = s.id === sel, color = cssColor(s.color);
      const opt = { pane: 'survey', color, weight: on ? 3 : 2, opacity: 0.95, fillColor: color, fillOpacity: s.kind === 'polygon' || s.kind === 'circle' ? 0.08 : 0.9, bubblingMouseEvents: false };
      const ll = s.pts.map(p => [p[0], p[1]]);
      let layer;
      if (s.kind === 'point') layer = L.circleMarker(ll[0], Object.assign({}, opt, { radius: on ? 7 : 5, fillOpacity: 0.9 }));
      else if (s.kind === 'circle') layer = L.circle(ll[0], Object.assign({}, opt, { radius: s.radius }));
      else if (s.kind === 'polygon') layer = L.polygon(ll, opt);
      else layer = L.polyline(ll, opt);
      if (s.kind === 'seglist' || s.kind === 'polygon') for (const p of ll) L.circleMarker(p, { pane: 'survey', radius: 2.5, color, weight: 1, fillOpacity: 1, interactive: false }).addTo(this.shapes);
      layer.bindTooltip(s.label, { permanent: true, direction: 'right', className: 'survey-label', offset: [8, 0], interactive: false });
      layer.on('click', (e) => { L.DomEvent.stopPropagation(e); if (!this.draft) this.select(s.id); });
      layer.addTo(this.shapes); this.byId.set(s.id, layer);
    }
    this.renderHandles();
  }

  // ---------------------------------------------------------------- handles of the selected shape
  renderHandles() {
    this.handles.clearLayers();
    const s = this.selected();
    if (!s || s.hidden || this.draft) return;
    const P = this.P(s.pts[0]);
    this.renderLegs(s, P);
    if (!this.canEdit()) return;
    const pts = s.pts.map(p => p.slice());
    const commit = () => this.send({ op: 'set', id: s.id, pts });
    const live = () => this.preview(s, pts);
    if (s.kind === 'circle') {
      const c = this.handle(pts[0], 'survey-vh', 14, 'drag to move');
      c.on('drag', (e) => { const p = this.snap(e.target.getLatLng()); pts[0] = [p.lat, p.lng]; live(); });
      c.on('dragend', commit);
      const [cx, cy] = P.fwd(pts[0][0], pts[0][1]);
      const r = this.handle(P.inv(cx + s.radius, cy), 'survey-rh', 12, 'drag to set the radius');
      r.on('drag', (e) => { const q = e.target.getLatLng(); const [x, y] = P.fwd(q.lat, q.lng); this._radius = Math.max(0.1, Math.hypot(x - cx, y - cy)); this.preview(s, pts, this._radius); });
      r.on('dragend', () => this.send({ op: 'set', id: s.id, radius: Number(num(this._radius)) }));
      return;
    }
    pts.forEach((p, i) => {
      const h = this.handle(p, 'survey-vh', 12, s.kind === 'point' ? 'drag to move' : 'drag to move, right-click to delete');
      h.on('drag', (e) => { const q = this.snap(e.target.getLatLng()); pts[i] = [q.lat, q.lng]; live(); });
      h.on('dragend', commit);
      h.on('contextmenu', (e) => {
        L.DomEvent.stop(e); if (e.originalEvent) e.originalEvent.preventDefault();
        if (pts.length <= NEED[s.kind]) { toast(`a ${s.kind} needs at least ${NEED[s.kind]} vertices`); return; }
        pts.splice(i, 1); commit();
      });
    });
    if (s.kind === 'seglist' || s.kind === 'polygon') {
      const n = pts.length, closed = s.kind === 'polygon';
      for (let i = 0; i < n - 1 + (closed ? 1 : 0); i++) {
        const a = P.fwd(pts[i][0], pts[i][1]), b = P.fwd(pts[(i + 1) % n][0], pts[(i + 1) % n][1]);
        const m = this.handle(P.inv((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), 'survey-mh', 10, 'drag or click to add a vertex');
        let at = -1;
        const insert = (q) => { at = i + 1; pts.splice(at, 0, [q.lat, q.lng]); };
        m.on('dragstart', (e) => insert(this.snap(e.target.getLatLng())));
        m.on('drag', (e) => { const q = this.snap(e.target.getLatLng()); pts[at] = [q.lat, q.lng]; live(); });
        m.on('dragend', commit);
        m.on('click', (e) => { L.DomEvent.stopPropagation(e); insert(e.target.getLatLng()); commit(); });
      }
    }
    if (pts.length > 1) {
      const xy = pts.map(p => P.fwd(p[0], p[1]));
      const cx = xy.reduce((t, p) => t + p[0], 0) / xy.length, cy = xy.reduce((t, p) => t + p[1], 0) / xy.length;
      const c = this.handle(P.inv(cx, cy), 'survey-ch', 18, 'drag to move the shape', '✥');
      c.on('drag', (e) => {
        const q = e.target.getLatLng(); const [x, y] = P.fwd(q.lat, q.lng);
        xy.forEach(([px, py], k) => { pts[k] = P.inv(px + x - cx, py + y - cy); }); live();
      });
      c.on('dragend', commit);
    }
  }

  handle(ll, cls, size, title, html) {
    const m = L.marker(ll, { icon: icon(cls, size, html), draggable: true, pane: 'surveyHandles', title, keyboard: false, autoPan: false });
    m.on('click', (e) => L.DomEvent.stopPropagation(e));
    return m.addTo(this.handles);
  }

  // While dragging: move the drawn shape and its leg labels without a round trip.
  preview(s, pts, radius) {
    const l = this.byId.get(s.id);
    if (l) {
      if (s.kind === 'circle') { l.setLatLng(pts[0]); if (radius) l.setRadius(radius); }
      else if (s.kind === 'point') l.setLatLng(pts[0]);
      else l.setLatLngs(pts);
    }
    this.legLayer && this.handles.removeLayer(this.legLayer);
    this.renderLegs(Object.assign({}, s, { pts, radius: radius || s.radius }), this.P(pts[0]));
  }

  renderLegs(s, P) {
    this.legLayer = L.layerGroup().addTo(this.handles);
    if (s.kind !== 'seglist' && s.kind !== 'polygon') return;
    for (const l of measure(s, P).legs) {
      L.marker(P.inv(l.mid[0], l.mid[1]), { pane: 'surveyHandles', interactive: false,
        icon: L.divIcon({ className: 'survey-leg', iconSize: null, html: `${fmtLen(l.len)} ${String(Math.round(l.brg) % 360).padStart(3, '0')}°` }) }).addTo(this.legLayer);
    }
  }

  // ---------------------------------------------------------------- drawing
  start(kind, first, extendId) {
    if (!this.canEdit()) { toast('read-only: unlock controls to survey'); return; }
    const base = extendId ? (this.state().shapes.find(s => s.id === extendId) || {}).pts : null;
    this.draft = { kind, pts: base ? base.map(p => p.slice()) : [], id: extendId || null };
    this.store.ui.surveyDrawing = true;
    if (first) this.addVertex(first);
    this.renderHandles(); this.renderDraft();
  }

  onMapClick(e) {
    if (!this.draft) { if (this.store.ui.surveySel) this.select(null); return false; }
    this.addVertex(e.latlng);
    return true;
  }

  addVertex(latlng) {
    const d = this.draft; if (!d) return;
    const q = this.snap(latlng);
    if (d.kind === 'circle' && d.pts.length === 1) {
      const P = this.P(d.pts[0]); const [cx, cy] = P.fwd(d.pts[0][0], d.pts[0][1]); const [x, y] = P.fwd(q.lat, q.lng);
      d.radius = Math.hypot(x - cx, y - cy);
      this.finish(); return;
    }
    const last = d.pts[d.pts.length - 1];
    if (last && this.map.latLngToContainerPoint(last).distanceTo(this.map.latLngToContainerPoint(q)) < 4) { this.renderDraft(); return; }
    d.pts.push([q.lat, q.lng]);
    if (d.kind === 'point') { this.finish(); return; }
    this.renderDraft();
  }

  undo() { if (this.draft && this.draft.pts.length) { this.draft.pts.pop(); this.renderDraft(); } }

  finish() {
    const d = this.draft; if (!d) return false;
    if (d.pts.length < NEED[d.kind] || (d.kind === 'circle' && !(d.radius > 0))) {
      toast(d.kind === 'circle' ? 'click again to set the radius' : `a ${d.kind} needs ${NEED[d.kind]} vertices`); return true;
    }
    const msg = d.id ? { op: 'set', id: d.id, pts: d.pts } : { op: 'add', kind: d.kind, pts: d.pts };
    if (d.kind === 'circle') msg.radius = Number(num(d.radius));
    this.send(msg);
    this.endDraft();
    return true;
  }

  cancel() { if (!this.draft) return false; this.endDraft(); return true; }
  endDraft() { this.draft = null; this.cursor = null; this.store.ui.surveyDrawing = false; this.draftLayer.clearLayers(); this.bar.classList.add('hidden'); document.body.classList.remove('surveying'); this.renderHandles(); }

  renderDraft() {
    const d = this.draft; this.draftLayer.clearLayers();
    if (!d) return;
    const pts = d.pts.map(p => L.latLng(p[0], p[1]));
    const cur = this.cursor ? this.snap(this.cursor) : null;
    const style = { pane: 'surveyHandles', color: '#ff6720', weight: 2, interactive: false };
    let text;
    if (d.kind === 'circle') {
      if (pts.length && cur) {
        const P = this.P(d.pts[0]); const [cx, cy] = P.fwd(pts[0].lat, pts[0].lng); const [x, y] = P.fwd(cur.lat, cur.lng);
        const r = Math.hypot(x - cx, y - cy);
        L.circle(pts[0], Object.assign({}, style, { radius: r, fillOpacity: 0.05, dashArray: '4 4' })).addTo(this.draftLayer);
        text = `circle: radius ${fmtLen(r)}, click to set it`;
      } else text = 'circle: click the center';
    } else {
      const line = cur ? pts.concat([cur]) : pts;
      if (line.length > 1) (d.kind === 'polygon' && line.length > 2 ? L.polygon(line, Object.assign({}, style, { fillOpacity: 0.06, dashArray: '4 4' })) : L.polyline(line, Object.assign({}, style, { dashArray: '4 4' }))).addTo(this.draftLayer);
      for (const p of pts) L.circleMarker(p, Object.assign({}, style, { radius: 4, fillOpacity: 1 })).addTo(this.draftLayer);
      const s = { kind: d.kind, pts: line.map(p => [p.lat, p.lng]) };
      const m = line.length ? measure(s, this.P(s.pts[0])) : { legs: [], length: 0, area: 0 };
      const leg = m.legs.length ? m.legs[m.legs.length - (d.kind === 'polygon' && line.length > 2 ? 2 : 1)] : null;
      text = `${d.id ? 'extending' : 'new'} ${KIND_NAME[d.kind]}: ${d.pts.length} vertices · ${fmtLen(m.length)}`
        + (d.kind === 'polygon' && line.length > 2 ? ` · area ${fmtArea(m.area)}` : '')
        + (leg ? ` · leg ${fmtLen(leg.len)} ${String(Math.round(leg.brg) % 360).padStart(3, '0')}°` : '');
    }
    this.barText.textContent = text + (d.kind === 'seglist' || d.kind === 'polygon' ? '   click to add · Enter or double-click to finish · Backspace undo · Esc cancel' : '   Esc cancel');
    this.bar.classList.remove('hidden'); document.body.classList.add('surveying');
  }
}

// MOOS color names (dodger_blue) to CSS (dodgerblue).
export function cssColor(c) { return String(c || 'yellow').replace(/_/g, ''); }
export { bearing };
