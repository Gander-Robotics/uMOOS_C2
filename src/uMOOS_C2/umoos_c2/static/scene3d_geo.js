// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// MOOS geometry in the 3D view: every VIEW_* kind, op areas, datum and drop points,
// draped on the local surface (water level, or ground where it is higher). Objects are
// rebuilt only when their revision changes; pulses, markers and labels update per frame.
import { JET } from './layers/canvas.js';

const LIFT = 0.15;
const STEP = 8;
const MIN_MARKER_PX = 10;
const HALO = '#0b1428';
const LABEL_BG = 'rgba(8,12,20,0.55)';
const ORDER = ['grid', 'polygon', 'seglist', 'seglr', 'circle', 'oval', 'arrow', 'point', 'vector', 'wedge',
  'range_pulse', 'comms_pulse', 'marker', 'textbox'];

export class Geo3D {
  constructor(view) {
    this.view = view;
    this.store = view.store;
    this.T = view.T;
    this.k = view.k;
    this.group = new this.T.Group();
    this.group.name = 'umc2_geo';
    this.k.scene.add(this.group);
    this.objs = new Map();      // id -> {rev, kind, obj, labels: [], anim}
    this.extras = new Map();    // 'oparea:i' | 'datum' | 'drop:i' -> obj
    this.lineMats = [];
    this.dirty = true;
    this.shapes = null;
    fetch('/static/shapes.json').then((r) => r.json()).then((s) => { this.shapes = s; this.rebuildAll(); });
    this.store.on('geo', () => { this.dirty = true; });
    this.store.on('layers', () => this.applyLayers());
    this.store.on('ui', () => this.syncExtras());
    this.syncExtras();
  }

  // --- coordinates ---

  local(lat, lon) {
    const [E, N] = this.k.toUTM.forward([lon, lat]);
    return [E - this.k.meta.utm_center[0], -(N - this.k.meta.utm_center[1])];
  }

  y(x, z) { return this.k.surfaceY(x, z) + LIFT; }

  // lat/lon list -> draped Vector3 list, long edges split so the line follows the surface
  drape(pts, closed) {
    const T = this.T, out = [];
    const xz = pts.map(([la, lo]) => this.local(la, lo));
    if (closed && xz.length > 2) xz.push(xz[0]);
    for (let i = 0; i < xz.length; i++) {
      const [x, z] = xz[i];
      if (i > 0) {
        const [px, pz] = xz[i - 1];
        const n = Math.floor(Math.hypot(x - px, z - pz) / STEP);
        for (let s = 1; s <= n; s++) {
          const f = s / (n + 1), sx = px + (x - px) * f, sz = pz + (z - pz) * f;
          out.push(new T.Vector3(sx, this.y(sx, sz), sz));
        }
      }
      out.push(new T.Vector3(x, this.y(x, z), z));
    }
    return out;
  }

  // --- primitives ---

  // a line with a dark halo so light colors stay readable over pale water
  line(points, color, width, opacity = 1) {
    const T = this.T;
    const g = new T.LineGeometry();
    g.setPositions(points.flatMap((p) => [p.x, p.y, p.z]));
    const w = Math.max(1.5, width || 1);
    const grp = new T.Group();
    [[HALO, w + 2.5, 0.55 * opacity, 4], [color, w, opacity, 5]].forEach(([c, lw, op, order]) => {
      const m = new T.LineMaterial({ color: new T.Color(c), linewidth: lw, transparent: op < 1, opacity: op });
      m.resolution.set(this.k.renderer.domElement.clientWidth, this.k.renderer.domElement.clientHeight);
      this.lineMats.push(m);
      const l = new T.Line2(g, m);
      l.computeLineDistances();
      l.renderOrder = order;
      grp.add(l);
    });
    return grp;
  }

  fill(pts, color, opacity) {
    const T = this.T;
    const xz = pts.map(([la, lo]) => this.local(la, lo));
    if (xz.length < 3) return null;
    const h = xz.reduce((a, [x, z]) => Math.max(a, this.y(x, z)), -1e9) - LIFT / 2;
    const shape = new T.Shape(xz.map(([x, z]) => new T.Vector2(x, -z)));
    const g = new T.ShapeGeometry(shape);
    g.rotateX(-Math.PI / 2);
    g.translate(0, h, 0);
    const m = new T.MeshBasicMaterial({ color: new T.Color(color), transparent: true, opacity, depthWrite: false, side: T.DoubleSide });
    const mesh = new T.Mesh(g, m);
    mesh.renderOrder = 3;
    return mesh;
  }

  dots(points, color, sizePx) {
    const T = this.T;
    const g = new T.BufferGeometry().setFromPoints(points);
    const m = new T.PointsMaterial({ color: new T.Color(color), size: Math.max(2, sizePx), sizeAttenuation: false,
      map: this.discTexture(), alphaTest: 0.5, transparent: true });
    const p = new T.Points(g, m);
    p.renderOrder = 5;
    return p;
  }

  discTexture() {
    if (this._disc) return this._disc;
    const cv = this.view.win.document.createElement('canvas');
    cv.width = cv.height = 32;
    const c = cv.getContext('2d');
    c.fillStyle = '#fff'; c.beginPath(); c.arc(16, 16, 15, 0, 2 * Math.PI); c.fill();
    this._disc = new this.T.CanvasTexture(cv);
    return this._disc;
  }

  text(lines, color, px = 13, bg = LABEL_BG) {
    const T = this.T, doc = this.view.win.document;
    const cv = doc.createElement('canvas'), c = cv.getContext('2d');
    const font = `500 ${px * 2}px system-ui, sans-serif`;
    c.font = font;
    const w = Math.max(...lines.map((s) => c.measureText(s).width));
    cv.width = Math.ceil(w) + 10; cv.height = lines.length * px * 2.4 + 6;
    c.font = font;
    if (bg) { c.fillStyle = bg; c.fillRect(0, 0, cv.width, cv.height); }
    c.fillStyle = color || '#fff'; c.textBaseline = 'top';
    lines.forEach((s, i) => c.fillText(s, 5, 4 + i * px * 2.4));
    const tex = new T.CanvasTexture(cv);
    tex.encoding = T.sRGBEncoding;
    const sp = new T.Sprite(new T.SpriteMaterial({ map: tex, sizeAttenuation: false, depthTest: false }));
    sp.center.set(0, 0);
    sp.scale.set(0.00045 * cv.width, 0.00045 * cv.height, 1);
    sp.renderOrder = 9;
    return sp;
  }

  head(a, b, size, color) {
    const T = this.T;
    const d = new T.Vector3().subVectors(b, a).setY(0).normalize();
    const side = new T.Vector3(-d.z, 0, d.x);
    const back = b.clone().addScaledVector(d, -size);
    return this.line([back.clone().addScaledVector(side, size * 0.45), b, back.clone().addScaledVector(side, -size * 0.45)], color, 2);
  }

  // --- build one geo object ---

  build(g) {
    const T = this.T, s = g.style || {}, gm = g.geom, kind = g.kind;
    const grp = new T.Group();
    const rec = { rev: g.rev, kind, obj: grp, labels: [], anim: null };
    let labelAt = null;
    if (gm.type === 'grid') { this.buildGrid(grp, gm); return rec; }
    if (gm.type === 'path') {
      if (!gm.pts.length) return rec;
      const closed = gm.closed || kind === 'polygon';
      if (s.fill && closed) {
        const f = this.fill(gm.pts, s.fill, kind === 'comms_pulse' ? (gm.fill || 0.35) : (s.fill_opacity ?? 0.3));
        if (f) grp.add(f);
        if (kind === 'comms_pulse') rec.anim = { type: 'fade', mesh: f, base: gm.fill || 0.35, duration: gm.duration || 3, time: g.time };
      }
      const pts = this.drape(gm.pts, closed);
      if (s.edge) grp.add(this.line(pts, s.edge, s.edge_size));
      if (kind === 'seglr' && gm.ray_end) {
        const last = gm.pts[gm.pts.length - 1];
        const ray = this.drape([last, gm.ray_end], false);
        grp.add(this.line(ray, s.edge || '#fff', s.edge_size), this.head(ray[0], ray[ray.length - 1], gm.head_size || 3, s.edge || '#fff'));
      }
      if (s.vertex && s.vertex_size > 0 && !['comms_pulse', 'arrow', 'wedge', 'oval'].includes(kind)) {
        grp.add(this.dots(gm.pts.map(([la, lo]) => { const [x, z] = this.local(la, lo); return new T.Vector3(x, this.y(x, z), z); }), s.vertex, s.vertex_size * 2));
      }
      if (gm.tags && s.label) {
        for (const [i, j, tag] of gm.tags) {
          if (!gm.pts[i] || !gm.pts[j]) continue;
          const sp = this.text([tag], s.label, 10);
          const [a, b] = [this.local(...gm.pts[i]), this.local(...gm.pts[j])];
          const x = (a[0] + b[0]) / 2, z = (a[1] + b[1]) / 2;
          sp.position.set(x, this.y(x, z), z);
          grp.add(sp); rec.labels.push(sp);
        }
      }
      const xz = gm.pts.map(([la, lo]) => this.local(la, lo));
      const x = xz.reduce((a, p) => a + p[0], 0) / xz.length, z = xz.reduce((a, p) => a + p[1], 0) / xz.length;
      labelAt = new T.Vector3(x, this.y(x, z), z);
    } else if (gm.type === 'point') {
      const [x, z] = this.local(gm.lat, gm.lon);
      const p = new T.Vector3(x, this.y(x, z), z);
      if (kind === 'marker') { this.buildMarker(grp, rec, p, gm, s); labelAt = p; }
      else if (kind === 'textbox') {
        const sp = this.text((g.extra && g.extra.messages) || [g.label], s.text || '#fff', s.fsize || 10);
        sp.position.copy(p); grp.add(sp); rec.labels.push(sp); rec.textbox = true;
      } else {
        if (s.vertex) grp.add(this.dots([p], s.vertex, Math.max(2, s.vertex_size || 2) * 2));
        labelAt = p;
      }
    } else if (gm.type === 'circle' || gm.type === 'pulse') {
      const ring = this.ring(gm.lat, gm.lon, gm.radius);
      if (gm.type === 'pulse') {
        const [x, z] = this.local(gm.lat, gm.lon), y = this.y(x, z);
        const unit = new T.Group(); unit.position.set(x, y, z);
        const pts = [];
        for (let i = 0; i <= 64; i++) { const a = (i / 64) * 2 * Math.PI; pts.push(new T.Vector3(Math.cos(a), 0, Math.sin(a))); }
        let fillMesh = null, edge = null;
        if (s.fill) {
          fillMesh = new T.Mesh(new T.CircleGeometry(1, 64).rotateX(-Math.PI / 2),
            new T.MeshBasicMaterial({ color: new T.Color(s.fill), transparent: true, opacity: gm.fill, depthWrite: false, side: T.DoubleSide }));
          fillMesh.renderOrder = 3; unit.add(fillMesh);
        }
        if (s.edge) { edge = this.line(pts, s.edge, s.edge_size); unit.add(edge); }
        grp.add(unit);
        rec.anim = { type: 'pulse', unit, fillMesh, edge, gm, time: g.time };
        return rec;
      }
      if (s.fill) { const f = this.fill(ring, s.fill, s.fill_opacity ?? 0.3); if (f) grp.add(f); }
      if (s.edge) grp.add(this.line(this.drape(ring, true), s.edge, s.edge_size));
      const [x, z] = this.local(gm.lat, gm.lon);
      labelAt = new T.Vector3(x, this.y(x, z), z);
    } else if (gm.type === 'vector') {
      const [x, z] = this.local(gm.lat, gm.lon), [tx, tz] = this.local(gm.tip[0], gm.tip[1]);
      const zf = this.store.ui.vectorZoom || 2.0;
      const bx = x + (tx - x) * zf, bz = z + (tz - z) * zf;
      const a = new T.Vector3(x, this.y(x, z), z), b = new T.Vector3(bx, this.y(bx, bz), bz);
      grp.add(this.line([a, b], s.edge || '#ff0', s.edge_size), this.head(a, b, gm.head_size || 4, s.edge || '#ff0'));
      if (s.vertex) grp.add(this.dots([a], s.vertex, (s.vertex_size || 2) * 2));
      labelAt = b;
    }
    const text = (g.extra && g.extra.msg) || g.label;
    if (labelAt && text && text !== '_null_' && s.label) {
      const sp = this.text([text], s.label, 11);
      sp.position.copy(labelAt); sp.userData.label = true;
      grp.add(sp); rec.labels.push(sp);
    }
    return rec;
  }

  ring(lat, lon, r) {
    const [x, z] = this.local(lat, lon), pts = [];
    for (let i = 0; i < 72; i++) {
      const a = (i / 72) * 2 * Math.PI;
      const [E, N] = [x + this.k.meta.utm_center[0] + r * Math.cos(a), -z + this.k.meta.utm_center[1] + r * Math.sin(a)];
      const [lo, la] = this.k.toLL.forward([E, N]);
      pts.push([la, lo]);
    }
    return pts;
  }

  buildGrid(grp, gm) {
    const T = this.T;
    const [ox, oz] = this.local(gm.corner[0], gm.corner[1]);
    const [ex, ez] = this.local(gm.east[0], gm.east[1]);
    const [nx, nz] = this.local(gm.north[0], gm.north[1]);
    const ix = (ex - ox) / gm.nx, iz = (ez - oz) / gm.nx, jx = (nx - ox) / gm.ny, jz = (nz - oz) / gm.ny;
    const h = this.y(ox + (ex - ox) / 2 + (nx - ox) / 2, oz + (ez - oz) / 2 + (nz - oz) / 2) - LIFT / 2;
    const range = gm.max - gm.min;
    const pos = [], col = [];
    const c = new T.Color();
    for (let k = 0; k < gm.cols.length; k++) {
      const i = gm.cols[k], j = gm.rows[k];
      const p = (a, b) => [ox + a * ix + b * jx, h, oz + a * iz + b * jz];
      const q = [p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)];
      if (range > 0) {
        const pct = Math.min(1, Math.max(0, (gm.vals[k] - gm.min) / range));
        c.setStyle(JET[Math.max(0, Math.floor(pct * JET.length - 0.5))]);
      } else c.set(0x888888);
      for (const v of [q[0], q[1], q[2], q[0], q[2], q[3]]) { pos.push(...v); col.push(c.r, c.g, c.b); }
    }
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
    g.setAttribute('color', new T.Float32BufferAttribute(col, 3));
    const opacity = this.store.ui.gridOpacity !== undefined ? this.store.ui.gridOpacity : this.store.config().grid_opaqueness;
    const mesh = new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: range > 0 ? opacity : opacity * 0.3,
      depthWrite: false, side: T.DoubleSide }));
    mesh.renderOrder = 3;
    grp.add(mesh);
  }

  buildMarker(grp, rec, p, gm, s) {
    const T = this.T;
    const def = this.shapes && this.shapes.markers[gm.marker_type || 'circle'];
    const body = new T.Group();
    body.position.copy(p);
    const w = (gm.width || 5) * (this.store.ui.markerScale || this.store.config().marker_scale || 1);
    if (!def) {
      body.add(new T.Mesh(new T.CircleGeometry(0.5, 32).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: new T.Color(s.primary || '#f80'), side: T.DoubleSide })));
    } else {
      for (const poly of def.polys) {
        const fill = poly.fill === 'primary' ? s.primary : poly.fill === 'secondary' ? s.secondary : poly.fill;
        if (!fill) continue;
        const shape = new T.Shape(poly.pts.map(([x, y]) => new T.Vector2((x - def.ctr[0]) / def.width, (y - def.ctr[1]) / def.width)));
        const g = new T.ShapeGeometry(shape).rotateX(-Math.PI / 2);
        const m = new T.MeshBasicMaterial({ color: new T.Color(fill), side: T.DoubleSide, transparent: true, opacity: s.fill_opacity ?? 1, depthWrite: false });
        const mesh = new T.Mesh(g, m); mesh.renderOrder = 6; body.add(mesh);
      }
    }
    grp.add(body);
    rec.anim = { type: 'marker', body, width: w };
  }

  // --- sync ---

  on(key) { return this.store.layers[key] !== false; }

  sync() {
    if (!this.dirty) return;
    this.dirty = false;
    const seen = new Set();
    for (const g of this.store.geo.values()) {
      seen.add(g.id);
      const old = this.objs.get(g.id);
      if (old && old.rev === g.rev) continue;
      if (old) this.drop(old);
      const rec = this.build(g);
      rec.obj.renderOrder = ORDER.indexOf(g.kind);
      this.group.add(rec.obj);
      this.objs.set(g.id, rec);
      this.visibility(rec);
    }
    for (const [id, rec] of this.objs) if (!seen.has(id)) { this.drop(rec); this.objs.delete(id); }
  }

  drop(rec) {
    this.group.remove(rec.obj);
    rec.obj.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        const i = this.lineMats.indexOf(o.material);
        if (i >= 0) this.lineMats.splice(i, 1);
        if (o.material.map && o.material.map !== this._disc) o.material.map.dispose();
        o.material.dispose();
      }
    });
  }

  rebuildAll() {
    for (const rec of this.objs.values()) this.drop(rec);
    this.objs.clear();
    this.dirty = true;
    this.syncExtras();
  }

  visibility(rec) {
    rec.obj.visible = this.on(rec.kind);
    const lab = rec.textbox || this.on(rec.kind + '_labels');
    for (const sp of rec.labels) sp.visible = lab;
  }

  applyLayers() {
    for (const rec of this.objs.values()) this.visibility(rec);
    this.syncExtras();
  }

  syncExtras() {
    for (const o of this.extras.values()) this.drop({ obj: o });
    this.extras.clear();
    const T = this.T, h = this.store.hello;
    if (!h) return;
    if (this.on('oparea')) {
      (h.op_areas || []).forEach((a, i) => {
        const grp = new T.Group();
        const pts = this.drape(a.pts, a.looped);
        grp.add(this.line(pts, a.lcolor, a.lwidth));
        if (this.on('oparea_labels')) a.pts.forEach((pt, j) => {
          if (!a.labels[j]) return;
          const sp = this.text([a.labels[j]], a.lcolor, 10);
          const [x, z] = this.local(pt[0], pt[1]); sp.position.set(x, this.y(x, z), z); grp.add(sp);
        });
        this.group.add(grp); this.extras.set(`oparea:${i}`, grp);
      });
    }
    if (this.store.layers.datum) {
      const [x, z] = this.local(h.origin.lat, h.origin.lon), d = h.config.datum;
      const p = this.dots([new T.Vector3(x, this.y(x, z), z)], d.color, (this.store.ui.datumSize || d.size) * 2);
      this.group.add(p); this.extras.set('datum', p);
    }
    if (this.on('drop')) {
      (this.store.ui.dropPoints || []).forEach((d, i) => {
        const grp = new T.Group();
        const [x, z] = this.local(d.lat, d.lon), p = new T.Vector3(x, this.y(x, z), z);
        grp.add(this.dots([p], '#ff6720', 6));
        const sp = this.text([d.label], '#fff', 11); sp.position.copy(p); grp.add(sp);
        this.group.add(grp); this.extras.set(`drop:${i}`, grp);
      });
    }
  }

  frame() {
    this.sync();
    const k = this.k, T = this.T, cam = k.camera;
    const w = k.renderer.domElement.clientWidth, hgt = k.renderer.domElement.clientHeight;
    for (const m of this.lineMats) m.resolution.set(w, hgt);
    const now = this.store.moosNow();
    for (const rec of this.objs.values()) {
      const a = rec.anim;
      if (!a || !rec.obj.visible) continue;
      if (a.type === 'marker') {
        const d = cam.position.distanceTo(a.body.position);
        const pxPerM = hgt / (2 * d * Math.tan(T.MathUtils.degToRad(cam.fov / 2)));
        a.body.scale.setScalar(Math.max(a.width, MIN_MARKER_PX / pxPerM));
      } else if (a.type === 'pulse') {
        const gm = a.gm, el = now - (a.time || now);
        const live = el >= 0 && el <= gm.duration + (gm.linger || 0);
        a.unit.visible = live;
        if (!live) continue;
        const pct = gm.duration > 0 ? Math.min(1, el / gm.duration) : 1;
        a.unit.scale.set(Math.max(1e-3, gm.radius * pct), 1, Math.max(1e-3, gm.radius * pct));
        if (a.fillMesh) a.fillMesh.material.opacity = gm.fill_invariant ? gm.fill : gm.fill * Math.max(0, 1 - el / gm.duration);
      } else if (a.type === 'fade' && a.mesh) {
        const el = now - (a.time || now);
        a.mesh.visible = el <= a.duration;
        a.mesh.material.opacity = Math.max(0, a.base * (1 - el / a.duration));
      }
    }
  }
}
