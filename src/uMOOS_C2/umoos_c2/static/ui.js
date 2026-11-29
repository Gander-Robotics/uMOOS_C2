// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Small DOM helpers shared by the panels.
export function el(tag, attrs = {}, children = []) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k === 'html') e.innerHTML = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) e.setAttribute(k, v);
  }
  for (const c of [].concat(children)) if (c !== null && c !== undefined) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}

let toastTimer = null;
export function toast(text, ms = 3000) {
  const t = document.getElementById('toast');
  t.textContent = text; t.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), ms);
}

export function modal(title, bodyEl, buttons) {
  const m = document.getElementById('modal'), box = document.getElementById('modal-box');
  box.innerHTML = '';
  box.append(el('h3', { text: title }), bodyEl);
  const row = el('div', { class: 'row' });
  for (const [label, fn, primary] of buttons) {
    row.append(el('button', { text: label, class: primary ? 'ubtn' : '', onclick: () => { closeModal(); if (fn) fn(); } }));
  }
  box.append(row);
  m.classList.remove('hidden');
  m.onclick = (e) => { if (e.target === m) closeModal(); };
}
export function closeModal() { document.getElementById('modal').classList.add('hidden'); }

export function copyText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text).then(() => toast(`copied: ${text}`));
  const ta = document.createElement('textarea'); ta.value = text; document.body.append(ta); ta.select();
  try { document.execCommand('copy'); toast(`copied: ${text}`); } catch (e) {}
  ta.remove();
  return Promise.resolve();
}

export function fmtAge(sec) {
  if (sec === null || sec === undefined || !isFinite(sec)) return '-';
  if (sec < 60) return `${sec.toFixed(0)}s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m${Math.floor(sec % 60).toString().padStart(2, '0')}s`;
  return `${(sec / 3600).toFixed(1)}h`;
}
