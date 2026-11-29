// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Keyboard shortcuts. A pMarineViewer key does the same thing here unless
// the map or browser gives it a better job; see the README for those.
import { toggleMode } from './theme.js';

const PAN_PX = 150, PAN_SLOW_PX = 40, PAN_FINE_PX = 10;
const ARROWS = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };

export function installKeys(store, net, mapView, infocast, side, contexts) {
  const layerKeys = { p: 'polygon', s: 'seglist', j: 'point', m: 'marker', t: 'trails', h: 'hash', g: 'grid', u: 'oparea', r: 'drop',
    '%': 'seglr', '#': 'range_pulse', '@': 'comms_pulse' };
  const flip = (key) => { store.layers[key] = !(store.layers[key] !== false); store.emit('layers'); };
  const gridOpacity = (delta) => {
    const cur = store.ui.gridOpacity !== undefined ? store.ui.gridOpacity : store.config().grid_opaqueness;
    store.ui.gridOpacity = Math.min(1, Math.max(0, cur + delta)); store.emit('layers');
  };
  const markerScale = (f) => { store.ui.markerScale = f ? (store.ui.markerScale || store.config().marker_scale || 1) * f : store.config().marker_scale; store.emit('layers'); };
  const vehicleScale = (f) => {
    const vc = store.config().vehicles;
    if (store.ui.baseShapeScale === undefined) store.ui.baseShapeScale = vc.shape_scale;
    vc.shape_scale = f ? vc.shape_scale * f : store.ui.baseShapeScale; store.emit('vehicles');
  };
  const trails = (key, f, lo, hi) => { const t = store.config().trails; t[key] = Math.min(hi, Math.max(lo, t[key] * f)); store.emit('layers'); };
  const clearHistory = (vname) => net.send({ type: 'trail_reset', vname });

  const handlers = {
    ctrl: {
      KeyA: () => infocast.toggle(), KeyZ: () => mapView.centerOrigin(), Digit9: () => clearHistory('all'),
      KeyK: () => { if (store.activeVname) clearHistory(store.activeVname); },
      KeyV: () => flip('vehicles'), KeyG: () => gridOpacity(0.1), KeyM: () => markerScale(0.8),
      KeyC: () => { const v = store.activeVehicle(); if (v) mapView.map.panTo([v.lat, v.lon]); },
      Space: () => infocast.setMode('paused'), KeyE: () => infocast.setMode('events'), KeyS: () => infocast.setMode('streaming'),
      Slash: () => stepScope(1),
    },
    alt: {
      KeyV: () => flip('vector'), KeyC: () => flip('circle'), KeyG: () => gridOpacity(-0.1), KeyM: () => markerScale(1.25),
      KeyK: () => clearHistory('all'),
    },
  };

  let previousScope = '';
  const scopeSelect = () => document.getElementById('scope-var');
  const setScope = (el, value) => { previousScope = el.value; el.value = value; el.dispatchEvent(new Event('change')); };
  function stepScope(step) {
    const el = scopeSelect(); if (!el || !el.options.length) return;
    setScope(el, el.options[(el.selectedIndex + step + el.options.length) % el.options.length].value);
  }

  document.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      if (e.key === 'Escape') e.target.blur();
      return;
    }
    const sv = store.surveyEditor;
    if (sv && sv.draft) {
      if (e.key === 'Escape') { sv.cancel(); return; }
      if (e.key === 'Enter') { sv.finish(); return; }
      if (e.key === 'Backspace' || e.key === 'Delete') { e.preventDefault(); sv.undo(); return; }
    }
    if (e.key === 'Escape' && sv && store.ui.surveySel) { sv.select(null); return; }
    if (e.key === 'Escape') { contexts.cancel(); side.hide(); if (store.ui.gotoMark) { store.ui.gotoMark = null; store.emit('ui'); } return; }
    if (e.key === 'Enter') { contexts.finishDrawing(); return; }
    if (e.metaKey) return;
    if (ARROWS[e.key] && !e.shiftKey) {
      e.preventDefault();
      const px = e.altKey ? PAN_SLOW_PX : e.ctrlKey ? PAN_FINE_PX : PAN_PX;
      mapView.map.panBy([ARROWS[e.key][0] * px, ARROWS[e.key][1] * px], { animate: false });
      return;
    }
    if (e.ctrlKey && e.altKey) { if (e.code === 'KeyM') { e.preventDefault(); markerScale(0); } return; }
    if (e.ctrlKey || e.altKey) {
      const fn = (e.ctrlKey ? handlers.ctrl : handlers.alt)[e.code];
      if (!fn || (e.ctrlKey && e.code === 'KeyC' && String(window.getSelection()))) return;
      e.preventDefault(); fn();
      return;
    }
    switch (e.key) {
      case 'i': mapView.map.zoomIn(0.5); break;
      case 'o': mapView.map.zoomOut(0.5); break;
      case 'f': mapView.fitFleet(); break;
      case 'z': mapView.fitAll(); break;
      case 'F': mapView.cycleFollow(); break;
      case '0': mapView.centerOrigin(); break;
      case '3': if (store.scene3d) store.scene3d.toggle(); break;
      case 'D': mapView.centerDevice(); break;
      case 'L': e.preventDefault(); mapView.openGoto(); break;
      case 'd': store.layers.datum = !store.layers.datum; store.emit('layers'); break;
      case 'c': { const b = mapView.fleetBounds(); if (b) mapView.map.panTo(b.getCenter()); break; }
      case 'C': flip('circle_labels'); break;
      case 'a': infocast.togglePane(); break;
      case 'A': side.show('scope'); { const i = side.body.querySelector('input'); if (i) { e.preventDefault(); i.focus(); } } break;
      case '/': { const el = scopeSelect(); if (el && previousScope) setScope(el, previousScope); break; }
      case 'n': store.ui.nameMode = nextNameMode(store); store.emit('vehicles'); break;
      case 'N': store.ui.nameMode = 'off'; store.emit('vehicles'); break;
      case 'v': cycleActive(store, net); break;
      case ' ': e.preventDefault(); side.show('commander'); break;
      case 'x': side.show('dash'); break;
      case 'V': side.show('graphviz'); break;
      case 'l': toggleMode(); break;
      case 'y': store.layers.trails_connect = !store.layers.trails_connect; store.emit('layers'); break;
      case 'b': for (const name of Object.keys(mapView.images)) mapView.toggleOverlay(name, !mapView.hasLayer(name)); break;
      case 'R': store.ui.dropPoints.pop(); store.emit('ui'); break;
      case 'k': infocast.toggleFlag('show_masked'); break;
      case 'w': infocast.toggleFlag('wrap'); break;
      case '+': vehicleScale(1.25); break;
      case '-': vehicleScale(0.8); break;
      case '\\': vehicleScale(0); break;
      case '<': trails('point_size', 0.8, 0.5, 10); break;
      case '>': trails('point_size', 1.25, 0.5, 10); break;
      case '(': trails('length', 0.8, 1, 5000); break;
      case ')': trails('length', 1.25, 1, 5000); break;
      default:
        if (layerKeys[e.key]) flip(layerKeys[e.key]);
        else if (e.key.toUpperCase() === e.key && layerKeys[e.key.toLowerCase()]) flip(layerKeys[e.key.toLowerCase()] + '_labels');
    }
  });
}

const NAME_MODES = ['names', 'names+mode', 'names+shortmode', 'names+depth', 'off'];
function nextNameMode(store) {
  const cur = store.ui.nameMode || store.config().vehicles.name_mode;
  const i = NAME_MODES.indexOf(cur);
  return NAME_MODES[(i + 1) % NAME_MODES.length];
}

function cycleActive(store, net) {
  const names = [...store.vehicles.keys()].sort();
  if (!names.length) return;
  const i = names.indexOf(store.activeVname);
  const next = names[(i + 1) % names.length];
  if (store.isOperator()) net.send({ type: 'set_active', vname: next });
  store.activeVname = next; store.emit('vehicles');
}
