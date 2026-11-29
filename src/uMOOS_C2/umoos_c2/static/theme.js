// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Themes: curated palettes in themes.json, applied as CSS custom properties.
// The config names one palette for dark and one for light (theme_dark,
// theme_light); each device chooses the mode (dark, light, or auto to follow
// the OS) and remembers it in localStorage.
import { toast } from './ui.js';

let THEMES = {};
let names = { dark: 'graphite', light: 'solarized-light' };
let mode = 'dark';
const osLight = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
if (osLight) osLight.addEventListener('change', () => { if (mode === 'auto') apply(); });

export async function loadThemes() {
  try { THEMES = await (await fetch('/static/themes.json', { cache: 'no-cache' })).json(); } catch (e) { THEMES = {}; }
  return THEMES;
}
export function themes() { return THEMES; }
export function initTheme(cfg) {
  names = { dark: cfg.theme_dark || 'graphite', light: cfg.theme_light || 'solarized-light' };
  const root = document.documentElement;
  if (cfg.font_sans) root.style.setProperty('--sans', cfg.font_sans);
  if (cfg.font_mono) root.style.setProperty('--mono', cfg.font_mono);
  let saved = null;
  try { saved = localStorage.getItem('umc2.theme'); } catch (e) {}
  mode = saved || cfg.theme || 'dark';
  apply();
}
export function currentMode() { return mode; }
export function effectiveMode() { return mode === 'auto' ? (osLight && osLight.matches ? 'light' : 'dark') : mode; }
export function setMode(m) {
  mode = m;
  try { localStorage.setItem('umc2.theme', m); } catch (e) {}
  apply();
}
export function toggleMode() {
  setMode(effectiveMode() === 'dark' ? 'light' : 'dark');
  toast(`${effectiveMode()} theme: ${names[effectiveMode()]}`, 1500);
}
export function activeTheme() { return names[effectiveMode()]; }

function apply() {
  const em = effectiveMode();
  const name = names[em];
  const t = THEMES[name] || THEMES[em === 'light' ? 'solarized-light' : 'graphite'];
  const root = document.documentElement;
  if (t) for (const [k, v] of Object.entries(t.colors)) root.style.setProperty('--' + k.replace(/_/g, '-'), v);
  root.dataset.theme = t ? name : '';
  root.dataset.mode = em;
  root.style.colorScheme = em;
  document.dispatchEvent(new CustomEvent('umc2-theme', { detail: { mode: em, name } }));
}
