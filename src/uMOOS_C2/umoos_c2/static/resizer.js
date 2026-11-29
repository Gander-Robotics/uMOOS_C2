// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Drag handles for the panes. Each handle drives one CSS custom property
// (a pixel width or height), clamped, and remembered per device.
export function makeResizer(handle, { axis, cssVar, dir = 1, min, max, key, initial }) {
  const root = document.documentElement;
  let saved = null;
  try { saved = parseFloat(localStorage.getItem(key)); } catch (e) {}
  if (saved && saved >= min && saved <= max) root.style.setProperty(cssVar, saved + 'px');
  let start = 0, startVal = 0;
  const current = () => parseFloat(getComputedStyle(root).getPropertyValue(cssVar)) || initial;
  handle.addEventListener('pointerdown', (e) => {
    e.preventDefault(); handle.setPointerCapture(e.pointerId);
    start = axis === 'x' ? e.clientX : e.clientY; startVal = current();
    handle.classList.add('active'); document.body.classList.add('resizing');
  });
  handle.addEventListener('pointermove', (e) => {
    if (!handle.hasPointerCapture(e.pointerId)) return;
    const d = (axis === 'x' ? e.clientX : e.clientY) - start;
    root.style.setProperty(cssVar, Math.max(min, Math.min(max, startVal + dir * d)) + 'px');
  });
  const end = (e) => {
    if (!handle.hasPointerCapture(e.pointerId)) return;
    handle.releasePointerCapture(e.pointerId);
    handle.classList.remove('active'); document.body.classList.remove('resizing');
    try { localStorage.setItem(key, String(current())); } catch (err) {}
  };
  handle.addEventListener('pointerup', end); handle.addEventListener('pointercancel', end);
  handle.addEventListener('dblclick', () => { root.style.setProperty(cssVar, initial + 'px'); try { localStorage.removeItem(key); } catch (e) {} });
}
