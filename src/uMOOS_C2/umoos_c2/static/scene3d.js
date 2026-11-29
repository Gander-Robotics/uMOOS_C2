// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// 3D view: the configured world-box scene in an iframe over the map, with the live
// fleet drawn into it through the viewer's __sandbox.three handle (same origin).
import { Geo3D } from './scene3d_geo.js';

const MIN_PX = 36;
const TRAIL_MAX = 3000;
const UNDERWATER = 0x0e3b45;

export class Scene3D {
  constructor(store, mapView) {
    this.store = store;
    this.mapView = mapView;
    this.on = false;
    this.ready = false;
    this.follow = '';
    this.trueScale = false;
    this.trails = true;
    this.vehicles = new Map();   // name -> {root, model, label, trail, pts, key, lastReport}
    this.models = new Map();     // url -> Promise<gltf scene>
    this.wrap = null;
  }

  available() { return !!(this.store.hello && this.store.hello.scene3d); }

  toggle(force) {
    if (!this.available()) return false;
    this.on = force === undefined ? !this.on : !!force;
    if (this.on && !this.wrap) this._mount();
    this.wrap.classList.toggle('hidden', !this.on);
    this.store.emit('scene3d', this.on);
    return this.on;
  }

  _mount() {
    const h = this.store.hello;
    this.wrap = document.createElement('div');
    this.wrap.className = 'scene3d';
    const c = this._center();
    this.iframe = document.createElement('iframe');
    this.iframe.title = h.scene3d.title || '3D scene';
    this.iframe.src = `${h.scene3d.url}#@${c.lat.toFixed(6)},${c.lon.toFixed(6)},120,210,30`;
    this.bar = document.createElement('div');
    this.bar.className = 'scene3d-bar';
    this.wrap.append(this.iframe, this.bar);
    this.mapView.map.getContainer().appendChild(this.wrap);
    for (const ev of ['mousedown', 'wheel', 'touchstart', 'dblclick', 'contextmenu'])
      this.wrap.addEventListener(ev, (e) => e.stopPropagation());
    this.iframe.addEventListener('load', () => this._attach());
    this.store.on('vehicles', () => {
      const names = [...this.store.vehicles.keys()].sort().join('|');
      if (names !== this.names) { this.names = names; this._renderBar(); }
    });
    this._renderBar();
  }

  _center() {
    const v = this.store.activeVehicle() || [...this.store.vehicles.values()].find((x) => x.lat !== null && x.lat !== undefined);
    if (v) return { lat: v.lat, lon: v.lon };
    const ll = this.mapView.map.getCenter();
    return { lat: ll.lat, lon: ll.lng };
  }

  _attach() {
    const win = this.iframe.contentWindow;
    const go = () => {
      const sb = win.__sandbox;
      if (!sb || !sb.three) return false;
      this.win = win; this.T = win.THREE; this.sb = sb; this.k = sb.three;
      const home = win.document.getElementById('t-home');
      if (home) home.hidden = true;
      win.document.addEventListener('keydown', (ev) => { if (ev.key === '3') this.toggle(false); });
      this.k.waterMat.side = this.T.DoubleSide;
      this.k.controls.maxPolarAngle = Math.PI * 0.97;
      this.group = new this.T.Group();
      this.group.name = 'umc2_fleet';
      this.k.scene.add(this.group);
      this.background = this.k.scene.background;
      this.kd = (this.k.meta.scene && this.k.meta.scene.kd490_per_m) || 0.3;
      this.loader = new this.T.GLTFLoader();
      this.geo = new Geo3D(this);
      sb.frameHooks.push(() => this._frame());
      this.ready = true;
      return true;
    };
    if (!go()) win.addEventListener('sandbox-ready', go, { once: true });
  }

  // --- per-frame update ---

  _frame() {
    const T = this.T, k = this.k;
    const seen = new Set();
    const layers = this.store.layers;
    this.group.visible = layers.vehicles !== false;
    this.geo.frame();
    for (const v of this.store.vehicles.values()) {
      if (v.lat === null || v.lat === undefined || v.lon === null || v.lon === undefined) continue;
      seen.add(v.name);
      const e = this._entry(v);
      const p = this._local(v.lat, v.lon, v.dep || 0);
      e.root.position.copy(p);
      e.root.rotation.set(0, -T.MathUtils.degToRad((v.hdg || 0) - this._convergence(v.lat, v.lon)), 0);
      if (v.report_time !== e.lastReport) {
        e.lastReport = v.report_time;
        e.pts.push(p.x, p.y, p.z);
        if (e.pts.length > TRAIL_MAX * 3) e.pts.splice(0, e.pts.length - TRAIL_MAX * 3);
        e.trail.geometry.setAttribute('position', new T.Float32BufferAttribute(e.pts, 3));
        e.trail.geometry.computeBoundingSphere();
      }
      e.trail.visible = this.trails && layers.trails !== false;
      this._scale(e);
    }
    for (const [name, e] of this.vehicles) {
      if (!seen.has(name)) { this.group.remove(e.root); this.group.remove(e.trail); this.vehicles.delete(name); }
    }
    this._followCam();
    this._water();
  }

  _local(lat, lon, dep) {
    const [E, N] = this.k.toUTM.forward([lon, lat]);
    const x = E - this.k.meta.utm_center[0], z = -(N - this.k.meta.utm_center[1]);
    let wl = this.k.waterLevelAt(x, z);
    if (!Number.isFinite(wl)) wl = (this.k.meta.scene && this.k.meta.scene.water_level_navd88_m) || 0;
    return new this.T.Vector3(x, wl - dep, z);
  }

  _convergence(lat, lon) {
    const a = this.k.toUTM.forward([lon, lat]), b = this.k.toUTM.forward([lon, lat + 1e-4]);
    return this.T.MathUtils.radToDeg(Math.atan2(b[0] - a[0], b[1] - a[1]));
  }

  _scale(e) {
    const cam = this.k.camera;
    if (!e.length) return;
    const d = cam.position.distanceTo(e.root.position);
    const pxPerM = this.k.renderer.domElement.clientHeight / (2 * d * Math.tan(this.T.MathUtils.degToRad(cam.fov / 2)));
    const s = this.trueScale ? 1 : Math.max(1, MIN_PX / (e.length * pxPerM));
    e.body.scale.setScalar(s);
    e.label.position.set(0, e.height * s + 0.5, 0);
  }

  _followCam() {
    const k = this.k;
    const dist = k.camera.position.distanceTo(k.controls.target);
    const near = Math.min(5, Math.max(0.02, dist / 400));
    if (Math.abs(near - k.camera.near) / k.camera.near > 0.2) { k.camera.near = near; k.camera.updateProjectionMatrix(); }
    const e = this.follow && this.vehicles.get(this.follow);
    if (!e) return;
    const delta = e.root.position.clone().sub(k.controls.target);
    k.controls.target.add(delta);
    k.camera.position.add(delta);
  }

  _water() {
    const k = this.k, T = this.T, cam = k.camera.position;
    const wl = k.waterLevelAt(cam.x, cam.z);
    const under = Number.isFinite(wl) && cam.y < wl;
    if (under && !this.under) {
      k.scene.fog = new T.Fog(UNDERWATER, 0, 3 / this.kd);
      k.scene.background = new T.Color(UNDERWATER);
    } else if (!under && this.under) {
      k.scene.fog = null;
      k.scene.background = this.background;
    }
    this.under = under;
  }

  // --- vehicles ---

  _modelFor(v) {
    const list = this.store.hello.vehicle_models || [];
    return list.find((m) => m.name === v.name) || list.find((m) => m.type && m.type === String(v.raw_type || v.type).toLowerCase())
      || list.find((m) => m.type && m.type === String(v.type).toLowerCase()) || null;
  }

  _entry(v) {
    const spec = this._modelFor(v);
    const key = spec ? spec.url : `shape:${v.type}:${v.length}`;
    const old = this.vehicles.get(v.name);
    if (old && old.key === key) { this._recolor(old, v); return old; }
    if (old) { this.group.remove(old.root); this.group.remove(old.trail); }
    const T = this.T;
    const root = new T.Group();
    const body = new T.Group();
    root.add(body);
    const color = new T.Color(v.color || '#ffd400');
    const trail = new T.Line(new T.BufferGeometry(), new T.LineBasicMaterial({ color, transparent: true, opacity: 0.85 }));
    trail.frustumCulled = false;
    const label = this._label(v.name);
    root.add(label);
    const e = { root, body, label, trail, pts: old ? old.pts : [], key, length: 0, height: 1, lastReport: null, color: v.color };
    if (spec) this._loadModel(spec, e); else this._shape(v, e, color);
    this.group.add(root, trail);
    this.vehicles.set(v.name, e);
    return e;
  }

  _recolor(e, v) {
    if (e.color === v.color) return;
    e.color = v.color;
    e.trail.material.color.set(v.color || '#ffd400');
    if (e.shapeMat) e.shapeMat.color.set(v.color || '#ffd400');
  }

  _shape(v, e, color) {
    const T = this.T;
    const L = v.length > 0 ? v.length : 4, B = L / 4, sub = ['auv', 'uuv', 'glider'].includes(String(v.type).toLowerCase());
    const shape = new T.Shape();
    shape.moveTo(0, -L / 2); shape.lineTo(B / 2, L / 4); shape.lineTo(B / 2, L / 2); shape.lineTo(-B / 2, L / 2);
    shape.lineTo(-B / 2, L / 4); shape.closePath();
    const g = new T.ExtrudeGeometry(shape, { depth: B / 2, bevelEnabled: false });
    g.rotateX(Math.PI / 2);
    g.translate(0, sub ? B / 4 : B / 2, 0);
    e.shapeMat = new T.MeshStandardMaterial({ color, roughness: 0.5 });
    e.body.add(new T.Mesh(g, e.shapeMat));
    e.length = L; e.height = B / 2;
  }

  _loadModel(spec, e) {
    if (!this.models.has(spec.url)) {
      this.models.set(spec.url, new Promise((res, rej) => this.loader.load(spec.url, (g) => res(g.scene), undefined, rej)));
    }
    this.models.get(spec.url).then((scene) => {
      const T = this.T;
      const m = scene.clone(true);
      m.scale.setScalar(spec.scale || 1);
      m.rotation.y = -T.MathUtils.degToRad(spec.yaw || 0);
      m.position.y = spec.z || 0;
      e.body.add(m);
      const box = new T.Box3().setFromObject(m);
      const size = box.getSize(new T.Vector3());
      e.length = Math.max(size.x, size.z); e.height = box.max.y;
    }).catch(() => this._shape({ type: 'ship', length: 4 }, e, new this.T.Color(e.color || '#ffd400')));
  }

  _label(text) {
    const T = this.T, doc = this.win.document;
    const cv = doc.createElement('canvas');
    const ctx = cv.getContext('2d');
    ctx.font = '600 24px system-ui, sans-serif';
    cv.width = Math.ceil(ctx.measureText(text).width) + 12; cv.height = 32;
    ctx.font = '600 24px system-ui, sans-serif';
    ctx.fillStyle = 'rgba(8,12,20,0.7)'; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.fillStyle = '#fff'; ctx.textBaseline = 'middle'; ctx.fillText(text, 6, 17);
    const tex = new T.CanvasTexture(cv);
    tex.encoding = T.sRGBEncoding;
    const sp = new T.Sprite(new T.SpriteMaterial({ map: tex, sizeAttenuation: false, depthTest: false }));
    sp.center.set(0.5, 0);
    sp.scale.set(0.00045 * cv.width, 0.00045 * cv.height, 1);
    sp.renderOrder = 10;
    return sp;
  }

  // --- controls ---

  setFollow(name) {
    this.follow = name;
    const e = name && this.vehicles.get(name);
    if (e && this.ready) {
      const k = this.k, off = k.camera.position.clone().sub(k.controls.target);
      if (off.length() > 400) off.setLength(60);
      k.controls.target.copy(e.root.position);
      k.camera.position.copy(e.root.position).add(off);
    }
    this._renderBar();
  }

  _renderBar() {
    if (!this.bar) return;
    const names = [...this.store.vehicles.keys()].sort();
    const opt = (v, t, sel) => `<option value="${v}"${sel ? ' selected' : ''}>${t}</option>`;
    const sel = `<select title="Camera follows this vehicle">${opt('', 'free camera', !this.follow)}${names.map((n) => opt(n, `follow ${n}`, n === this.follow)).join('')}</select>`;
    const btn = (id, text, on, title) => `<button data-b="${id}" class="tb${on ? ' active' : ''}" title="${title}">${text}</button>`;
    this.bar.innerHTML = btn('2d', '2D', false, 'Back to the map (3)') + sel +
      btn('scale', 'True scale', this.trueScale, 'Off: vehicles keep a minimum on-screen size') +
      btn('trails', 'Trails', this.trails, 'Trails at depth');
    this.bar.querySelector('select').onchange = (ev) => this.setFollow(ev.target.value);
    this.bar.querySelectorAll('button').forEach((b) => {
      b.onclick = () => {
        if (b.dataset.b === '2d') this.toggle(false);
        if (b.dataset.b === 'scale') this.trueScale = !this.trueScale;
        if (b.dataset.b === 'trails') this.trails = !this.trails;
        this._renderBar();
      };
    });
  }
}
