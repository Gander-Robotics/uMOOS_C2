// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// The Survey panel: new shapes, the shape list, the selected shape's
// vertices and transforms, and the text window to copy from.
import { el, toast, copyText } from '../ui.js';
import { planar, summary, transform, formatShapes, num, FORMATS } from '../survey_fmt.js';
import { cssColor } from '../layers/survey.js';

const SNAPS = [0, 0.1, 0.5, 1, 5, 10, 50];
const COLORS = ['yellow', 'orange', 'cyan', 'magenta', 'lime', 'white', 'pink', 'dodger_blue', 'red', 'green'];

export class SurveyPanel {
  constructor(store, net, editor) {
    this.store = store; this.net = net; this.editor = editor;
    this.format = safeGet('umc2.survey.format') || 'moos';
    this.selectedOnly = false;
    this.root = null;
  }

  send(msg) { this.net.send(Object.assign({ type: 'survey' }, msg)); }
  state() { return this.store.survey || { shapes: [], origin: null }; }

  build() {
    this.root = el('div', { class: 'survey' });
    this.render();
    return this.root;
  }

  render() {
    const r = this.root; if (!r || !r.isConnected && r.childNodes.length) return;
    const op = this.store.isOperator(), st = this.state(), g = this.store.geodesy;
    const keepScroll = r.parentElement ? r.parentElement.scrollTop : 0;
    r.innerHTML = '';

    const add = el('div', { class: 'row' });
    add.append(el('span', { class: 'muted', text: 'New' }));
    for (const [kind, label] of [['point', 'Point'], ['seglist', 'Seglist'], ['polygon', 'Polygon'], ['circle', 'Circle']]) {
      add.append(el('button', { text: label, disabled: op ? null : '', title: `click the map to place it`, onclick: () => { this.editor.start(kind); } }));
    }
    r.append(add);

    const snap = el('select', { title: 'Snap new and dragged vertices to a local grid', disabled: g ? null : '' });
    for (const v of SNAPS) snap.append(el('option', { value: v, text: v ? `${v} m` : 'off' }));
    snap.value = this.store.ui.surveySnap || 0;
    snap.addEventListener('change', () => { this.store.ui.surveySnap = Number(snap.value); });
    r.append(el('div', { class: 'row' }, [el('span', { class: 'muted', text: 'Snap' }), snap,
      el('span', { class: 'muted small', text: st.origin ? `origin ${num(st.origin.lat, 6)}, ${num(st.origin.lon, 6)}${st.origin_fixed ? ' (mission)' : ''}` : 'no origin: right-click the map, "Set origin here"' })]));

    r.append(el('div', { class: 'sep' }));
    const shapes = st.shapes;
    if (!shapes.length) r.append(el('div', { class: 'muted', text: 'No shapes yet. Pick New above, or right-click the map.' }));
    const sel = this.store.ui.surveySel;
    for (const s of shapes) {
      const P = planar(g, s.pts[0]);
      const row = el('div', { class: 'srow' + (s.id === sel ? ' on' : '') + (s.hidden ? ' hidden-shape' : '') });
      row.append(el('span', { class: 'swatch', style: `background:${cssColor(s.color)}` }),
        el('span', { class: 'slabel mono', text: s.label }), el('span', { class: 'muted', text: s.kind }),
        el('span', { class: 'muted small grow', text: summary(s, P) }));
      if (op) {
        row.append(el('button', { class: 'mini', text: s.hidden ? 'show' : 'hide', onclick: (e) => { e.stopPropagation(); this.send({ op: 'set', id: s.id, hidden: !s.hidden }); } }),
          el('button', { class: 'mini', text: '×', title: 'delete', onclick: (e) => { e.stopPropagation(); this.send({ op: 'delete', id: s.id }); } }));
      }
      row.addEventListener('click', () => { this.editor.select(s.id === sel ? null : s.id); if (s.id !== sel) this.center(s); });
      r.append(row);
      if (s.id === sel) r.append(this.detail(s, P, op));
    }
    if (op && shapes.length) r.append(el('div', { class: 'row' }, [el('button', { text: 'Clear all', onclick: () => { if (confirm('Delete every survey shape?')) this.send({ op: 'clear' }); } })]));

    r.append(el('div', { class: 'sep' }));
    const fmts = el('div', { class: 'seg small' });
    for (const [k, label] of FORMATS) {
      fmts.append(el('button', { class: 'seg-btn' + (k === this.format ? ' active' : ''), text: label, onclick: () => { this.format = k; safeSet('umc2.survey.format', k); this.render(); } }));
    }
    const only = el('input', { type: 'checkbox', id: 'survey-only' }); only.checked = this.selectedOnly;
    only.addEventListener('change', () => { this.selectedOnly = only.checked; this.render(); });
    const out = this.output();
    r.append(el('div', { class: 'row' }, [fmts, el('label', { class: 'small' }, [only, ' selected only']),
      el('button', { class: 'ubtn', text: 'Copy', onclick: () => copyText(out).then(() => toast(`copied ${out.split('\n').length} lines`)) })]));
    r.append(el('textarea', { class: 'survey-out mono', readonly: '', spellcheck: 'false', rows: 12, text: out }));
    if (r.parentElement) r.parentElement.scrollTop = keepScroll;
  }

  output() {
    let shapes = this.state().shapes.filter(s => !s.hidden);
    if (this.selectedOnly) shapes = shapes.filter(s => s.id === this.store.ui.surveySel);
    return formatShapes(shapes, this.format, this.store.geodesy);
  }

  center(s) {
    const m = this.editor.map;
    if (s.kind === 'circle') { const b = L.latLng(s.pts[0][0], s.pts[0][1]).toBounds(2 * s.radius); if (!m.getBounds().contains(b)) m.fitBounds(b.pad(0.2), { maxZoom: 19 }); return; }
    const b = L.latLngBounds(s.pts.map(p => [p[0], p[1]]));
    if (!m.getBounds().contains(b)) m.fitBounds(b.pad(0.2), { maxZoom: 19 });
  }

  detail(s, P, op) {
    const d = el('div', { class: 'sdetail' });
    if (op) {
      const label = el('input', { value: s.label, class: 'mono', size: 10, title: 'label (letters, digits, _ . -)' });
      label.addEventListener('change', () => this.send({ op: 'set', id: s.id, label: label.value }));
      const color = el('select');
      for (const c of new Set([s.color, ...COLORS])) color.append(el('option', { value: c, text: c }));
      color.value = s.color;
      color.addEventListener('change', () => this.send({ op: 'set', id: s.id, color: color.value }));
      d.append(el('div', { class: 'row' }, [el('span', { class: 'muted', text: 'Label' }), label, color]));
      if (s.kind === 'circle') {
        const rad = el('input', { type: 'number', value: num(s.radius), step: 'any', min: 0, class: 'mono', size: 8 });
        rad.addEventListener('change', () => this.send({ op: 'set', id: s.id, radius: Number(rad.value) }));
        d.append(el('div', { class: 'row' }, [el('span', { class: 'muted', text: 'Radius (m)' }), rad]));
      }
      if (s.kind === 'seglist' || s.kind === 'polygon') {
        const tf = (degs, scale) => this.send({ op: 'set', id: s.id, pts: transform(s, P, degs, scale) });
        d.append(el('div', { class: 'row' }, [
          el('span', { class: 'muted', text: 'Rotate' }),
          el('button', { class: 'mini', text: '−5°', onclick: () => tf(-5, 1) }), el('button', { class: 'mini', text: '−1°', onclick: () => tf(-1, 1) }),
          el('button', { class: 'mini', text: '+1°', onclick: () => tf(1, 1) }), el('button', { class: 'mini', text: '+5°', onclick: () => tf(5, 1) }),
          el('span', { class: 'muted', text: 'Scale' }),
          el('button', { class: 'mini', text: '−5%', onclick: () => tf(0, 0.95) }), el('button', { class: 'mini', text: '+5%', onclick: () => tf(0, 1.05) })]));
        d.append(el('div', { class: 'row' }, [
          el('button', { class: 'mini', text: 'Add vertices', title: 'click the map to append; Enter finishes', onclick: () => this.editor.start(s.kind, null, s.id) }),
          el('button', { class: 'mini', text: 'Reverse', onclick: () => this.send({ op: 'set', id: s.id, pts: s.pts.slice().reverse() }) }),
          el('button', { class: 'mini', text: 'Duplicate', onclick: () => this.send({ op: 'add', kind: s.kind, pts: transform(s, P, 0, 1, 10, -10), color: s.color }) })]));
      }
    }
    const t = el('table', { class: 'vtable mono' });
    t.append(el('tr', {}, ['#', 'local x', 'local y', 'lat', 'lon'].map(h => el('th', { text: h }))));
    s.pts.forEach((p, i) => {
      const [x, y] = P.fwd(p[0], p[1]);
      const cell = (v, d, apply, enabled) => {
        const inp = el('input', { value: num(v, d), class: 'mono', size: d > 4 ? 12 : 8, disabled: enabled ? null : '' });
        inp.addEventListener('change', () => {
          const n = Number(inp.value); if (!Number.isFinite(n)) { toast('not a number'); return; }
          const pts = s.pts.map(q => q.slice()); pts[i] = apply(n); this.send({ op: 'set', id: s.id, pts });
        });
        return el('td', {}, [inp]);
      };
      const local = op && P.local;
      t.append(el('tr', {}, [el('td', { text: i }),
        cell(x, 2, (n) => P.inv(n, y), local), cell(y, 2, (n) => P.inv(x, n), local),
        cell(p[0], 8, (n) => [n, p[1]], op), cell(p[1], 8, (n) => [p[0], n], op)]));
    });
    d.append(t);
    return d;
  }
}

function safeGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function safeSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
