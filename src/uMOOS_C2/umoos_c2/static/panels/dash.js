// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// uDashFast: real-time controls declared with `dash = ...` lines, one per
// row, in file order. Every control is the same three things: a type, the
// variable(s) it publishes to, and the variable it tracks. The tracked value
// is shown under the control and "capture" copies it into the control
// without posting. Posts go through the backend like a button press:
// expanded, merged when asked, logged, refused for observers.
import { el, toast, modal } from '../ui.js';
import { contrast } from './buttons.js';

const LIVE_PERIOD_MS = 200;
const DRAG_START_PX = 10, KNOB_GRAB_PX = 26;
const isTouch = () => document.body.classList.contains('touch');

// Touch: a slider moves only on a sideways drag, by the distance dragged
// (no jump to the finger); a vertical swipe scrolls the panel and a tap does
// nothing. Desktop sliders are untouched.
function guardRange(input) {
  if (!isTouch()) return input;
  const wrap = el('div', { class: 'dw-range-guard' }, [input]);
  let s = null;
  wrap.addEventListener('pointerdown', (e) => { if (!input.disabled) s = { x: e.clientX, y: e.clientY, v: Number(input.value), id: e.pointerId, on: false }; });
  wrap.addEventListener('pointermove', (e) => {
    if (!s || e.pointerId !== s.id) return;
    const dx = e.clientX - s.x, dy = e.clientY - s.y;
    if (!s.on) {
      if (Math.abs(dx) < DRAG_START_PX || Math.abs(dx) < Math.abs(dy)) return;
      s.on = true; wrap.setPointerCapture(e.pointerId); wrap.classList.add('active');
      input.dispatchEvent(new Event('pointerdown'));
    }
    const min = Number(input.min), max = Number(input.max), w = input.getBoundingClientRect().width || 1;
    input.value = String(Math.min(max, Math.max(min, s.v + (dx / w) * (max - min))));
    input.dispatchEvent(new Event('input'));
  });
  const end = () => { if (!s) return; const was = s.on; s = null; wrap.classList.remove('active'); if (was) input.dispatchEvent(new Event('change')); };
  wrap.addEventListener('pointerup', end); wrap.addEventListener('pointercancel', end);
  return wrap;
}
const STALE_S = 10;
const cssVar = (name, fallback) => (getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback);

export class Dash {
  constructor(store, net) {
    this.store = store; this.net = net;
    this.controls = [];
    this.root = null;
    store.on('scope', () => this.refresh());
    store.on('role', () => this.refresh(true));
    store.on('vehicles', () => this.refreshTarget());
    store.on('dash_state', (ids) => {
      if (!this.mounted()) return;
      for (const c of this.controls) if (c instanceof PluginPanel && ids.includes(c.w.id)) c.apply();
    });
    document.addEventListener('umc2-theme', () => this.refresh());
  }

  specs() { return (this.store.config() || {}).dash || []; }

  build() {
    this.controls = [];
    const root = el('div', { class: 'dash' });
    this.root = root;
    const specs = this.specs();
    if (!specs.length) { root.append(el('p', { text: 'No controls. Add dash = type=slider, label=..., var=..., source=... lines to the uMOOS_C2 block.' })); return root; }
    this.target = el('div', { class: 'dash-target' });
    root.append(this.target);
    this.refreshTarget();
    const list = el('div', { class: 'dash-list' });
    for (const w of specs) {
      const c = w.type === 'plugin' ? new PluginPanel(w, this) : new Control(w, this);
      this.controls.push(c); list.append(c.el);
    }
    root.append(list);
    this.refresh(true);
    return root;
  }

  mounted() { return !!(this.root && this.root.isConnected); }
  refresh(roleChanged = false) {
    if (!this.mounted()) return;
    const op = this.store.isOperator();
    for (const c of this.controls) { if (roleChanged) c.enable(op); c.update(); }
  }
  refreshTarget() {
    if (!this.mounted() || !this.target) return;
    const usesTarget = this.specs().some(w => /\$[\[(]U?P?_?VNAME[\])]/.test(w.var || ''));
    const v = this.store.activeVname;
    this.target.textContent = usesTarget ? (v ? `Target vehicle (active): ${v}` : 'Target vehicle: none active. Click a vehicle first.') : '';
    this.target.classList.toggle('hidden', !usesTarget);
  }

  // The tracked value, resolved by the backend and streamed as a scope entry under the
  // descriptor's key (NAV_SPEED, SURVEY_UPDATE.width, NODE_REPORT[abe].SPD).
  tracked(w) {
    if (!w.source) return { value: null, age: null };
    const e = this.store.scope.get(w.source);
    if (!e || e.value === null || e.value === undefined) return { value: null, age: null };
    return { value: e.value, age: e.utc ? this.store.moosNow() - e.utc : null };
  }

  post(w, value, label) {
    const send = () => { this.net.send({ type: 'dash', id: w.id, value }); toast(`${w.label || w.var}: ${label === undefined ? value : label}`, 1500); };
    if (w.confirm) modal('Confirm', el('p', { text: `${w.label || w.var} → ${label === undefined ? value : label}?` }), [['Cancel', null], ['Post', send, true]]);
    else send();
  }
}

// ------------------------------------------------------------------ one control
// A frame (label, units, capture, tracked-value line) around a body. A body is
// { el, set(value) -> bool, enable(on), paint?() } and calls commit(value) to post.
class Control {
  constructor(w, dash) {
    this.w = w; this.dash = dash;
    this.body = BODIES[w.type](w, (value, label) => dash.post(w, value, label), () => dash.tracked(w).value);
    const head = el('div', { class: 'dw-head' }, [el('span', { class: 'dw-label', text: w.type === 'button' ? `${w.var} = ${w.val}` : (w.label || w.var) })]);
    if (w.units) head.append(el('span', { class: 'dw-units', text: w.units }));
    this.cap = el('button', { class: 'dw-cap', text: '⤓ capture',
                              title: w.source ? `Set this control to the current value of ${w.source}. Nothing is posted.` : 'This line tracks nothing (no source=)' });
    this.cap.disabled = !w.source;
    this.cap.addEventListener('click', () => this.capture());
    head.append(this.cap);
    this.fb = el('div', { class: 'dw-fb' + (w.source ? '' : ' hidden') });
    this.el = el('div', { class: `dw dw-${w.type}` }, [head, this.body.el, this.fb]);
  }
  capture() {
    const { value } = this.dash.tracked(this.w);
    const ok = value !== null && this.body.set(value);
    toast(ok ? `${this.w.label || this.w.var} ← ${fmt(value)}` : `${this.w.source}: nothing to capture`, 1500);
  }
  update() {
    if (this.w.source) {
      const { value, age } = this.dash.tracked(this.w);
      this.fb.textContent = `${this.w.source} = ${fmt(value)}${age !== null && age > STALE_S ? `  (${age.toFixed(0)}s ago)` : ''}`;
    }
    if (this.body.paint) this.body.paint();
  }
  enable(on) { this.body.enable(on); }
}

function fmt(v) {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v !== 'number') return String(v);
  return Number.isInteger(v) ? String(v) : String(Number(v.toFixed(3)));
}
function quantize(v, w) {
  const step = w.step || 0;
  let q = step > 0 ? Math.round((v - w.min) / step) * step + w.min : v;
  if (w.wrap) { const span = w.max - w.min; q = ((q - w.min) % span + span) % span + w.min; }
  else q = Math.min(w.max, Math.max(w.min, q));
  const dec = step > 0 ? Math.max(0, Math.ceil(-Math.log10(step) - 1e-9)) : 3;
  return Number(q.toFixed(dec));
}

// ------------------------------------------------------------------ bodies
function slider(w, commit) {
  const input = el('input', { type: 'range', min: w.min, max: w.max, step: w.step || 'any', value: w.init ?? w.min });
  const val = el('span', { class: 'dw-val', text: fmt(Number(input.value)) });
  let last = 0, timer = null;
  const live = () => {
    if (w.send !== 'live') return;
    const now = Date.now();
    if (now - last >= LIVE_PERIOD_MS) { last = now; commit(Number(input.value)); }
    else { clearTimeout(timer); timer = setTimeout(() => { last = Date.now(); commit(Number(input.value)); }, LIVE_PERIOD_MS); }
  };
  input.addEventListener('input', () => { val.textContent = fmt(Number(input.value)); live(); });
  input.addEventListener('change', () => { if (w.send !== 'live') commit(Number(input.value)); });
  return { el: el('div', { class: 'dw-body' }, [el('div', { class: 'dw-row' }, [val]), guardRange(input)]),
           set: (v) => { if (typeof v !== 'number') return false; input.value = quantize(v, w); val.textContent = fmt(Number(input.value)); return true; },
           enable: (on) => { input.disabled = !on; } };
}

function number(w, commit) {
  const input = el('input', { type: 'number', min: w.min, max: w.max, step: w.step || 'any', value: w.init ?? '', class: 'dw-num' });
  const minus = el('button', { text: '−' }), plus = el('button', { text: '+' }), send = el('button', { text: 'Send', class: 'ubtn' });
  const go = (v) => { v = quantize(v, w); input.value = v; commit(v); };
  minus.addEventListener('click', () => go(Number(input.value || 0) - (w.step || 1)));
  plus.addEventListener('click', () => go(Number(input.value || 0) + (w.step || 1)));
  send.addEventListener('click', () => { if (input.value !== '') go(Number(input.value)); });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && input.value !== '') go(Number(input.value)); });
  return { el: el('div', { class: 'dw-row' }, [minus, input, plus, send]),
           set: (v) => { if (typeof v !== 'number') return false; input.value = quantize(v, w); return true; },
           enable: (on) => { for (const b of [minus, plus, send, input]) b.disabled = !on; } };
}

function text(w, commit) {
  const input = el('input', { placeholder: w.init == null ? 'value' : String(w.init), style: 'flex:1;min-width:0' });
  const send = el('button', { text: 'Send', class: 'ubtn' });
  const go = () => { if (input.value !== '') commit(input.value); };
  send.addEventListener('click', go); input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  return { el: el('div', { class: 'dw-row' }, [input, send]),
           set: (v) => { input.value = String(v); return true; },
           enable: (on) => { input.disabled = !on; send.disabled = !on; } };
}

function toggle(w, commit) {
  let state = null;
  const btn = el('button', { class: 'dw-toggle' });
  const paint = () => { btn.textContent = state === null ? `${w.on} / ${w.off}` : (state ? w.on : w.off); btn.classList.toggle('on', state === true); btn.classList.toggle('off', state === false); };
  btn.addEventListener('click', () => { state = !(state === true); paint(); commit(state, state ? w.on : w.off); });
  paint();
  return { el: el('div', { class: 'dw-body' }, [btn]),
           set: (v) => { state = String(v).toLowerCase() === String(w.on).toLowerCase(); paint(); return true; },
           enable: (on) => { btn.disabled = !on; } };
}

function select(w, commit) {
  const sel = el('select');
  for (const o of w.options || []) sel.append(el('option', { value: o, text: o }));
  if (w.init != null) sel.value = String(w.init);
  sel.addEventListener('change', () => commit(sel.value));
  return { el: el('div', { class: 'dw-body' }, [sel]),
           set: (v) => { const sv = String(v); if (![...sel.options].some(o => o.value === sv)) return false; sel.value = sv; return true; },
           enable: (on) => { sel.disabled = !on; } };
}

function button(w, commit) {
  const btn = el('button', { class: 'ubtn dw-btn', text: w.label || w.var });
  btn.addEventListener('click', () => commit(true, `${w.var} = ${w.val}`));
  return { el: el('div', { class: 'dw-body' }, [btn]), set: () => false, enable: (on) => { btn.disabled = !on; } };
}

function dial(w, commit, track) {
  const size = document.body.classList.contains('touch') ? 112 : 150, cv = el('canvas', { class: 'dw-canvas' }), dpr = window.devicePixelRatio || 1;
  cv.width = size * dpr; cv.height = size * dpr; cv.style.width = cv.style.height = size + 'px';
  let value = w.init ?? w.min, dragging = false, enabled = true, scroll = null;
  const num = el('input', { type: 'number', class: 'dw-num', min: w.min, max: w.max, step: w.step || 'any', value });
  const minus = el('button', { text: '−' }), plus = el('button', { text: '+' });
  // wrap (headings): full circle, min at the top, clockwise; otherwise a 270 degree arc
  const geom = w.wrap ? { a0: -Math.PI / 2, sweep: 2 * Math.PI } : { a0: 0.75 * Math.PI, sweep: 1.5 * Math.PI };
  const toAngle = (v) => geom.a0 + ((v - w.min) / (w.max - w.min)) * geom.sweep;
  const toValue = (a) => {
    let rel = ((a - geom.a0) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI);
    if (!w.wrap && rel > geom.sweep) rel = rel - geom.sweep < (2 * Math.PI - geom.sweep) / 2 ? geom.sweep : 0;
    return quantize(w.min + (rel / geom.sweep) * (w.max - w.min), w);
  };
  const arc = (ctx, cx, cy, r, a0, a1, color, width) => { ctx.beginPath(); ctx.arc(cx, cy, r, a0, a1); ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = 'round'; ctx.stroke(); };
  const paint = () => {
    const ctx = cv.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, size, size);
    const cx = size / 2, cy = size / 2, r = size / 2 - 12;
    const C = { line: cssVar('--line', '#2a3342'), text: cssVar('--text', '#e6e9ef'), muted: cssVar('--muted', '#8a94a6'), accent: cssVar('--accent', '#ff6720') };
    arc(ctx, cx, cy, r, geom.a0, geom.a0 + geom.sweep, C.line, 8);
    const a = toAngle(value);
    if (w.wrap) { ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + r * Math.cos(a), cy + r * Math.sin(a)); ctx.strokeStyle = C.accent; ctx.lineWidth = 3; ctx.stroke(); }
    else arc(ctx, cx, cy, r, geom.a0, a, C.accent, 8);
    ctx.beginPath(); ctx.arc(cx + r * Math.cos(a), cy + r * Math.sin(a), isTouch() ? 10 : 7, 0, 2 * Math.PI); ctx.fillStyle = C.accent; ctx.fill();
    const tv = track();           // the tracked value as a blue tick
    if (typeof tv === 'number') {
      const span = w.max - w.min;
      const t = w.wrap ? ((tv - w.min) % span + span) % span + w.min : Math.min(w.max, Math.max(w.min, tv)), sa = toAngle(t);
      ctx.beginPath(); ctx.moveTo(cx + (r - 18) * Math.cos(sa), cy + (r - 18) * Math.sin(sa)); ctx.lineTo(cx + (r + 4) * Math.cos(sa), cy + (r + 4) * Math.sin(sa));
      ctx.strokeStyle = '#3987e5'; ctx.lineWidth = 3; ctx.stroke();
    }
    ctx.fillStyle = C.text; ctx.font = '600 18px -apple-system, Helvetica, Arial, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(fmt(value), cx, cy - (w.units ? 6 : 0));
    if (w.units) { ctx.fillStyle = C.muted; ctx.font = '11px -apple-system, Helvetica, Arial, sans-serif'; ctx.fillText(w.units, cx, cy + 12); }
    if (w.wrap) { ctx.fillStyle = C.muted; ctx.font = '10px sans-serif'; ctx.fillText('N', cx, 8); }
  };
  const setValue = (v, send) => { value = quantize(v, w); num.value = value; paint(); if (send) commit(value); };
  const angleAt = (ev) => { const b = cv.getBoundingClientRect(); return Math.atan2(ev.clientY - (b.top + b.height / 2), ev.clientX - (b.left + b.width / 2)); };
  // Touch: only a press on the knob turns the dial; anywhere else on it scrolls the panel.
  cv.addEventListener('pointerdown', (ev) => {
    if (!enabled) return;
    cv.setPointerCapture(ev.pointerId); ev.preventDefault();
    if (isTouch()) {
      const b = cv.getBoundingClientRect(), r = size / 2 - 12, a = toAngle(value);
      if (Math.hypot(ev.clientX - (b.left + size / 2 + r * Math.cos(a)), ev.clientY - (b.top + size / 2 + r * Math.sin(a))) > KNOB_GRAB_PX) {
        scroll = { y: ev.clientY, el: cv.closest('#side-body') }; return;
      }
    }
    dragging = true; setValue(toValue(angleAt(ev)), false);
  });
  cv.addEventListener('pointermove', (ev) => {
    if (scroll) { if (scroll.el) scroll.el.scrollTop -= ev.clientY - scroll.y; scroll.y = ev.clientY; return; }
    if (dragging) setValue(toValue(angleAt(ev)), false);
  });
  const end = (ev) => {
    if (scroll) { scroll = null; try { cv.releasePointerCapture(ev.pointerId); } catch (e) {} return; }
    if (!dragging) return; dragging = false; try { cv.releasePointerCapture(ev.pointerId); } catch (e) {} setValue(value, true);
  };
  cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end);
  minus.addEventListener('click', () => setValue(value - (w.step || 1), true));
  plus.addEventListener('click', () => setValue(value + (w.step || 1), true));
  num.addEventListener('change', () => setValue(Number(num.value), true));
  num.addEventListener('keydown', (e) => { if (e.key === 'Enter') setValue(Number(num.value), true); });
  paint();
  return { el: el('div', { class: 'dw-body dw-center' }, [cv, el('div', { class: 'dw-row' }, [minus, num, plus])]), paint,
           set: (v) => { if (typeof v !== 'number') return false; setValue(v, false); return true; },
           enable: (on) => { enabled = on; for (const b of [minus, plus, num]) b.disabled = !on; cv.classList.toggle('disabled', !on); } };
}

const BODIES = { slider, dial, number, text, toggle, select, button };

// ------------------------------------------------------------------ plugin panels
// A `dash = type=plugin` line: the plugin's grid of items, laid out from the
// hello's dash_panels. Every control change and button press goes to the
// backend, which owns the values; the preview and status come back in frames.
class PluginPanel {
  constructor(w, dash) {
    this.w = w; this.dash = dash; this.controls = new Map(); this.texts = []; this.rev = null;
    const info = ((dash.store.hello || {}).dash_panels || {})[w.id];
    const head = el('div', { class: 'dw-head' }, [el('span', { class: 'dw-label', text: w.label || (info && info.title) || w.plugin })]);
    this.el = el('div', { class: 'dw dw-plugin' }, [head]);
    if (!info) {
      this.el.append(el('div', { class: 'dp-status', text: `plugin ${w.plugin} is not loaded: see the uMOOS_C2 config warnings` }));
      return;
    }
    head.append(el('span', { class: 'dw-units', text: info.plugin, title: info.file }));
    this.grid = el('div', { class: 'dp-grid' });
    this.el.append(this.grid);
    this.layout(info);
    this.apply();
  }

  // Lay out the grid from a panel's layout (the hello's, or a re-layout's).
  layout(info) {
    this.controls = new Map(); this.texts = []; this.rev = info.rev;
    this.grid.replaceChildren();
    this.grid.style.gridTemplateColumns = `repeat(${info.grid[1]}, minmax(0, 1fr))`;
    for (const it of info.items) {
      const e = this.item(it);
      e.style.gridRow = `${it.cell[0]} / span ${it.span[0]}`;
      e.style.gridColumn = `${it.cell[1]} / span ${it.span[1]}`;
      this.grid.append(e);
    }
  }

  send(action, name, value) { this.dash.net.send({ type: 'dash_plugin', id: this.w.id, action, name, value }); }

  item(it) {
    if (it.kind === 'label') return el('div', { class: 'dp-label', text: it.text, style: `text-align:${it.align}` });
    if (it.kind === 'preview' || it.kind === 'status') {
      const e = el('div', { class: `dp-${it.kind}` });
      this.texts.push([it.kind, e]);
      return e;
    }
    if (it.kind === 'button') return this.button(it);
    const c = PLUGIN_BODIES[it.kind](it, (v) => this.send('change', it.name, v));
    this.controls.set(it.name, c);
    return c.el;
  }

  button(it) {
    const b = el('button', { class: 'ubtn dp-btn', text: it.label });
    if (it.color) { b.style.background = it.color; b.style.color = contrast(it.color); b.style.borderColor = it.color; }
    b.addEventListener('click', () => {
      const go = () => { this.send('press', it.name); toast(`${this.w.label || this.w.plugin}: ${it.label}`, 1500); };
      if (!it.confirm) return go();
      const preview = (this.dash.store.dashState[this.w.id] || {}).preview;
      modal('Confirm', el('p', { class: 'dp-confirm', text: preview ? `${it.label}?\n\n${preview}` : `${it.label}?` }), [['Cancel', null], [it.label, go, true]]);
    });
    this.controls.set('#' + it.name, { el: b, set: () => false, enable: (on) => { b.disabled = !on; } });
    return b;
  }

  apply() {
    const st = this.dash.store.dashState[this.w.id];
    if (!st || !this.grid) return;
    if (st.layout && st.layout.rev !== this.rev) {
      const hello = this.dash.store.hello || {};
      if (hello.dash_panels) hello.dash_panels[this.w.id] = st.layout;
      this.layout(st.layout);
      this.enable(this.dash.store.isOperator());
    }
    for (const [name, c] of this.controls) {
      const v = (st.values || {})[name];
      if (name[0] === '#' || v === undefined || v === null || c.el.contains(document.activeElement) || (c.busy && c.busy())) continue;
      c.set(v);
    }
    for (const [k, e] of this.texts) e.textContent = st[k] || '';
  }

  update() {}
  enable(on) { for (const c of this.controls.values()) c.enable(on); }
}

function withUnits(input, units) {
  return units ? el('div', { class: 'dw-row' }, [input, el('span', { class: 'dw-units', text: units })]) : input;
}

const PLUGIN_BODIES = {
  slider(it, send) {
    const input = el('input', { type: 'range', min: it.min, max: it.max, step: it.step || 'any', value: it.init ?? it.min });
    const val = el('span', { class: 'dw-val', text: fmt(Number(input.value)) + (it.units ? ` ${it.units}` : '') });
    let dragging = false, last = 0;
    const show = () => { val.textContent = fmt(Number(input.value)) + (it.units ? ` ${it.units}` : ''); };
    input.addEventListener('pointerdown', () => { dragging = true; });
    input.addEventListener('input', () => {
      show();
      if (it.live && Date.now() - last >= LIVE_PERIOD_MS) { last = Date.now(); send(Number(input.value)); }
    });
    input.addEventListener('change', () => { dragging = false; send(Number(input.value)); });
    return { el: el('div', { class: 'dp-ctl' }, [val, guardRange(input)]), busy: () => dragging,
             set: (v) => { input.value = v; show(); }, enable: (on) => { input.disabled = !on; } };
  },
  dial(it, send) {
    const body = dial({ min: it.min, max: it.max, step: it.step, wrap: it.wrap, units: it.units, init: it.init }, send, () => null);
    body.el.classList.add('dp-ctl');
    return body;
  },
  number(it, send) {
    const input = el('input', { type: 'number', class: 'dw-num', min: it.min ?? '', max: it.max ?? '', step: it.step || 'any', value: it.init ?? '' });
    input.addEventListener('change', () => { if (input.value !== '') send(Number(input.value)); });
    return { el: el('div', { class: 'dp-ctl' }, [withUnits(input, it.units)]),
             set: (v) => { input.value = v; }, enable: (on) => { input.disabled = !on; } };
  },
  text(it, send) {
    const input = el('input', { placeholder: it.placeholder || '', value: it.init ?? '', maxlength: it.max_len ?? '' });
    let timer = null;
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => send(input.value), 250); });
    input.addEventListener('change', () => { clearTimeout(timer); send(input.value); });
    return { el: el('div', { class: 'dp-ctl' }, [input]),
             set: (v) => { input.value = String(v); }, enable: (on) => { input.disabled = !on; } };
  },
  select(it, send) {
    const sel = el('select');
    for (const o of it.options || []) sel.append(el('option', { value: o, text: o }));
    if (it.init != null) sel.value = String(it.init);
    sel.addEventListener('change', () => send(sel.value));
    return { el: el('div', { class: 'dp-ctl' }, [sel]),
             set: (v) => { sel.value = String(v); }, enable: (on) => { sel.disabled = !on; } };
  },
  toggle(it, send) {
    let state = !!it.init;
    const btn = el('button', { class: 'dw-toggle' });
    const paint = () => { btn.textContent = it.label || it.name; btn.classList.toggle('on', state); btn.classList.toggle('off', !state); };
    btn.addEventListener('click', () => { state = !state; paint(); send(state); });
    paint();
    return { el: el('div', { class: 'dp-ctl' }, [btn]),
             set: (v) => { state = v === true || String(v).toLowerCase() === 'true'; paint(); }, enable: (on) => { btn.disabled = !on; } };
  },
};
