// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// uMOOS_C2 browser client entry point.
import { Store } from './store.js';
import { Geodesy } from './geodesy.js';
import { MapView } from './map.js';
import { MoosCanvas } from './layers/canvas.js';
import { Scene3D } from './scene3d.js';
import { Infocast } from './panels/infocast.js';
import { Side } from './panels/side.js';
import { Buttons } from './panels/buttons.js';
import { Contexts } from './panels/contexts.js';
import { SurveyEditor } from './layers/survey.js';
import { SurveyPanel } from './panels/survey.js';
import { Bottom } from './panels/bottom.js';
import { makeResizer } from './resizer.js';
import { installKeys } from './keys.js';
import { el, toast, modal, closeModal } from './ui.js';
import { loadThemes, initTheme, toggleMode } from './theme.js';
import { watchLayout } from './layout.js';

const store = new Store();
// Device layout first: panels read the body classes when they are built.
const layout = watchLayout((info, changed) => { sendDevice(info); if (changed) { applyLayout(); dockChanged(); } });
store.layout = layout;
store.ui = { pinned: null, drawing: null, dropPoints: [], lastClick: null, lastRightClick: null, hover: null, nameMode: null,
             follow: 'off', device: null, showDevice: true, vectorZoom: 2.0 };

class Net {
  constructor(store) {
    this.store = store; this.ws = null; this.backoff = 500; this.pending = [];
    const q = new URLSearchParams(location.search);
    const token = q.get('token');
    if (token) { try { localStorage.setItem('umc2.token', token); } catch (e) {} history.replaceState(null, '', location.pathname); }
    this.token = token || safeGet('umc2.token') || '';
    this.label = safeGet('umc2.label') || defaultLabel();
  }
  connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const url = `${proto}://${location.host}/ws?token=${encodeURIComponent(this.token)}&label=${encodeURIComponent(this.label)}`;
    const ws = new WebSocket(url);
    this.ws = ws;
    ws.onopen = () => { this.backoff = 500; setBadge('connected', ''); for (const m of this.pending) ws.send(m); this.pending = []; };
    ws.onmessage = (ev) => { let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; } this.store.apply(msg); };
    ws.onclose = () => { setBadge('offline', 'offline'); this.store.ready = false; setTimeout(() => this.connect(), this.backoff); this.backoff = Math.min(8000, this.backoff * 1.7); };
    ws.onerror = () => { try { ws.close(); } catch (e) {} };
  }
  send(obj) {
    const text = JSON.stringify(obj);
    if (this.ws && this.ws.readyState === 1) this.ws.send(text); else this.pending.push(text);
  }
  setLabel(label) { this.label = label; try { localStorage.setItem('umc2.label', label); } catch (e) {} this.send({ type: 'label', label }); }
}

function safeGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function defaultLabel() {
  const ua = navigator.userAgent;
  const dev = /iPhone|iPad|Android/.test(ua) ? 'mobile' : (navigator.platform || 'browser');
  return `${dev}-${Math.random().toString(36).slice(2, 6)}`;
}
function setFavicon(online) {
  const bg = online ? '#2ea043' : '#da3633';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="5" fill="${bg}"/>`
    + `<text x="16" y="21" text-anchor="middle" textLength="28" lengthAdjust="spacingAndGlyphs" `
    + `font-family="Helvetica,Arial,sans-serif" font-size="15" font-weight="700" fill="#fff">MC2</text></svg>`;
  document.getElementById('favicon').href = 'data:image/svg+xml,' + encodeURIComponent(svg);
}
function setBadge(text, cls) {
  const b = document.getElementById('role-badge');
  b.textContent = text; b.className = 'badge ' + (cls || '');
  setFavicon(cls !== 'offline');
}

const net = new Net(store);
const themesReady = loadThemes();
let survey = null, mapView = null, scene3d = null, canvas = null, infocast = null, side = null, buttons = null, contexts = null, geodesy = null, bottom = null;

store.on('hello', (hello) => {
  document.getElementById('community').textContent = `${hello.community} · ${hello.app}`;
  document.title = `uMOOS_C2 · ${hello.community}`;
  store.surveyMode = hello.mode === 'survey';
  document.body.classList.toggle('survey-mode', store.surveyMode);
  setBadge(hello.role, hello.role);
  themesReady.then(() => initTheme(hello.config));
  geodesy = hello.origin ? new Geodesy(hello.origin.lat, hello.origin.lon) : null;
  store.geodesy = geodesy;
  if (!mapView) {
    mapView = new MapView(document.getElementById('map'), store, net, hello);
    canvas = new MoosCanvas(store);
    canvas.addTo(mapView.map);
    store.canvas = canvas; store.mapView = mapView;
    scene3d = new Scene3D(store, mapView);
    store.scene3d = scene3d;
    infocast = new Infocast(store, net);
    side = new Side(store, net, mapView);
    buttons = new Buttons(store, net);
    survey = new SurveyEditor(store, net, mapView);
    store.surveyEditor = survey;
    side.survey = new SurveyPanel(store, net, survey);
    contexts = new Contexts(store, net, mapView, canvas, side);
    bottom = new Bottom(store, net, side);
    installKeys(store, net, mapView, infocast, side, contexts);
    wireTopbar();
    makeResizer(document.getElementById('split-infocast'), { axis: 'x', cssVar: '--infocast-w', dir: 1, min: 260, max: 900, key: 'umc2.w.infocast', initial: 380 });
    makeResizer(document.getElementById('split-side'), { axis: 'x', cssVar: '--side-w', dir: -1, min: 280, max: 900, key: 'umc2.w.side', initial: 420 });
    makeResizer(document.getElementById('split-lists'), { axis: 'y', cssVar: '--ic-lists-h', dir: 1, min: 80, max: 600, key: 'umc2.h.lists', initial: 170 });
    makeDock();
    if (store.surveyMode) { side.show('survey'); if (!hello.origin) mapView.openGoto('no origin yet: type where to start, or right-click the map → Set origin here'); }
  } else {
    mapView.applyHello(hello);
    buttons.render();
  }
  if (hello.config.warnings && hello.config.warnings.length) {
    toast(`${hello.config.warnings.length} config warning(s): see the uMOOS_C2 appcast`);
  }
  sendDevice(layout());
});

// What this device is, for the client list (Log panel) and the backend.
function sendDevice(info) {
  if (!store.hello) return;
  net.send({ type: 'device', device: { kind: info.kind, dock: info.dock, forced: info.forced, portrait: info.portrait,
    coarse: info.coarse, touch_points: info.touch_points, screen: info.screen, viewport: info.viewport, dpr: info.dpr } });
}

// Touch layouts dock one panel at a time (the infocast or one dashboard),
// with a tab strip to switch and a grip to resize: the grip drags the top
// edge in portrait, the left edge in landscape.
const DOCK_TABS = [['infocast', 'Infocast'], ['dash', 'uDashFast'], ['graphviz', 'uGraphViz'], ['survey', 'Survey'],
  ['commander', 'Cmd'], ['scope', 'Scope'], ['layers', 'Layers'], ['oplog', 'Log']];
const SURVEY_TABS = new Set(['survey', 'layers']);
let dockTabs = null;
function makeDock() {
  const icShow = infocast.show.bind(infocast), sideShow = side.show.bind(side), sideHide = side.hide.bind(side), icHide = infocast.hide.bind(infocast);
  infocast.show = () => { if (layout().touch && side.visible) sideHide(); icShow(); placeDockTabs(); };
  infocast.hide = () => { icHide(); placeDockTabs(); };
  side.show = (name, arg) => { if (layout().touch && infocast.visible) icHide(); sideShow(name, arg); placeDockTabs(); };
  side.hide = () => { sideHide(); placeDockTabs(); };
  dockTabs = el('div', { id: 'dock-tabs', class: 'dock-tabs' });
  for (const [name, label] of DOCK_TABS) {
    if (store.surveyMode && !SURVEY_TABS.has(name)) continue;
    dockTabs.append(el('button', { 'data-tab': name, text: label, onclick: () => (name === 'infocast' ? infocast.toggle() : side.show(name)) }));
  }
  for (const p of [infocast.root, side.root]) {
    const gy = el('div', { class: 'dock-grip dock-grip-y', title: 'drag to resize' }), gx = el('div', { class: 'dock-grip dock-grip-x', title: 'drag to resize' });
    p.prepend(gy); p.append(gx);
    makeResizer(gy, { axis: 'y', cssVar: '--dock-h', dir: -1, min: 140, max: 2000, key: 'umc2.dock.h', initial: Math.round(window.innerHeight * 0.45) });
    makeResizer(gx, { axis: 'x', cssVar: '--dock-w', dir: -1, min: 240, max: 2000, key: 'umc2.dock.w', initial: Math.round(window.innerWidth * 0.4) });
  }
  dockChanged();
}
function placeDockTabs() {
  if (!dockTabs) return;
  const open = infocast.visible ? infocast.root : side.visible ? side.root : null;
  if (open) open.querySelector('.dock-grip-y').after(dockTabs); else dockTabs.remove();
  const cur = infocast.visible ? 'infocast' : side.visible ? side.current : '';
  for (const b of dockTabs.children) b.classList.toggle('active', b.dataset.tab === cur);
}
function dockChanged() {
  if (!infocast || !side) return;
  if (layout().touch && infocast.visible && side.visible) side.hide();
  placeDockTabs();
}

store.on('status', () => {
  const st = store.status; if (!st) return;
  const el = document.getElementById('status-readout');
  const warp = st.warp && st.warp !== 1 ? ` warp ${st.warp}` : '';
  const t = new Date(st.moos_time * 1000).toISOString().slice(11, 19);
  el.textContent = `${st.db_connected ? 'MOOSDB' : 'NO MOOSDB'} · ${t}Z${warp} · ${store.vehicles.size} veh · ${store.geo.size} shapes`;
  if (!st.db_connected) setBadge('no MOOSDB', 'offline'); else if (document.getElementById('role-badge').textContent !== store.role) setBadge(store.role, store.role);
});

// Survey mode: the origin can be set after start; local x/y follow it.
store.on('survey', () => {
  const o = store.survey && store.survey.origin; if (!o || !store.hello) return;
  const cur = store.hello.origin;
  if (cur && cur.lat === o.lat && cur.lon === o.lon) return;
  store.hello.origin = { lat: o.lat, lon: o.lon };
  geodesy = new Geodesy(o.lat, o.lon); store.geodesy = geodesy;
  if (survey) survey.render();
  store.emit('survey');
});

store.on('control', (msg) => {
  if (msg.action === 'center' && mapView) {
    if (msg.lat !== undefined) mapView.centerOn(msg.lat, msg.lon, msg.zoom);
    else if (msg.vname) { const v = store.vehicles.get(msg.vname); if (v) mapView.centerOn(v.lat, v.lon, msg.zoom); }
  }
  if (msg.action === 'active') { store.activeVname = msg.vname; store.emit('vehicles'); }
});

store.on('error', (msg) => toast(msg.message || 'error'));

// Role changes come from the lock/unlock exchange; every control re-reads it.
store.on('role', (msg) => {
  setBadge(store.role, store.role);
  if (buttons) buttons.render();
  if (side) side.rerender();
  if (contexts) contexts.onRoleChange();
  if (msg.ok === false) toast('wrong password');
  else toast(store.isOperator() ? 'controls unlocked' : 'controls locked');
});

function lockDialog() {
  if (!store.hello) return;
  if (store.isOperator()) {
    const body = el('p', { text: 'Lock controls on this device? Viewing continues; buttons, contexts and pokes are refused until unlocked.' });
    modal('Lock controls', body, [['Cancel', null], ['Lock', () => net.send({ type: 'lock' }), true]]);
    return;
  }
  if (store.hello.local) { net.send({ type: 'unlock', password: '' }); return; }
  if (store.hello.allow_remote_operators === false) { toast('remote operators are disabled in the config'); return; }
  const input = el('input', { type: 'password', placeholder: 'operator password', autocomplete: 'off', style: 'width:100%' });
  const body = el('div', {}, [el('p', { text: 'Enter the operator password from the uMOOS_C2 config to enable commands on this device.' }), input]);
  const go = () => net.send({ type: 'unlock', password: input.value });
  modal('Unlock controls', body, [['Cancel', null], ['Unlock', go, true]]);
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { closeModal(); go(); } });
  setTimeout(() => input.focus(), 50);
}

// Narrow screens: the button bars move into a bottom sheet behind the menu
// button. Touch devices: the panel buttons always do (the dock has tabs);
// the user buttons stay under the map on a tablet.
const narrow = window.matchMedia('(max-width: 800px)');
function applyLayout() {
  const topbar = document.getElementById('topbar'), sheet = document.getElementById('sheet-body');
  const bb = document.getElementById('buttons-bar'), tb = document.getElementById('tools-bar');
  const touch = document.body.classList.contains('touch');
  if (narrow.matches) sheet.append(bb);
  else document.getElementById('buttons-row').append(bb);    // user buttons live under the map, as in pMarineViewer
  if (narrow.matches || touch) sheet.append(tb);
  else topbar.insertBefore(tb, document.getElementById('btn-menu'));
  document.body.classList.toggle('narrow', narrow.matches);
  if (!narrow.matches && !touch) closeSheet();
}
function closeSheet() { document.getElementById('sheet').classList.add('hidden'); }
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeSheet(); });
// An observer tapping a greyed control gets told why, instead of nothing happening.
document.addEventListener('pointerdown', (e) => {
  if (!store.hello || store.isOperator()) return;
  if (e.target.closest('#buttons-bar, .cmd-grid, .dash-list, #actions-select')) toast('read-only on this device: tap the role badge to unlock', 2500);
});
narrow.addEventListener('change', applyLayout);
applyLayout();

function wireTopbar() {
  const toggle = (id, panel) => document.getElementById(id).addEventListener('click', () => panel());
  toggle('btn-infocast', () => infocast.toggle());
  toggle('btn-scope', () => side.show('scope'));
  toggle('btn-commander', () => side.show('commander'));
  toggle('btn-dash', () => side.show('dash'));
  toggle('btn-graphviz', () => side.show('graphviz'));
  toggle('btn-poke', () => side.show('poke'));
  toggle('btn-oplog', () => side.show('oplog'));
  toggle('btn-layers', () => side.show('layers'));
  toggle('btn-survey', () => side.show('survey'));
  toggle('btn-3d', () => scene3d.toggle());
  document.getElementById('btn-3d').classList.toggle('hidden', !scene3d.available());
  store.on('scene3d', (on) => document.getElementById('btn-3d').classList.toggle('active', on));
  toggle('btn-help', () => side.show('help'));
  toggle('btn-theme', () => toggleMode());
  document.getElementById('role-badge').addEventListener('click', lockDialog);
  document.getElementById('btn-menu').addEventListener('click', () => document.getElementById('sheet').classList.toggle('hidden'));
  document.getElementById('sheet').addEventListener('click', (e) => { if (e.target.tagName === 'BUTTON') closeSheet(); });
  document.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => {
    const id = b.getAttribute('data-close');
    if (id === 'infocast') infocast.hide(); else side.hide();
  }));
}

net.connect();
window.umc2 = { store, net };
