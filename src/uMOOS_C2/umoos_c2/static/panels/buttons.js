// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// User buttons (button_<row>x<col> grid, bottom right) and the actions drop-down, from the config block.
import { el, toast } from '../ui.js';

export class Buttons {
  constructor(store, net) {
    this.store = store; this.net = net;
    this.bar = document.getElementById('buttons-bar');
    this.select = document.getElementById('actions-select');
    this.select.addEventListener('change', () => this.runAction());
    this.render();
    store.on('hello', () => this.render());
  }

  render() {
    const cfg = this.store.config(); if (!cfg) return;
    const op = this.store.isOperator();
    this.bar.innerHTML = '';
    this.bar.classList.add('btn-grid');
    const cols = Math.max(0, ...cfg.buttons.map(b => b.col));
    this.bar.style.gridTemplateColumns = `repeat(${cols}, auto)`;
    for (const b of cfg.buttons) {
      const btn = el('button', { class: 'ubtn', text: b.label, title: `button_${b.id}\n` + b.posts.map(p => `${p.var}=${p.value}`).join('\n') });
      btn.style.gridRow = String(b.row); btn.style.gridColumn = String(b.col);
      if (b.color) { btn.style.background = b.color; btn.style.color = contrast(b.color); btn.style.borderColor = b.color; }
      if (!op) btn.disabled = true;
      btn.addEventListener('click', () => { this.net.send({ type: 'button', id: b.id }); toast(`${b.label}`); });
      this.bar.append(btn);
    }
    this.select.innerHTML = '';
    this.select.append(el('option', { value: '', text: cfg.actions.length ? 'Actions…' : 'no actions' }));
    cfg.actions.forEach((a, i) => {
      if (a.divider && i > 0) this.select.append(el('option', { disabled: true, text: '────────' }));
      this.select.append(el('option', { value: String(i), text: `${a.var} = ${a.value}` + (a.menu_key ? `  [${a.menu_key}]` : '') }));
    });
    this.select.disabled = !op || !cfg.actions.length;
  }

  runAction() {
    const i = this.select.value; this.select.value = '';
    if (i === '') return;
    const a = this.store.config().actions[Number(i)]; if (!a) return;
    this.net.send({ type: 'action', var: a.var, value: a.value, menu_key: a.menu_key || '' });
    toast(a.menu_key ? `actions [${a.menu_key}]` : `${a.var} = ${a.value}`);
  }
}

export function contrast(css) {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(css || '');
  if (!m) return '';
  const [r, g, b] = [1, 2, 3].map(i => parseInt(m[i], 16));
  return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? '#111' : '#fff';
}
