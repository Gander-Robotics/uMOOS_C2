// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Typed coordinates for the go-to box. parseCoords returns {lat, lon} or
// {x, y} (local grid), or throws an Error whose message says what is wrong.
//
//   42.3584, -71.0876              decimal degrees, latitude first
//   42.3584N, 71.0876W             hemisphere after or before: N42.3584 W71.0876
//   42 21.504N, 71 05.256W         degrees and decimal minutes (° ' optional)
//   42°21'30.2"N 71°5'15.4"W       degrees, minutes, seconds
//   lat=42.3584,lon=-71.0876       MOOS keys
//   local 120,-40   x=120,y=-40    local x/y in meters
// With N/S/E/W the halves can come in either order.

const NUM = '[-+]?\\d+(?:\\.\\d+)?';

function normalize(text) {
  return String(text).trim()
    .replace(/[º˚]/g, '°').replace(/[′’‘`´]/g, "'").replace(/[″“”]/g, '"').replace(/''/g, '"')
    .replace(/−/g, '-').replace(/\s+/g, ' ');
}

function keyed(text, keys) {
  for (const k of keys) {
    const m = new RegExp(`(?:^|[\\s,;])${k}\\s*[=:]\\s*(${NUM})`, 'i').exec(text);
    if (m) return Number(m[1]);
  }
  return null;
}

function parseLocal(text) {
  let x = keyed(text, ['x']), y = keyed(text, ['y']);
  if (x === null || y === null) {
    const nums = text.replace(/^local\b/i, '').match(new RegExp(NUM, 'g')) || [];
    if (nums.length !== 2) throw new Error('local needs two numbers: local 120,-40');
    [x, y] = nums.map(Number);
  }
  return { x, y };
}

// Unit letters stuck to a number (42d21m30s, 42 deg 21 min) become ° ' ";
// what letters are left are hemispheres. A lowercase s right after a number
// is seconds; write S for south there.
function units(s) {
  return s.replace(/(\d)\s*deg(?![a-z])/gi, '$1°').replace(/(\d)\s*min(?![a-z])/gi, "$1'").replace(/(\d)\s*sec(?![a-z])/gi, '$1"')
    .replace(/(\d)d(?![a-z])/g, '$1°').replace(/(\d)m(?![a-z])/g, "$1'").replace(/(\d)s(?![a-z])/g, '$1"')
    .toUpperCase();
}

function splitHalves(s) {
  const seps = s.match(/[,;]/g) || [];
  if (seps.length === 1) return s.split(/[,;]/);
  if (seps.length > 1) throw new Error('more than one comma: use one to separate latitude and longitude');
  const letters = [...s.matchAll(/[NSEW]/g)];
  if (letters.length === 2) {
    const prefix = letters[0].index === 0;
    const at = prefix ? letters[1].index : letters[0].index + 1;
    return [s.slice(0, at), s.slice(at)];
  }
  const parts = s.split(' ');
  if (parts.length === 2) return parts;
  throw new Error('separate latitude and longitude with a comma');
}

function parseHalf(raw) {
  let s = raw.trim();
  if (!s) throw new Error('missing a coordinate');
  let hemi = null;
  const pre = /^([NSEW])\s*/.exec(s), post = /\s*([NSEW])$/.exec(s);
  if (pre && post && pre[0] !== s) throw new Error(`two hemisphere letters in "${raw.trim()}"`);
  if (pre) { hemi = pre[1]; s = s.slice(pre[0].length); }
  else if (post) { hemi = post[1]; s = s.slice(0, s.length - post[0].length); }
  const rest = s.replace(new RegExp(NUM, 'g'), '').replace(/[\s°'":]/g, '');
  if (rest) throw new Error(`can't read "${raw.trim()}"`);
  const nums = s.match(new RegExp(NUM, 'g')) || [];
  if (!nums.length || nums.length > 3) throw new Error(`can't read "${raw.trim()}"`);
  const neg = nums[0].startsWith('-');
  if (nums.slice(1).some(n => /^[-+]/.test(n))) throw new Error(`only the degrees can carry a sign in "${raw.trim()}"`);
  if (nums.slice(0, -1).some(n => n.includes('.'))) throw new Error(`only the last number can have decimals in "${raw.trim()}"`);
  const [d, m = 0, sec = 0] = nums.map(n => Math.abs(Number(n)));
  if (m >= 60 || sec >= 60) throw new Error(`minutes and seconds must be under 60 in "${raw.trim()}"`);
  if (neg && hemi) throw new Error(`both a minus sign and ${hemi} in "${raw.trim()}"`);
  let value = d + m / 60 + sec / 3600;
  if (neg || hemi === 'S' || hemi === 'W') value = -value;
  return { value, hemi };
}

export function parseCoords(text) {
  const s = normalize(text);
  if (!s) throw new Error('type a position');
  if (/^local\b/i.test(s) || /^x\s*[=:]/i.test(s)) return parseLocal(s);
  const klat = keyed(s, ['lat', 'latitude']), klon = keyed(s, ['lon', 'lng', 'long', 'longitude']);
  let lat, lon;
  if (klat !== null || klon !== null) {
    if (klat === null || klon === null) throw new Error('need both lat= and lon=');
    lat = klat; lon = klon;
  } else {
    const [a, b] = splitHalves(units(s)).map(parseHalf);
    const ns = (h) => h === 'N' || h === 'S', ew = (h) => h === 'E' || h === 'W';
    if ((ns(a.hemi) && ns(b.hemi)) || (ew(a.hemi) && ew(b.hemi))) throw new Error('both halves are the same direction');
    if (ew(a.hemi) || ns(b.hemi)) { lat = b.value; lon = a.value; }
    else { lat = a.value; lon = b.value; }
  }
  if (!(Math.abs(lat) <= 90)) throw new Error(`latitude ${lat} is out of range`);
  if (!(Math.abs(lon) <= 180)) throw new Error(`longitude ${lon} is out of range`);
  return { lat, lon };
}
