// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Leaflet map, basemaps, image overlays and view helpers. All MOOS geometry
// is drawn by layers/canvas.js on top of this.
import { fmt } from './geodesy.js';
import { toast } from './ui.js';
import { parseCoords } from './coords.js';

const TRANSPARENT = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

export class MapView {
  constructor(el, store, net, hello) {
    this.store = store; this.net = net;
    this.narrow = window.matchMedia('(max-width: 800px)');
    this.map = L.map(el, {
      // Instant zoom, like pMarineViewer: no zoom/fade animation, so tiles,
      // canvas geometry and labels move together on every step.
      zoomControl: !this.narrow.matches, zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 100, wheelDebounceTime: 15,
      zoomAnimation: false, fadeAnimation: false, markerZoomAnimation: false,
      doubleClickZoom: false, keyboard: false, worldCopyJump: false, attributionControl: true,
      maxZoom: 22, minZoom: 2, tapHold: false,
    });
    this._placeControls(this.narrow.matches);
    this.narrow.addEventListener('change', () => this._placeControls(this.narrow.matches));
    this.basemaps = {}; this.overlays = {}; this.images = {};
    this.currentBasemap = null;
    this.applyHello(hello, true);
    // Leaflet only re-measures its container on window resize; the grid
    // column changes whenever a pane opens or closes, and the first measure
    // can land before layout settles, so track the element itself.
    this._ro = new ResizeObserver(() => { this.map.invalidateSize({ animate: false }); this.keepActiveInView(); });
    this._ro.observe(el);
    requestAnimationFrame(() => this.map.invalidateSize({ animate: false }));
    this.map.on('mousemove', (e) => this.readout(e.latlng));
    this.map.on('mouseout', () => { document.getElementById('cursor-readout').textContent = ''; });
    this._wireGoto();
    store.on('status', () => this.follow());
    store.on('scope', () => this.refreshDeviceFromScope());
  }

  applyHello(hello, first = false) {
    const cfg = hello.config;
    // basemaps and overlays from the backend catalog
    for (const b of hello.basemaps) {
      if (this.basemaps[b.name] || this.overlays[b.name]) continue;
      const layer = L.tileLayer(b.url, { maxZoom: 22, maxNativeZoom: b.max_zoom, minZoom: 0, attribution: b.attribution,
                                          errorTileUrl: TRANSPARENT, crossOrigin: false, keepBuffer: 2,
                                          updateWhenIdle: false, updateWhenZooming: false, updateInterval: 120 });
      layer._umc2 = b;
      if (b.overlay) this.overlays[b.name] = layer; else this.basemaps[b.name] = layer;
    }
    for (const img of hello.images) {
      if (this.images[img.name] || !img.bounds) continue;
      const bounds = L.latLngBounds(img.bounds[0], img.bounds[1]);
      let layer;
      if (img.tiled) layer = L.tileLayer(img.url, { bounds, maxZoom: 22, maxNativeZoom: 19, errorTileUrl: TRANSPARENT, opacity: 1 });
      else layer = L.imageOverlay(img.url, bounds, { opacity: 1, interactive: false });
      layer._umc2 = img;
      this.images[img.name] = layer;
    }
    if (first) {
      const order = cfg.basemaps.filter(n => this.basemaps[n]);
      const name = order[0] || Object.keys(this.basemaps)[0];
      if (name) this.setBasemap(name);
      for (const n of cfg.overlays || []) if (this.overlays[n]) this.overlays[n].addTo(this.map);
      for (const l of Object.values(this.images)) l.addTo(this.map);
      if (cfg.start_view) this.map.setView([cfg.start_view[0], cfg.start_view[1]], cfg.start_view[2]);
      else if (hello.origin) this.map.setView([hello.origin.lat, hello.origin.lon], cfg.start_zoom || 16);
      else this.map.setView([30, -40], 3);
    }
  }

  setBasemap(name) {
    const layer = this.basemaps[name]; if (!layer) return;
    if (this.currentBasemap) this.map.removeLayer(this.currentBasemap);
    layer.addTo(this.map); layer.bringToBack();
    this.currentBasemap = layer; this.currentBasemapName = name;
    this.store.emit('layers');
  }

  toggleOverlay(name, on) {
    const layer = this.overlays[name] || this.images[name]; if (!layer) return;
    if (on) layer.addTo(this.map); else this.map.removeLayer(layer);
    this.store.emit('layers');
  }
  hasLayer(name) { const l = this.overlays[name] || this.images[name]; return !!(l && this.map.hasLayer(l)); }
  setImageOpacity(name, op) { const l = this.images[name]; if (l && l.setOpacity) l.setOpacity(op); }

  // A dock opening or growing must not hide the active vehicle.
  keepActiveInView() {
    if ((this.store.ui.follow || 'off') !== 'off') { this.follow(); return; }
    const v = this.store.activeVehicle && this.store.activeVehicle();
    if (v && Number.isFinite(v.lat) && !this.map.getBounds().pad(-0.08).contains([v.lat, v.lon])) this.map.panTo([v.lat, v.lon], { animate: false });
  }

  centerOn(lat, lon, zoom) {
    if (zoom !== undefined && zoom !== null) this.map.setView([lat, lon], zoom); else this.map.panTo([lat, lon]);
  }

  fitAll() {
    const pts = [];
    for (const v of this.store.vehicles.values()) pts.push([v.lat, v.lon]);
    for (const g of this.store.geo.values()) {
      const gm = g.geom;
      if (gm.type === 'path') for (const p of gm.pts) pts.push(p);
      else if (gm.type === 'grid') pts.push(gm.corner, gm.east, gm.north);
      else if (gm.lat !== undefined) pts.push([gm.lat, gm.lon]);
    }
    for (const s of (this.store.survey || { shapes: [] }).shapes) if (!s.hidden) for (const p of s.pts) pts.push(p);
    if (pts.length === 0) { const o = this.store.hello.origin; if (!o) return; this.map.setView([o.lat, o.lon], this.store.config().start_zoom || 16); return; }
    if (pts.length === 1) { this.map.setView(pts[0], Math.max(this.map.getZoom(), 16)); return; }
    this.map.fitBounds(L.latLngBounds(pts).pad(0.15), { maxZoom: 19 });
  }

  // ---------------------------------------------------------------- go to
  // Type a position (see coords.js for the forms); Enter flies there and
  // marks it. Zoom stays unless the map is zoomed far out.
  _wireGoto() {
    const box = document.getElementById('goto'), input = document.getElementById('goto-input'), msg = document.getElementById('goto-msg');
    this._goto = { box, input, msg };
    document.getElementById('cursor-readout').addEventListener('click', () => this.openGoto());
    input.addEventListener('input', () => this._gotoPreview());
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); this._gotoGo(); }
      else if (e.key === 'Escape') { e.preventDefault(); this.closeGoto(); }
    });
    input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) this.closeGoto(); }, 150));
  }

  openGoto(hint) {
    const { box, input } = this._goto;
    this._gotoHint = hint || '';
    box.classList.remove('hidden'); input.focus(); input.select(); this._gotoPreview();
  }
  closeGoto() { this._goto.box.classList.add('hidden'); }

  _gotoResolve() {
    const p = parseCoords(this._goto.input.value);
    const g = this.store.geodesy;
    if (p.lat !== undefined) { const { x, y } = g ? g.latlonToXY(p.lat, p.lon) : { x: null, y: null }; return { lat: p.lat, lon: p.lon, x, y }; }
    if (!g) throw new Error('local x, y need an origin; none is set yet');
    const { lat, lon } = g.xyToLatlon(p.x, p.y);
    return { lat, lon, x: p.x, y: p.y };
  }

  _gotoPreview() {
    const { input, msg } = this._goto;
    if (!input.value.trim()) { msg.textContent = this._gotoHint || 'Enter to go, Esc to close'; msg.className = 'mono'; return; }
    try {
      const r = this._gotoResolve();
      msg.textContent = `${r.lat.toFixed(7)}, ${r.lon.toFixed(7)}   local x ${fmt(r.x, 1)}  y ${fmt(r.y, 1)}`; msg.className = 'mono';
    } catch (e) { msg.textContent = e.message; msg.className = 'mono bad'; }
  }

  _gotoGo() {
    let r;
    try { r = this._gotoResolve(); } catch (e) { this._gotoPreview(); return; }
    this.store.ui.gotoMark = { lat: r.lat, lon: r.lon };
    this.store.ui.follow = 'off'; this.updateViewControl();
    this.map.setView([r.lat, r.lon], Math.max(this.map.getZoom(), 15), { animate: false });
    this.store.emit('ui');
    this.closeGoto();
    toast(`${r.lat.toFixed(7)}, ${r.lon.toFixed(7)}   local x ${fmt(r.x, 1)}  y ${fmt(r.y, 1)}`, 5000);
  }

  // ---------------------------------------------------------------- view helpers
  centerOrigin() {
    const o = this.store.hello.origin; if (!o) return;
    this.map.setView([o.lat, o.lon], this.store.config().start_zoom || 16);
  }

  // Bounds around every vehicle: at least fit_min_span meters on a side, then
  // grown by the fit_buffer fraction. Degrees per meter is good enough here.
  fleetBounds() {
    const vs = [...this.store.vehicles.values()];
    if (!vs.length) return null;
    const cfg = this.store.config();
    const minSpan = cfg.fit_min_span || 100, buf = cfg.fit_buffer === undefined ? 0.3 : cfg.fit_buffer;
    const b = L.latLngBounds(vs.map(v => [v.lat, v.lon]));
    const c = b.getCenter();
    const mLat = 111320, mLon = 111320 * Math.cos(c.lat * Math.PI / 180);
    const w = Math.max((b.getEast() - b.getWest()) * mLon, minSpan), h = Math.max((b.getNorth() - b.getSouth()) * mLat, minSpan);
    const hw = (w / 2) * (1 + buf) / mLon, hh = (h / 2) * (1 + buf) / mLat;
    return L.latLngBounds([c.lat - hh, c.lng - hw], [c.lat + hh, c.lng + hw]);
  }

  fitFleet(animate = true) {
    const b = this.fleetBounds();
    if (!b) { this.centerOrigin(); return; }
    this.map.fitBounds(b, { animate, maxZoom: 19 });
  }

  follow() {
    const mode = this.store.ui.follow || 'off';
    if (mode === 'active') { const v = this.store.activeVehicle(); if (v) this.panIfMoved(v.lat, v.lon); }
    else if (mode === 'device') { const d = this.store.ui.device; if (d) this.panIfMoved(d.lat, d.lon); }
    else if (mode === 'fleet') {
      const b = this.fleetBounds(); if (!b) return;
      if (!this.map.getBounds().pad(-0.1).contains(b)) this.map.fitBounds(b, { animate: false, maxZoom: 19 });
    }
  }

  panIfMoved(lat, lon) {
    const c = this.map.getCenter();
    if (Math.abs(c.lat - lat) > 1e-7 || Math.abs(c.lng - lon) > 1e-7) this.map.panTo([lat, lon], { animate: false });
  }

  cycleFollow() {
    const modes = ['off', 'active', 'fleet'];
    if (this.store.ui.device) modes.push('device');
    const i = modes.indexOf(this.store.ui.follow || 'off');
    this.store.ui.follow = modes[(i + 1) % modes.length];
    this.store.emit('ui'); this.updateViewControl();
    toast(`follow: ${this.store.ui.follow}`);
    this.follow();
  }

  // ---------------------------------------------------------------- device position
  // Browser geolocation needs a secure context (https or localhost). Elsewhere
  // a MOOS variable named by device_position_var can carry lat=,lon= instead.
  centerDevice() {
    const d = this.store.ui.device;
    if (d) { this.map.setView([d.lat, d.lon], Math.max(this.map.getZoom(), 16)); return; }
    this._centerOnFix = true;
    if (this._geoWatch !== undefined && this._geoWatch !== null) { toast('still locating…'); return; }
    if (navigator.geolocation && window.isSecureContext) {
      this._geoWatch = navigator.geolocation.watchPosition(
        (p) => this._onDeviceFix({ lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy,
                                   hdg: p.coords.heading, spd: p.coords.speed, time: p.timestamp / 1000, source: 'browser' }),
        (err) => { this._geoWatch = null; toast(`device position: ${err.message}`); this.updateViewControl(); },
        { enableHighAccuracy: true, maximumAge: 2000, timeout: 20000 });
      toast('locating…');
      return;
    }
    const v = this.store.config().device_position_var;
    if (v) { this._deviceVar = v; this.refreshDeviceFromScope(); if (!this.store.ui.device) toast(`waiting for ${v}`); return; }
    toast(window.isSecureContext ? 'this browser has no geolocation'
                                 : 'device position needs https on this device, or device_position_var in the config', 6000);
  }

  _onDeviceFix(d) {
    this.store.ui.device = d;
    this.store.emit('ui');
    this.updateViewControl();
    if (this._centerOnFix) { this._centerOnFix = false; this.map.setView([d.lat, d.lon], Math.max(this.map.getZoom(), 16)); }
  }

  refreshDeviceFromScope() {
    const v = this._deviceVar || (this.store.ui.device && this.store.ui.device.source !== 'browser' ? this.store.ui.device.source : null);
    if (!v) return;
    const e = this.store.scope.get(v); if (!e || typeof e.value !== 'string') return;
    const num = (keys) => { for (const k of keys) { const m = new RegExp(`(?:^|[,; ])${k}\\s*=\\s*(-?[0-9.]+)`, 'i').exec(e.value); if (m) return Number(m[1]); } return null; };
    const lat = num(['lat', 'latitude']), lon = num(['lon', 'lng', 'longitude']);
    if (lat === null || lon === null) return;
    const cur = this.store.ui.device;
    if (cur && cur.lat === lat && cur.lon === lon && cur.time === e.time) return;
    this._onDeviceFix({ lat, lon, acc: num(['acc', 'accuracy', 'hacc']), hdg: num(['hdg', 'heading', 'cog']), spd: num(['spd', 'speed', 'sog']), time: e.time, source: v });
  }

  // Phones: view bar along the bottom, scale at bottom right, no zoom buttons.
  _placeControls(isNarrow) {
    if (this.scaleCtl) this.map.removeControl(this.scaleCtl);
    if (this.viewCtl) this.map.removeControl(this.viewCtl);
    this.scaleCtl = L.control.scale({ metric: true, imperial: false, position: isNarrow ? 'bottomright' : 'bottomleft' }).addTo(this.map);
    this.viewCtl = this._makeViewControl(isNarrow ? 'bottomleft' : 'topleft');
    this.map.addControl(this.viewCtl);
    this.updateViewControl();
    if (isNarrow && this.map.zoomControl) { this.map.removeControl(this.map.zoomControl); this.map.zoomControl = null; }
    else if (!isNarrow && !this.map.zoomControl) { this.map.zoomControl = L.control.zoom(); this.map.addControl(this.map.zoomControl); }
  }

  // ---------------------------------------------------------------- view control
  _makeViewControl(position = 'topleft') {
    const mv = this;
    const Ctl = L.Control.extend({
      options: { position: 'topleft' },
      onAdd() {
        const div = L.DomUtil.create('div', 'leaflet-bar umc-view');
        const mk = (id, text, title, fn) => {
          const a = L.DomUtil.create('a', '', div);
          a.href = '#'; a.textContent = text; a.title = title; a.dataset.id = id; a.setAttribute('role', 'button');
          L.DomEvent.on(a, 'click', (e) => { L.DomEvent.stop(e); fn(); });
        };
        mk('origin', 'Origin', 'Center on the mission origin (0)', () => mv.centerOrigin());
        mk('device', 'Me', 'Center on this device (d)', () => mv.centerDevice());
        mk('fleet', 'Fleet', 'Fit every vehicle with a buffer (f)', () => mv.fitFleet());
        mk('all', 'All', 'Fit vehicles and shapes (g)', () => mv.fitAll());
        mk('goto', 'Go to', 'Go to a typed lat, lon or local x, y (L)', () => mv.openGoto());
        mk('follow', 'Follow', 'Cycle follow: off, active vehicle, fleet, device (F)', () => mv.cycleFollow());
        L.DomEvent.disableClickPropagation(div); L.DomEvent.disableScrollPropagation(div);
        mv._viewDiv = div;
        return div;
      },
    });
    return new Ctl({ position });
  }

  updateViewControl() {
    const div = this._viewDiv; if (!div) return;
    const f = this.store.ui.follow || 'off';
    const fa = div.querySelector('[data-id=follow]');
    if (fa) { fa.textContent = f === 'off' ? 'Follow' : `Follow: ${f}`; fa.classList.toggle('on', f !== 'off'); }
    const da = div.querySelector('[data-id=device]');
    if (da) da.classList.toggle('on', !!this.store.ui.device);
  }

  // Cursor lat/lon, local x/y, zoom, then range and bearing from the active
  // vehicle and from the last left click.
  readout(latlng) {
    const g = this.store.geodesy;
    if (!g) { document.getElementById('cursor-readout').textContent = `${latlng.lat.toFixed(6)}, ${latlng.lng.toFixed(6)}   no origin   z${this.map.getZoom().toFixed(1)}`; return; }
    const { x, y } = g.latlonToXY(latlng.lat, latlng.lng);
    const rb = (name, ox, oy) => {
      const dx = x - ox, dy = y - oy;
      const brg = (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360;
      return `   ${name} ${fmt(Math.hypot(dx, dy), 1)} m ${brg.toFixed(0).padStart(3, '0')}°`;
    };
    let text = `${latlng.lat.toFixed(6)}, ${latlng.lng.toFixed(6)}   local x ${fmt(x, 1)}  y ${fmt(y, 1)}   z${this.map.getZoom().toFixed(1)}`;
    const v = this.store.activeVname && this.store.vehicles.get(this.store.activeVname);
    if (v && Number.isFinite(v.x) && Number.isFinite(v.y)) text += rb(v.name, v.x, v.y);
    const c = this.store.ui.lastClick;
    if (c) text += rb('click', c.local_x, c.local_y);
    document.getElementById('cursor-readout').textContent = text;
  }
}
