// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// uGraphViz: graphs from `graph = ...` lines. Time graphs plot any number of
// series against mission time with uPlot; state-space graphs plot one
// series against another on a canvas. History comes from the backend's
// store (snapshot on open, then points in each frame), so every browser
// sees the same picture and a reload costs nothing.
import { el, toast } from '../ui.js';

const PALETTE = ['#ff6720', '#3987e5', '#43c26a', '#e2b93b', '#e0533d', '#b07cf0', '#2bb5c0', '#f28ab3'];
const WINDOWS = [[30, '30 s'], [120, '2 min'], [600, '10 min'], [1800, '30 min'], [0, 'all']];
const cssVar = (name, fallback) => (getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback);
const pad2 = (n) => String(n).padStart(2, '0');
export function fmtT(s) {
  if (!isFinite(s)) return '';
  const neg = s < 0; s = Math.abs(Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return (neg ? '-' : '') + (h ? `${h}:${pad2(m)}:${pad2(sec)}` : `${m}:${pad2(sec)}`);
}
function parseT(text) {            // "90", "1:30", "1:02:03" -> seconds
  const p = String(text).trim().split(':').map(Number);
  if (!p.length || p.some(Number.isNaN)) return null;
  return p.reduce((a, b) => a * 60 + b, 0);
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const n = raw / p;
  return (n < 1.5 ? 1 : n < 3.5 ? 2 : n < 7.5 ? 5 : 10) * p;
}
function download(name, text) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export class GraphViz {
  constructor(store, net) {
    this.store = store; this.net = net;
    this.graphs = []; this.root = null; this._raf = null;
    store.on('history', () => this.onData());
    store.on('status', () => this.onData());
    document.addEventListener('umc2-theme', () => this.rebuild());
  }

  specs() { return this.store.config().graphs || []; }

  build() {
    this.unmount();
    const root = el('div', { class: 'gv' });
    this.root = root;
    const specs = this.specs();
    if (!specs.length) root.append(el('p', { text: 'No graphs configured. Add graph = title=..., vars=VAR:VAR lines to the uMOOS_C2 block.' }));
    for (const g of specs) {
      const G = g.type === 'ss' ? new SSGraph(g, this) : new TimeGraph(g, this);
      this.graphs.push(G); root.append(G.el);
    }
    const ret = this.store.historyRetention;
    root.append(el('p', { class: 'gv-note', text: `History kept ${ret ? fmtT(ret) : '30:00'} on the shoreside; times are seconds since uMOOS_C2 started. Drag to zoom, wheel to zoom at the cursor, double-click or Live to follow again.` }));
    this.net.send({ type: 'history_sub' });
    requestAnimationFrame(() => this.onData());
    return root;
  }

  unmount() {
    for (const g of this.graphs) g.destroy();
    this.graphs = [];
    if (this.root) this.net.send({ type: 'history_unsub' });
    this.root = null;
  }
  mounted() { return !!(this.root && this.root.isConnected); }
  rebuild() { if (!this.mounted()) return; const old = this.root; const n = this.build(); old.replaceWith(n); }
  onData() {
    if (!this.mounted() || this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = null; for (const g of this.graphs) g.update(); });
  }

  // --- data helpers for the graphs
  t0() { return this.store.historyT0 || (this.store.status ? this.store.status.moos_time : 0); }
  now() { return this.store.moosNow() - this.t0(); }
  series(key) { return this.store.history.get(key) || { t: [], v: [] }; }
}

// ------------------------------------------------------------------ shared head controls
function head(spec, g, opts) {
  const title = el('span', { class: 'gv-title', text: spec.title + (spec.units ? ` (${spec.units})` : '') });
  const win = el('select', { title: 'rolling window while live' });
  const ws = WINDOWS.slice();
  if (!ws.some(w => w[0] === spec.window)) ws.push([spec.window, fmtT(spec.window)]);
  for (const [sec, label] of ws.sort((a, b) => (a[0] || 1e9) - (b[0] || 1e9))) win.append(el('option', { value: sec, text: label }));
  win.value = String(spec.window);
  win.addEventListener('change', () => { g.window = Number(win.value); g.goLive(); });
  const lb = el('input', { placeholder: 'from', title: 'x lower bound, seconds or m:ss since start' });
  const ub = el('input', { placeholder: 'to', title: 'x upper bound' });
  const applyX = () => { const lo = parseT(lb.value), hi = parseT(ub.value); if (lo !== null && hi !== null && hi > lo) g.setRange(lo, hi); };
  for (const i of [lb, ub]) i.addEventListener('keydown', (e) => { if (e.key === 'Enter') applyX(); });
  const live = el('button', { text: 'Live', class: 'on', title: 'follow the newest data (double-click the graph does the same)' });
  live.addEventListener('click', () => g.goLive());
  const ylo = el('input', { placeholder: 'y min', title: 'blank = auto' }), yhi = el('input', { placeholder: 'y max' });
  if (spec.ylim) { ylo.value = spec.ylim[0]; yhi.value = spec.ylim[1]; }
  const applyY = () => { const lo = Number(ylo.value), hi = Number(yhi.value); g.ylim = (ylo.value !== '' && yhi.value !== '' && hi > lo) ? [lo, hi] : null; g.update(true); };
  for (const i of [ylo, yhi]) { i.addEventListener('keydown', (e) => { if (e.key === 'Enter') applyY(); }); i.addEventListener('change', applyY); }
  const csv = el('button', { text: 'CSV', title: 'download what is in the graph' });
  csv.addEventListener('click', () => g.csv());
  const row = el('div', { class: 'gv-head' }, [
    el('div', { class: 'gv-row' }, [title, live, csv]),
    el('div', { class: 'gv-row' }, [el('span', { class: 'gv-lbl', text: 'x' }), win, lb, el('span', { class: 'gv-lbl', text: 'to' }), ub,
                                     el('span', { class: 'gv-lbl gv-gap', text: 'y' }), ylo, el('span', { class: 'gv-lbl', text: 'to' }), yhi]),
  ]);
  if (opts && opts.extra) row.lastChild.append(...opts.extra);
  return { row, win, lb, ub, live, ylo, yhi };
}

// ------------------------------------------------------------------ time graph (uPlot)
class TimeGraph {
  constructor(spec, gv) {
    this.spec = spec; this.gv = gv; this.live = true; this.window = spec.window; this.xr = null;
    this.ylim = spec.ylim ? spec.ylim.slice() : null; this.u = null;
    this.body = el('div', { class: 'gv-body' });
    this.h = head(spec, this);
    this.el = el('div', { class: 'gv-graph' }, [this.h.row, this.body]);
    this.ro = new ResizeObserver(() => { if (this.u && this.body.clientWidth) this.u.setSize({ width: this.body.clientWidth, height: 220 }); });
    this.ro.observe(this.body);
  }
  colors() { return this.spec.series.map((s, i) => (this.spec.colors && this.spec.colors[i]) || PALETTE[i % PALETTE.length]); }
  labels() { return this.spec.series.map((s, i) => (this.spec.labels && this.spec.labels[i]) || s); }

  make() {
    const text = cssVar('--text', '#e6e9ef'), muted = cssVar('--muted', '#8a94a6'), line = cssVar('--line', '#2a3342');
    const self = this;
    const axis = (extra) => Object.assign({ stroke: muted, font: '11px ui-monospace, Menlo, monospace', grid: { stroke: line, width: 1 }, ticks: { stroke: line, width: 1 } }, extra);
    const opts = {
      width: Math.max(200, this.body.clientWidth || 400), height: 220,
      scales: { x: { time: false }, y: { range: (u, min, max) => self.yRange(min, max), dir: this.spec.invert ? -1 : 1 } },
      axes: [axis({ values: (u, vals) => vals.map(fmtT), space: 70 }), axis({ size: 56, label: this.spec.units || '', labelFont: '11px sans-serif', labelSize: this.spec.units ? 14 : 0 })],
      series: [{ label: 't', value: (u, v) => fmtT(v) }].concat(this.spec.series.map((s, i) => ({
        label: this.labels()[i], stroke: this.colors()[i], width: 1.5, spanGaps: true, points: { show: false },
        value: (u, v) => (v === null || v === undefined ? '—' : (Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(3))) }))),
      legend: { live: true },
      cursor: { drag: { x: true, y: false, setScale: false }, points: { size: 6 } },
      hooks: {
        setSelect: [(u) => { if (u.select.width > 4) { const lo = u.posToVal(u.select.left, 'x'), hi = u.posToVal(u.select.left + u.select.width, 'x'); u.setSelect({ left: 0, width: 0, top: 0, height: 0 }, false); self.setRange(lo, hi); } }],
      },
    };
    this.u = new uPlot(opts, [[], ...this.spec.series.map(() => [])], this.body);
    this.u.over.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = this.u.over.getBoundingClientRect();
      const xv = this.u.posToVal(e.clientX - r.left, 'x');
      const { min, max } = this.u.scales.x; if (min === undefined || max === undefined) return;
      const f = e.deltaY < 0 ? 0.8 : 1.25;
      this.setRange(xv - (xv - min) * f, xv + (max - xv) * f);
    }, { passive: false });
    this.u.over.addEventListener('dblclick', () => this.goLive());
    this.el.style.setProperty('color', text);
  }

  yRange(min, max) {
    if (this.ylim) return this.ylim.slice();
    if (!isFinite(min) || !isFinite(max)) return [0, 1];
    if (min === max) return [min - 1, max + 1];
    const pad = (max - min) * 0.06;
    return [min - pad, max + pad];
  }

  firstT() {
    let lo = Infinity;
    for (const key of this.spec.series) { const s = this.gv.series(key); if (s.t.length) lo = Math.min(lo, s.t[0] - this.gv.t0()); }
    return isFinite(lo) ? lo : 0;
  }
  range() {
    const now = this.gv.now();
    if (!this.live && this.xr) return this.xr;
    const first = Math.min(0, this.firstT());
    if (!this.window) return [Math.min(first, now - 10), now];
    return [Math.max(now - this.window, first), Math.max(now, first + 10)];
  }

  data(lo, hi) {
    const t0 = this.gv.t0();
    const tables = this.spec.series.map(key => {
      const s = this.gv.series(key);
      const xs = [], ys = [];
      // keep one sample either side of the range so lines reach the edges
      let i0 = 0; while (i0 < s.t.length - 1 && s.t[i0 + 1] - t0 < lo) i0++;
      for (let i = i0; i < s.t.length; i++) { const x = s.t[i] - t0; xs.push(x); ys.push(s.v[i]); if (x > hi) break; }
      return [xs, ys];
    });
    return uPlot.join(tables);
  }

  update() {
    if (!this.u) this.make();
    const [lo, hi] = this.range();
    const d = this.data(lo, hi);
    this.u.setData(d, false);
    this.u.setScale('x', { min: lo, max: hi });
    this.h.live.classList.toggle('on', this.live);
    if (this.live) { this.h.lb.value = fmtT(lo); this.h.ub.value = fmtT(hi); }
  }
  setRange(lo, hi) { this.live = false; this.xr = [lo, hi]; this.h.lb.value = fmtT(lo); this.h.ub.value = fmtT(hi); this.update(); }
  goLive() { this.live = true; this.xr = null; this.update(); }
  csv() {
    const d = this.data(-Infinity, Infinity);
    const lines = ['t_s,' + this.labels().join(',')];
    for (let i = 0; i < d[0].length; i++) lines.push([d[0][i].toFixed(3)].concat(d.slice(1).map(col => (col[i] === null || col[i] === undefined ? '' : col[i]))).join(','));
    download(`${this.spec.title.replace(/[^A-Za-z0-9_-]+/g, '_')}.csv`, lines.join('\n'));
    toast(`${lines.length - 1} rows`);
  }
  destroy() { this.ro.disconnect(); if (this.u) { this.u.destroy(); this.u = null; } }
}

// ------------------------------------------------------------------ state-space graph (canvas)
class SSGraph {
  constructor(spec, gv) {
    this.spec = spec; this.gv = gv; this.live = true; this.window = spec.window; this.xr = null; this.ylim = spec.ylim ? spec.ylim.slice() : null;
    this.xlim = spec.xlim ? spec.xlim.slice() : null;
    this.cv = el('canvas', { class: 'gv-canvas' }); this.tip = el('div', { class: 'gv-tip hidden' });
    this.body = el('div', { class: 'gv-body' }, [this.cv, this.tip]);
    this.h = head(spec, this);
    this.el = el('div', { class: 'gv-graph' }, [this.h.row, this.body]);
    this.ro = new ResizeObserver(() => this.update()); this.ro.observe(this.body);
    this.cv.addEventListener('pointermove', (e) => this.hover(e)); this.cv.addEventListener('pointerleave', () => this.tip.classList.add('hidden'));
    this.cv.addEventListener('dblclick', () => this.goLive());
    this.pairs = []; this.map = null;
  }
  range() {
    const now = this.gv.now(); if (!this.live && this.xr) return this.xr;
    const X = this.gv.series(this.spec.x); const first = X.t.length ? Math.min(0, X.t[0] - this.gv.t0()) : 0;
    return this.window ? [Math.max(now - this.window, first), now] : [-Infinity, now];
  }
  // y sampled onto x's timestamps, nearest earlier sample within 2 s
  resample(lo, hi) {
    const t0 = this.gv.t0(), X = this.gv.series(this.spec.x), Y = this.gv.series(this.spec.y), out = [];
    let j = 0;
    for (let i = 0; i < X.t.length; i++) {
      const t = X.t[i] - t0; if (t < lo) continue; if (t > hi) break;
      while (j < Y.t.length - 1 && Y.t[j + 1] <= X.t[i]) j++;
      if (Y.t.length && X.t[i] - Y.t[j] <= 2.0 && Y.t[j] <= X.t[i] + 1e-9) out.push([t, X.v[i], Y.v[j]]);
    }
    return out;
  }
  update() {
    const W = this.body.clientWidth || 400, H = 260, dpr = window.devicePixelRatio || 1;
    if (this.cv.width !== W * dpr) { this.cv.width = W * dpr; this.cv.height = H * dpr; }
    const ctx = this.cv.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    const text = cssVar('--text', '#e6e9ef'), muted = cssVar('--muted', '#8a94a6'), line = cssVar('--line', '#2a3342'), accent = cssVar('--accent', '#ff6720');
    const [lo, hi] = this.range();
    const pairs = this.pairs = this.resample(lo, hi);
    this.h.live.classList.toggle('on', this.live);
    if (this.live) { this.h.lb.value = fmtT(lo); this.h.ub.value = fmtT(hi); }
    const ml = 62, mr = 14, mt = 10, mb = 30, pw = W - ml - mr, ph = H - mt - mb;
    let xmin, xmax, ymin, ymax;
    if (this.xlim) [xmin, xmax] = this.xlim; else { xmin = Math.min(...pairs.map(p => p[1]), Infinity); xmax = Math.max(...pairs.map(p => p[1]), -Infinity); }
    if (this.ylim) [ymin, ymax] = this.ylim; else { ymin = Math.min(...pairs.map(p => p[2]), Infinity); ymax = Math.max(...pairs.map(p => p[2]), -Infinity); }
    if (!isFinite(xmin) || !isFinite(ymin)) { ctx.fillStyle = muted; ctx.font = '12px sans-serif'; ctx.fillText('waiting for data', ml + 8, mt + 20); this.map = null; return; }
    if (xmax - xmin < 1e-9) { xmin -= 1; xmax += 1; } if (ymax - ymin < 1e-9) { ymin -= 1; ymax += 1; }
    if (!this.xlim) { const p = (xmax - xmin) * 0.06; xmin -= p; xmax += p; }
    if (!this.ylim) { const p = (ymax - ymin) * 0.06; ymin -= p; ymax += p; }
    if (this.spec.equal) {           // same meters per pixel on both axes
      const sx = pw / (xmax - xmin), sy = ph / (ymax - ymin), s = Math.min(sx, sy);
      const cx = (xmin + xmax) / 2, cy = (ymin + ymax) / 2;
      xmin = cx - pw / s / 2; xmax = cx + pw / s / 2; ymin = cy - ph / s / 2; ymax = cy + ph / s / 2;
    }
    const X = (v) => ml + (v - xmin) / (xmax - xmin) * pw, Yp = (v) => mt + ph - (v - ymin) / (ymax - ymin) * ph;
    this.map = { X, Yp, xmin, xmax, ymin, ymax, ml, mt, pw, ph };
    // grid and ticks
    ctx.strokeStyle = line; ctx.fillStyle = muted; ctx.font = '11px ui-monospace, Menlo, monospace'; ctx.lineWidth = 1;
    const xs = niceStep((xmax - xmin) / 5), ys = niceStep((ymax - ymin) / 4);
    ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    for (let v = Math.ceil(xmin / xs) * xs; v <= xmax; v += xs) { const px = X(v); ctx.beginPath(); ctx.moveTo(px, mt); ctx.lineTo(px, mt + ph); ctx.stroke(); ctx.fillText(String(+v.toFixed(6)), px, mt + ph + 4); }
    ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    for (let v = Math.ceil(ymin / ys) * ys; v <= ymax; v += ys) { const py = Yp(v); ctx.beginPath(); ctx.moveTo(ml, py); ctx.lineTo(ml + pw, py); ctx.stroke(); ctx.fillText(String(+v.toFixed(6)), ml - 4, py); }
    ctx.strokeStyle = muted; ctx.strokeRect(ml, mt, pw, ph);
    ctx.fillStyle = text; ctx.font = '11px sans-serif'; ctx.textAlign = 'right'; ctx.textBaseline = 'bottom'; ctx.fillText(this.spec.x, ml + pw, mt + ph - 3);
    ctx.save(); ctx.translate(12, mt + ph / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = muted; ctx.fillText(this.spec.y, 0, 0); ctx.restore();
    // path, fading with age; current point solid
    const n = pairs.length; if (!n) return;
    const seg = Math.max(1, Math.floor(n / 24));
    for (let i = 0; i < n - 1; i += seg) {
      const a = 0.15 + 0.85 * (i / n);
      ctx.strokeStyle = accent; ctx.globalAlpha = a; ctx.lineWidth = 1.5; ctx.beginPath();
      ctx.moveTo(X(pairs[i][1]), Yp(pairs[i][2]));
      for (let k = i + 1; k <= Math.min(i + seg, n - 1); k++) ctx.lineTo(X(pairs[k][1]), Yp(pairs[k][2]));
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    const last = pairs[n - 1];
    ctx.fillStyle = accent; ctx.beginPath(); ctx.arc(X(last[1]), Yp(last[2]), 4, 0, 2 * Math.PI); ctx.fill();
    ctx.strokeStyle = text; ctx.lineWidth = 1.5; ctx.stroke();
  }
  hover(e) {
    if (!this.map || !this.pairs.length) return;
    const r = this.cv.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    let best = null, bd = 400;
    for (const p of this.pairs) { const d = (this.map.X(p[1]) - px) ** 2 + (this.map.Yp(p[2]) - py) ** 2; if (d < bd) { bd = d; best = p; } }
    if (!best) { this.tip.classList.add('hidden'); return; }
    this.tip.textContent = `t ${fmtT(best[0])}  x ${(+best[1].toFixed(3))}  y ${(+best[2].toFixed(3))}`;
    this.tip.style.left = Math.min(px + 10, r.width - 160) + 'px'; this.tip.style.top = (py - 24) + 'px';
    this.tip.classList.remove('hidden');
  }
  setRange(lo, hi) { this.live = false; this.xr = [lo, hi]; this.update(); }
  goLive() { this.live = true; this.xr = null; this.update(); }
  csv() {
    const rows = ['t_s,' + this.spec.x + ',' + this.spec.y].concat(this.resample(-Infinity, Infinity).map(p => `${p[0].toFixed(3)},${p[1]},${p[2]}`));
    download(`${this.spec.title.replace(/[^A-Za-z0-9_-]+/g, '_')}.csv`, rows.join('\n')); toast(`${rows.length - 1} rows`);
  }
  destroy() { this.ro.disconnect(); }
}
