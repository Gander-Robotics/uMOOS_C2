// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Forward UTM identical to MOOS-IvP's CMOOSGeodesy (and pymoos2.geodesy):
// local x = east, y = north in meters from the mission origin. Only the
// forward direction lives in the browser; the server does the inverse.
const PI = 3.14159265;
const DEG2RAD = PI / 180.0;
const A = 6378137.0;
const E2 = 0.00669438;
const K0 = 0.9996;
const EARTH_R = 6378137.0;

function zoneNumber(lat, lon) {
  const longTemp = (lon + 180) - Math.trunc((lon + 180) / 360) * 360 - 180;
  let zone = Math.trunc((longTemp + 180) / 6) + 1;
  if (lat >= 56 && lat < 64 && longTemp >= 3 && longTemp < 12) zone = 32;
  if (lat >= 72 && lat < 84) {
    if (longTemp >= 0 && longTemp < 9) zone = 31;
    else if (longTemp >= 9 && longTemp < 21) zone = 33;
    else if (longTemp >= 21 && longTemp < 33) zone = 35;
    else if (longTemp >= 33 && longTemp < 42) zone = 37;
  }
  return zone;
}

export function llToUtm(lat, lon) {
  const longTemp = (lon + 180) - Math.trunc((lon + 180) / 360) * 360 - 180;
  const latRad = lat * DEG2RAD;
  const lonRad = longTemp * DEG2RAD;
  const zone = zoneNumber(lat, lon);
  const lonOriginRad = ((zone - 1) * 6 - 180 + 3) * DEG2RAD;
  const ep2 = E2 / (1 - E2);
  const s = Math.sin(latRad), c = Math.cos(latRad), t = Math.tan(latRad);
  const n = A / Math.sqrt(1 - E2 * s * s);
  const T = t * t;
  const C = ep2 * c * c;
  const a = c * (lonRad - lonOriginRad);
  const M = A * ((1 - E2 / 4 - 3 * E2 * E2 / 64 - 5 * E2 * E2 * E2 / 256) * latRad
    - (3 * E2 / 8 + 3 * E2 * E2 / 32 + 45 * E2 * E2 * E2 / 1024) * Math.sin(2 * latRad)
    + (15 * E2 * E2 / 256 + 45 * E2 * E2 * E2 / 1024) * Math.sin(4 * latRad)
    - (35 * E2 * E2 * E2 / 3072) * Math.sin(6 * latRad));
  const easting = K0 * n * (a + (1 - T + C) * a * a * a / 6
    + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * a * a * a * a * a / 120) + 500000.0;
  let northing = K0 * (M + n * t * (a * a / 2 + (5 - T + 9 * C + 4 * C * C) * a * a * a * a / 24
    + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * a * a * a * a * a * a / 720));
  if (lat < 0) northing += 10000000.0;
  return { northing, easting, zone };
}

export class Geodesy {
  constructor(lat0, lon0) {
    this.lat0 = lat0; this.lon0 = lon0;
    const o = llToUtm(lat0, lon0);
    this.n0 = o.northing; this.e0 = o.easting; this.zone = o.zone;
  }
  latlonToXY(lat, lon) {
    const u = llToUtm(lat, lon);
    return { x: u.easting - this.e0, y: u.northing - this.n0 };
  }
  // Inverse of latlonToXY by Newton steps on the forward, to well under 1 mm.
  xyToLatlon(x, y) {
    let lat = this.lat0 + y / 111320, lon = this.lon0 + x / (111320 * Math.cos(this.lat0 * Math.PI / 180));
    for (let i = 0; i < 8; i++) {
      const p = this.latlonToXY(lat, lon), h = 1e-7;
      const pa = this.latlonToXY(lat + h, lon), po = this.latlonToXY(lat, lon + h);
      const a = (pa.x - p.x) / h, b = (po.x - p.x) / h, c = (pa.y - p.y) / h, d = (po.y - p.y) / h;
      const ex = x - p.x, ey = y - p.y, det = a * d - b * c;
      lat += (d * ex - b * ey) / det; lon += (a * ey - c * ex) / det;
      if (Math.hypot(ex, ey) < 1e-4) break;
    }
    return { lat, lon };
  }
}

// Web Mercator meters per pixel at a latitude and (fractional) zoom.
export function metersPerPixel(lat, zoom) {
  return Math.cos(lat * Math.PI / 180) * 2 * Math.PI * EARTH_R / (256 * Math.pow(2, zoom));
}

export function relAng(x1, y1, x2, y2) {
  let a = Math.atan2(x2 - x1, y2 - y1) * 180 / Math.PI;
  if (a < 0) a += 360;
  return a;
}

export function fmt(v, d = 2) { return (v === null || v === undefined || Number.isNaN(v)) ? '-' : Number(v).toFixed(d); }
