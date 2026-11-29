// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// One canvas over the map that draws everything MOOS: geometry, trails,
// vehicles, pins and in-progress drawings. Redrawn on map movement and on
// data changes (throttled to animation frames). Keeps a hit index of what
// it drew so hover and click can identify objects.
import { metersPerPixel } from '../geodesy.js';

const MIN_VEHICLE_PX = 14;
const MIN_MARKER_PX = 6;
const GRID_MIN_EDGE_PX = 3;
const JET_SIZE = 64;
const jetRamp = (k) => (k < 1 || k > 47 ? 0 : k <= 16 ? k / 16 : k <= 31 ? 1 : (48 - k) / 16);
export const JET = Array.from({ length: JET_SIZE }, (_, i) =>
  `rgb(${Math.round(255 * jetRamp(i - 23))},${Math.round(255 * jetRamp(i - 7))},${Math.round(255 * jetRamp(i + 9))})`);

export const MoosCanvasLayer = L.Layer.extend({
  initialize(store) {
    this.store = store; this.shapes = null; this.hits = []; this._raf = null; this._frame = 0;
    fetch('/static/shapes.json').then(r => r.json()).then(s => { this.shapes = s; this.request(); });
  },
  onAdd(map) {
    this._map = map;
    this._coarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    this._canvas = L.DomUtil.create('canvas', 'leaflet-layer umc2-canvas');
    this._canvas.style.pointerEvents = 'none';
    map.getPane('overlayPane').appendChild(this._canvas);
    if (map.options.zoomAnimation && L.Browser.any3d) L.DomUtil.addClass(this._canvas, 'leaflet-zoom-animated');
    map.on('moveend zoomend resize viewreset', this._reset, this);
    map.on('zoomanim', this._animateZoom, this);
    map.on('move', this.request, this);
    for (const evt of ['vehicles', 'geo', 'layers', 'ui', 'snapshot']) this.store.on(evt, () => this.request());
    this._timer = setInterval(() => this.request(), 100);   // pulses, trails and stale labels animate
    this._reset();
  },
  onRemove(map) {
    L.DomUtil.remove(this._canvas);
    map.off('moveend zoomend resize viewreset', this._reset, this);
    map.off('zoomanim', this._animateZoom, this);
    map.off('move', this.request, this);
    clearInterval(this._timer);
  },
  _animateZoom(e) {
    const scale = this._map.getZoomScale(e.zoom);
    const offset = this._map._latLngBoundsToNewLayerBounds(this._map.getBounds(), e.zoom, e.center).min;
    L.DomUtil.setTransform(this._canvas, offset, scale);
  },
  _reset() {
    const topLeft = this._map.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(this._canvas, topLeft);
    const size = this._map.getSize();
    const dpr = window.devicePixelRatio || 1;
    this._canvas.width = size.x * dpr; this._canvas.height = size.y * dpr;
    this._canvas.style.width = size.x + 'px'; this._canvas.style.height = size.y + 'px';
    this._dpr = dpr;
    this.request();
  },
  request() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = null; this.redraw(); });
  },

  // ---------------------------------------------------------------- drawing
  redraw() {
    const map = this._map; if (!map || !this._canvas) return;
    const topLeft = map.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(this._canvas, topLeft);
    const ctx = this._canvas.getContext('2d');
    const dpr = this._dpr || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, this._canvas.width, this._canvas.height);
    this.hits = [];
    const store = this.store;
    if (!store.hello) return;
    const now = store.moosNow();
    const zoom = map.getZoom();
    const layers = store.layers;
    const on = (k) => layers[k] !== false;
    this.project = (lat, lon) => map.latLngToContainerPoint([lat, lon]);

    if (on('oparea')) for (const area of store.hello.op_areas || []) this.drawOpArea(ctx, area, on('oparea_labels'));
    // geometry in pMarineViewer draw order
    const order = ['grid', 'polygon', 'seglist', 'seglr', 'circle', 'oval', 'arrow', 'point', 'vector', 'wedge', 'range_pulse', 'comms_pulse', 'marker', 'textbox'];
    const byKind = {};
    for (const g of store.geo.values()) (byKind[g.kind] || (byKind[g.kind] = [])).push(g);
    for (const kind of order) {
      if (!byKind[kind] || !on(kind)) continue;
      for (const g of byKind[kind]) this.drawGeo(ctx, g, kind, now, zoom, on(kind + '_labels'));
    }
    // drop points and pinned point
    if (on('drop')) for (const d of store.ui.dropPoints) this.drawDrop(ctx, d);
    if (layers.datum) this.drawDatum(ctx);
    if (store.ui.device && store.ui.showDevice !== false) this.drawDevice(ctx, store.ui.device, zoom);
    if (store.ui.drawing) this.drawDrawing(ctx, store.ui.drawing);
    if (store.ui.gotoMark) this.drawPin(ctx, store.ui.gotoMark);
    if (store.ui.pinned) this.drawPin(ctx, store.ui.pinned);
    // vehicles
    if (on('vehicles')) {
      const names = [...store.vehicles.keys()].sort();
      for (const name of names) {
        const v = store.vehicles.get(name);
        if (on('trails')) this.drawTrail(ctx, v, now, zoom);
      }
      for (const name of names) this.drawVehicle(ctx, store.vehicles.get(name), now, zoom);
    }
    this._frame++;
  },

  pxPerM(lat, zoom) { return 1.0 / metersPerPixel(lat, zoom); },

  style(ctx, s) {
    ctx.lineWidth = Math.max(0.5, s.edge_size || 1);
  },

  pathOf(pts) {
    const p = new Path2D();
    pts.forEach((pt, i) => { const c = this.project(pt[0], pt[1]); if (i === 0) p.moveTo(c.x, c.y); else p.lineTo(c.x, c.y); });
    return p;
  },

  drawGeo(ctx, g, kind, now, zoom, labelsOn) {
    const s = g.style, gm = g.geom;
    let hitPath = null, labelAt = null;
    if (gm.type === 'grid') { this.drawGrid(ctx, gm); return; }
    if (gm.type === 'path') {
      const p = this.pathOf(gm.pts);
      if (gm.closed) p.closePath();
      let alpha = s.fill_opacity;
      if (kind === 'comms_pulse') { const el = now - (g.time || now); alpha = Math.max(0, (gm.fill || 0.35) * (1 - el / (gm.duration || 3))); if (el > (gm.duration || 3)) return; }
      if (s.fill && (gm.closed || kind === 'polygon')) { ctx.globalAlpha = alpha; ctx.fillStyle = s.fill; ctx.fill(p); ctx.globalAlpha = 1; }
      if (s.edge) { this.style(ctx, s); ctx.strokeStyle = s.edge; ctx.stroke(p); }
      if (kind === 'seglr' && gm.ray_end) {
        const last = gm.pts[gm.pts.length - 1];
        const a = this.project(last[0], last[1]), b = this.project(gm.ray_end[0], gm.ray_end[1]);
        ctx.strokeStyle = s.edge || '#fff'; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        this.arrowHead(ctx, a, b, Math.max(4, (gm.head_size || 3) * this.pxPerM(last[0], zoom)), s.edge || '#fff');
      }
      if (s.vertex && s.vertex_size > 0 && kind !== 'comms_pulse' && kind !== 'arrow' && kind !== 'wedge' && kind !== 'oval') {
        ctx.fillStyle = s.vertex;
        for (const pt of gm.pts) { const c = this.project(pt[0], pt[1]); ctx.beginPath(); ctx.arc(c.x, c.y, s.vertex_size, 0, 2 * Math.PI); ctx.fill(); }
      }
      if (gm.tags && labelsOn && s.label) {
        ctx.fillStyle = s.label; ctx.font = '10px sans-serif';
        for (const [i, j, tag] of gm.tags) { if (gm.pts[i] && gm.pts[j]) { const a = this.project(...gm.pts[i]), b = this.project(...gm.pts[j]); ctx.fillText(tag, (a.x + b.x) / 2 + 3, (a.y + b.y) / 2 - 3); } }
      }
      hitPath = p;
      if (gm.pts.length) {
        const cs = gm.pts.map(pt => this.project(pt[0], pt[1]));
        const cx = cs.reduce((a, c) => a + c.x, 0) / cs.length;
        const cy = kind === 'polygon' ? cs.reduce((a, c) => a + c.y, 0) / cs.length : Math.min(...cs.map(c => c.y));
        labelAt = { x: cx, y: cy };
      }
    } else if (gm.type === 'point') {
      const c = this.project(gm.lat, gm.lon);
      if (kind === 'marker') { hitPath = this.drawMarker(ctx, c, gm, s, zoom); labelAt = { x: c.x, y: c.y - 6 }; }
      else if (kind === 'textbox') { this.drawTextbox(ctx, c, g); hitPath = this.dotPath(c, 6); }
      else {
        const r = Math.max(1, s.vertex_size || 2);
        if (s.vertex) { ctx.fillStyle = s.vertex; ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI); ctx.fill(); }
        hitPath = this.dotPath(c, Math.max(r, 5)); labelAt = { x: c.x + 3, y: c.y - 3 };
      }
    } else if (gm.type === 'circle') {
      const c = this.project(gm.lat, gm.lon);
      const r = gm.radius * this.pxPerM(gm.lat, zoom);
      const p = new Path2D(); p.arc(c.x, c.y, r, 0, 2 * Math.PI);
      if (s.fill) { ctx.globalAlpha = s.fill_opacity; ctx.fillStyle = s.fill; ctx.fill(p); ctx.globalAlpha = 1; }
      if (s.edge) { this.style(ctx, s); ctx.strokeStyle = s.edge; ctx.stroke(p); }
      hitPath = p; labelAt = { x: c.x, y: c.y - r - 3 };
    } else if (gm.type === 'pulse') {
      const el = now - (g.time || now);
      if (el < 0 || el > gm.duration + (gm.linger || 0)) return;
      const pct = gm.duration > 0 ? Math.min(1, el / gm.duration) : 1;
      const c = this.project(gm.lat, gm.lon);
      const r = gm.radius * pct * this.pxPerM(gm.lat, zoom);
      const alpha = gm.fill_invariant ? gm.fill : gm.fill * Math.max(0, 1 - el / gm.duration);
      ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI);
      if (s.fill) { ctx.globalAlpha = alpha; ctx.fillStyle = s.fill; ctx.fill(); ctx.globalAlpha = 1; }
      if (s.edge) { this.style(ctx, s); ctx.strokeStyle = s.edge; ctx.stroke(); }
      return;
    } else if (gm.type === 'vector') {
      const a = this.project(gm.lat, gm.lon), t = this.project(gm.tip[0], gm.tip[1]);
      const z = this.store.ui.vectorZoom || 2.0;
      const b = { x: a.x + (t.x - a.x) * z, y: a.y + (t.y - a.y) * z };
      this.style(ctx, s); ctx.strokeStyle = s.edge || '#ff0'; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      this.arrowHead(ctx, a, b, Math.max(4, (gm.head_size || 4) * this.pxPerM(gm.lat, zoom)), s.edge || '#ff0');
      if (s.vertex) { ctx.fillStyle = s.vertex; ctx.beginPath(); ctx.arc(a.x, a.y, s.vertex_size || 2, 0, 2 * Math.PI); ctx.fill(); }
      hitPath = this.dotPath(a, 6); labelAt = { x: b.x + 3, y: b.y };
    }
    if (hitPath) this.hits.push({ type: 'geo', id: g.id, path: hitPath, stroke: gm.type === 'path' && !gm.closed });
    const text = (g.extra && g.extra.msg) || g.label;
    if (labelsOn && labelAt && text && text !== '_null_' && kind !== 'textbox' && s.label) {
      ctx.fillStyle = s.label; ctx.font = '11px sans-serif'; ctx.fillText(text, labelAt.x + 3, labelAt.y - 3);
    }
  },

  dotPath(c, r) { const p = new Path2D(); p.arc(c.x, c.y, r, 0, 2 * Math.PI); return p; },

  arrowHead(ctx, a, b, size, color) {
    const ang = Math.atan2(b.y - a.y, b.x - a.x);
    ctx.fillStyle = color; ctx.beginPath();
    ctx.moveTo(b.x, b.y);
    ctx.lineTo(b.x - size * Math.cos(ang - 0.4), b.y - size * Math.sin(ang - 0.4));
    ctx.lineTo(b.x - size * Math.cos(ang + 0.4), b.y - size * Math.sin(ang + 0.4));
    ctx.closePath(); ctx.fill();
  },

  drawMarker(ctx, c, gm, s, zoom) {
    const shapes = this.shapes; const mtype = gm.marker_type || 'circle';
    const def = shapes && shapes.markers[mtype];
    const scale = this.store.ui.markerScale || this.store.config().marker_scale || 1;
    const wpx = Math.max(MIN_MARKER_PX, (gm.width || 5) * scale * this.pxPerM(gm.lat, zoom));
    if (!def) { ctx.fillStyle = s.primary || '#f80'; ctx.beginPath(); ctx.arc(c.x, c.y, wpx / 2, 0, 2 * Math.PI); ctx.fill(); return this.dotPath(c, wpx / 2); }
    const f = wpx / def.width;
    const hit = new Path2D();
    ctx.globalAlpha = s.fill_opacity === undefined ? 1 : s.fill_opacity;
    for (const poly of def.polys) {
      const p = new Path2D();
      poly.pts.forEach((pt, i) => { const x = c.x + (pt[0] - def.ctr[0]) * f, y = c.y - (pt[1] - def.ctr[1]) * f; if (i === 0) p.moveTo(x, y); else p.lineTo(x, y); });
      p.closePath();
      const fill = poly.fill === 'primary' ? s.primary : poly.fill === 'secondary' ? s.secondary : poly.fill;
      if (fill) { ctx.fillStyle = fill; ctx.fill(p); }
      const stroke = poly.stroke === 'edge' ? (s.edge || '#000') : poly.stroke;
      if (stroke) { ctx.lineWidth = poly.width || 1; ctx.strokeStyle = stroke; ctx.stroke(p); }
      hit.addPath(p);
    }
    ctx.globalAlpha = 1;
    return hit;
  },

  drawTextbox(ctx, c, g) {
    const s = g.style; const lines = (g.extra && g.extra.messages) || [g.label];
    const fs = s.fsize || 10;
    ctx.fillStyle = s.text || '#fff'; ctx.font = `${fs}px sans-serif`;
    lines.forEach((line, i) => ctx.fillText(line, c.x, c.y + i * fs * 1.5));
  },

  drawGrid(ctx, gm) {
    const o = this.project(gm.corner[0], gm.corner[1]);
    const e = this.project(gm.east[0], gm.east[1]);
    const n = this.project(gm.north[0], gm.north[1]);
    const ix = (e.x - o.x) / gm.nx, iy = (e.y - o.y) / gm.nx, jx = (n.x - o.x) / gm.ny, jy = (n.y - o.y) / gm.ny;
    const cell = (i, j) => [o.x + i * ix + j * jx, o.y + i * iy + j * jy];
    const quad = (p, i, j) => {
      p.moveTo(...cell(i, j)); p.lineTo(...cell(i + 1, j)); p.lineTo(...cell(i + 1, j + 1)); p.lineTo(...cell(i, j + 1)); p.closePath();
    };
    const opacity = this.store.ui.gridOpacity !== undefined ? this.store.ui.gridOpacity : this.store.config().grid_opaqueness;
    const range = gm.max - gm.min;
    if (range > 0) {
      const buckets = new Map();
      for (let c = 0; c < gm.cols.length; c++) {
        const pct = Math.min(1, Math.max(0, (gm.vals[c] - gm.min) / range));
        const b = Math.max(0, Math.floor(pct * JET_SIZE - 0.5));
        if (!buckets.has(b)) buckets.set(b, new Path2D());
        quad(buckets.get(b), gm.cols[c], gm.rows[c]);
      }
      ctx.globalAlpha = opacity;
      for (const [b, p] of buckets) { ctx.fillStyle = JET[b]; ctx.fill(p); }
    }
    if (Math.hypot(ix, iy) >= GRID_MIN_EDGE_PX) {
      const edges = new Path2D();
      for (let c = 0; c < gm.cols.length; c++) quad(edges, gm.cols[c], gm.rows[c]);
      ctx.globalAlpha = opacity * 0.6; ctx.strokeStyle = '#999'; ctx.lineWidth = 0.5; ctx.stroke(edges);
    }
    ctx.globalAlpha = 1;
  },

  drawOpArea(ctx, area, labelsOn) {
    const p = this.pathOf(area.pts);
    if (area.looped) p.closePath();
    ctx.strokeStyle = area.lcolor; ctx.lineWidth = area.lwidth; ctx.stroke(p);
    if (!labelsOn) return;
    ctx.fillStyle = area.lcolor; ctx.font = '10px sans-serif';
    area.pts.forEach((pt, i) => { if (area.labels[i]) { const c = this.project(pt[0], pt[1]); ctx.fillText(area.labels[i], c.x + 3, c.y - 3); } });
  },

  drawDatum(ctx) {
    const o = this.store.hello.origin, d = this.store.config().datum; if (!o) return;
    const c = this.project(o.lat, o.lon), size = this.store.ui.datumSize || d.size;
    ctx.fillStyle = d.color; ctx.beginPath(); ctx.arc(c.x, c.y, size, 0, 2 * Math.PI); ctx.fill();
  },

  drawDrop(ctx, d) {
    const c = this.project(d.lat, d.lon);
    ctx.fillStyle = '#ff6720'; ctx.beginPath(); ctx.arc(c.x, c.y, 3, 0, 2 * Math.PI); ctx.fill();
    ctx.fillStyle = '#fff'; ctx.font = '11px sans-serif'; ctx.fillText(d.label, c.x + 5, c.y - 5);
  },

  drawPin(ctx, pin) {
    const c = this.project(pin.lat, pin.lon);
    ctx.strokeStyle = '#ff6720'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(c.x - 9, c.y); ctx.lineTo(c.x + 9, c.y); ctx.moveTo(c.x, c.y - 9); ctx.lineTo(c.x, c.y + 9); ctx.stroke();
    ctx.beginPath(); ctx.arc(c.x, c.y, 6, 0, 2 * Math.PI); ctx.stroke();
  },

  drawDevice(ctx, d, zoom) {
    const c = this.project(d.lat, d.lon);
    if (d.acc) {
      const r = d.acc * this.pxPerM(d.lat, zoom);
      ctx.fillStyle = 'rgba(57,135,229,0.15)'; ctx.strokeStyle = 'rgba(57,135,229,0.6)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
    }
    if (d.hdg !== null && d.hdg !== undefined && !Number.isNaN(d.hdg)) {
      const a = (d.hdg - 90) * Math.PI / 180;
      ctx.strokeStyle = '#3987e5'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.lineTo(c.x + 18 * Math.cos(a), c.y + 18 * Math.sin(a)); ctx.stroke();
    }
    ctx.fillStyle = '#3987e5'; ctx.strokeStyle = '#fff'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(c.x, c.y, 6, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.font = '11px sans-serif'; ctx.fillText('me', c.x + 9, c.y - 8);
  },

  drawDrawing(ctx, d) {
    const cs = d.pts.map(p => this.project(p[0], p[1]));
    ctx.strokeStyle = '#ff6720'; ctx.lineWidth = 2; ctx.setLineDash([6, 4]);
    if (d.type === 'circle' && cs.length === 1 && d.radiusPx) { ctx.beginPath(); ctx.arc(cs[0].x, cs[0].y, d.radiusPx, 0, 2 * Math.PI); ctx.stroke(); }
    else if (cs.length) {
      ctx.beginPath(); cs.forEach((c, i) => i ? ctx.lineTo(c.x, c.y) : ctx.moveTo(c.x, c.y));
      if (d.cursor) { const cc = this.project(d.cursor[0], d.cursor[1]); ctx.lineTo(cc.x, cc.y); }
      if (d.type === 'polygon' && cs.length > 1) ctx.lineTo(cs[0].x, cs[0].y);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.fillStyle = '#ff6720';
    for (const c of cs) { ctx.beginPath(); ctx.arc(c.x, c.y, 3, 0, 2 * Math.PI); ctx.fill(); }
  },

  drawTrail(ctx, v, now, zoom) {
    const cfg = this.store.config().trails;
    let trail = v.trail || [];
    if (cfg.seconds > 0) trail = trail.filter(t => now - t[0] <= cfg.seconds);
    if (cfg.length > 0 && trail.length > cfg.length) trail = trail.slice(trail.length - cfg.length);
    if (!trail.length) return;
    const color = cfg.color || '#ffffff';
    const r = Math.max(0.5, cfg.point_size || 1);
    const cs = trail.map(t => this.project(t[1], t[2]));
    if (this.store.layers.trails_connect) {
      ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.globalAlpha = 0.7; ctx.beginPath();
      cs.forEach((c, i) => i ? ctx.lineTo(c.x, c.y) : ctx.moveTo(c.x, c.y)); ctx.stroke(); ctx.globalAlpha = 1;
    }
    ctx.fillStyle = color;
    for (const c of cs) { ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, 2 * Math.PI); ctx.fill(); }
  },

  vehicleColor(v) {
    const vc = this.store.config().vehicles;
    let color = v.name === this.store.activeVname ? vc.active_color : vc.inactive_color;
    if (v.color) color = v.color;
    if (vc.vcolors && vc.vcolors[v.name.toLowerCase()]) color = vc.vcolors[v.name.toLowerCase()];
    return color || '#ff0';
  },

  drawVehicle(ctx, v, now, zoom) {
    const shapes = this.shapes; if (!shapes) return;
    const vc = this.store.config().vehicles;
    const c = this.project(v.lat, v.lon);
    const typeName = shapes.aliases[v.type] || (shapes.vehicles[v.type] ? v.type : 'default');
    const def = shapes.vehicles[typeName] || shapes.vehicles.default;
    const ppm = this.pxPerM(v.lat, zoom);
    let f;
    if (v.length > 0) {
      const lenPx = v.length * vc.shape_scale * ppm;
      f = Math.max(lenPx, MIN_VEHICLE_PX) / def.length;
    } else f = Math.max(ppm, MIN_VEHICLE_PX / def.length);
    const body = this.vehicleColor(v);
    const fin = (v.raw_type || '').includes('bcray') ? '#000' : body;
    const hdg = (v.hdg + (v.thrust_reverse ? 180 : 0)) * Math.PI / 180;
    const half = def.base / 2;
    ctx.save(); ctx.translate(c.x, c.y); ctx.rotate(hdg); ctx.globalAlpha = v.opacity === undefined ? 1 : v.opacity;
    const hit = new Path2D();
    for (const poly of def.polys) {
      if (poly.tag === 'basefin' && (v.raw_type || '').includes('crayx')) continue;
      let ox = -def.ctr[0], oy = -def.ctr[1];
      if (def.base > 0) { if (poly.offset === 'hull1') ox = -(def.ctr[0] + half); else if (poly.offset === 'hull2') ox = def.ctr[0] + half; else ox = 0; }
      const p = new Path2D();
      poly.pts.forEach((pt, i) => { const x = (pt[0] + ox) * f, y = -(pt[1] + oy) * f; if (i === 0) p.moveTo(x, y); else p.lineTo(x, y); });
      p.closePath();
      const fill = poly.fill === 'body' ? body : poly.fill === 'fin' ? fin : poly.fill;
      if (fill) { ctx.fillStyle = fill; ctx.fill(p); }
      const stroke = poly.stroke === 'outline' ? '#000' : poly.stroke === 'body' ? body : poly.stroke;
      if (stroke) { ctx.lineWidth = poly.width || 1; ctx.strokeStyle = stroke; ctx.stroke(p); }
      const m = new DOMMatrix().translate(c.x, c.y).rotate(hdg * 180 / Math.PI);
      hit.addPath(p, m);
    }
    ctx.restore();
    if (v.name === this.store.activeVname) {
      ctx.strokeStyle = '#ff6720'; ctx.lineWidth = 1.5; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.arc(c.x, c.y, Math.max(12, def.length * f * 0.6), 0, 2 * Math.PI); ctx.stroke(); ctx.setLineDash([]);
    }
    this.hits.push({ type: 'vehicle', id: v.name, path: hit });
    // label
    const age = now - v.recv_time;
    let label = this.vehicleLabel(v, vc);
    if (age > vc.stale_report_thresh) label = `${v.name} (Stale Report: ${age.toFixed(0)})`;
    if (label) {
      ctx.font = (zoom > 17 ? '12px' : '11px') + ' sans-serif';
      ctx.fillStyle = age > vc.stale_report_thresh ? '#e2b93b' : (vc.name_color || '#fff');
      ctx.fillText(label, c.x + 8, c.y - 8);
    }
  },

  vehicleLabel(v, vc) {
    const mode = this.store.ui.nameMode || vc.name_mode;
    if (mode === 'off') return '';
    if (mode === 'names+mode') return v.name + (v.mode ? ` (${v.mode})` : '') + (v.allstop && v.allstop !== 'clear' ? ` (${v.allstop})` : '');
    if (mode === 'names+shortmode') return v.name + (v.mode ? ` (${shortenMode(v.mode)})` : '');
    if (mode === 'names+auxmode') return v.name + (v.mode_aux ? ` (${v.mode_aux})` : '');
    if (mode === 'names+depth') return v.name + (v.dep !== null && v.dep !== undefined ? ` (depth=${v.dep.toFixed(1)})` : '');
    return v.name;
  },

  // ---------------------------------------------------------------- hit test
  // Fingers are wider than cursors: on a coarse pointer the tolerance grows.
  hitTest(pt) {
    const ctx = this._canvas.getContext('2d');
    const x = pt.x * this._dpr, y = pt.y * this._dpr;
    const tol = (this._coarse ? 18 : 6) * this._dpr;
    for (let i = this.hits.length - 1; i >= 0; i--) {
      const h = this.hits[i];
      if (ctx.isPointInPath(h.path, x, y)) return h;
      if (h.type === 'vehicle' && !this._coarse) continue;
      ctx.lineWidth = tol;
      if (ctx.isPointInStroke(h.path, x, y)) return h;
    }
    return null;
  },
});

function shortenMode(mode) {
  // MODE@ACTIVE:LOITERING$... -> LOITERING (last token of each group)
  return mode.split('$').map(g => { const s = g.split('@').pop(); return s.split(':').pop(); }).join(', ');
}

export function MoosCanvas(store) { return new MoosCanvasLayer(store); }
