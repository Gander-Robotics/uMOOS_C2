// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Device layout. Desktop keeps the side panes. A touch device (finger as
// the primary pointer) is a phone or a tablet by its shortest screen side,
// and docks one panel at a time: along the bottom in portrait, on the right
// in landscape, so the map keeps the rest. ?layout=phone|tablet|desktop
// forces one (remembered on this device); ?layout=auto goes back.
const KINDS = ['phone', 'tablet', 'desktop'];
const PHONE_MAX_SIDE = 600;

function forced() {
  const q = new URLSearchParams(location.search).get('layout');
  try {
    if (q === 'auto') localStorage.removeItem('umc2.layout');
    else if (KINDS.includes(q)) localStorage.setItem('umc2.layout', q);
    const v = localStorage.getItem('umc2.layout');
    return KINDS.includes(v) ? v : null;
  } catch (e) { return KINDS.includes(q) ? q : null; }
}

export function detectLayout() {
  const coarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
  const shortSide = Math.min(screen.width, screen.height);
  const force = forced();
  const kind = force || (coarse ? (shortSide < PHONE_MAX_SIDE ? 'phone' : 'tablet') : 'desktop');
  const portrait = window.innerHeight >= window.innerWidth;
  return {
    kind, forced: !!force, touch: kind !== 'desktop', portrait,
    dock: kind === 'desktop' ? 'side' : (portrait ? 'bottom' : 'right'),
    coarse, touch_points: navigator.maxTouchPoints || 0,
    screen: [screen.width, screen.height], viewport: [window.innerWidth, window.innerHeight],
    dpr: window.devicePixelRatio || 1, ua: navigator.userAgent,
  };
}

export function applyLayout(info) {
  const c = document.body.classList;
  for (const k of KINDS) c.toggle(k, info.kind === k);
  c.toggle('touch', info.touch);
  c.toggle('portrait', info.portrait); c.toggle('landscape', !info.portrait);
  c.toggle('dock-bottom', info.dock === 'bottom'); c.toggle('dock-right', info.dock === 'right');
  return info;
}

// Calls onChange(info) when the layout class changes (rotation, split
// screen, a resized window crossing the threshold).
export function watchLayout(onChange) {
  let cur = applyLayout(detectLayout());
  let t = null;
  const check = () => {
    clearTimeout(t);
    t = setTimeout(() => {
      const next = detectLayout();
      const changed = next.kind !== cur.kind || next.dock !== cur.dock;
      cur = applyLayout(next);
      onChange(cur, changed);
    }, 120);
  };
  window.addEventListener('resize', check);
  window.addEventListener('orientationchange', check);
  return () => cur;
}
