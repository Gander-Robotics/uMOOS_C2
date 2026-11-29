// >>> SPDX-LICENSE >>>
// SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
// Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
// Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
// Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
// <<< SPDX-LICENSE <<<
// Survey math and the text the operator copies. Shapes keep lat/lon; local
// x/y come from the mission geodesy (MOOS forward UTM), or, with no origin,
// from a flat frame around a reference point for measuring only.

const M_PER_DEG = 111320;

export function planar(geodesy, ref) {
  if (geodesy) {
    return { local: true,
      fwd: (lat, lon) => { const p = geodesy.latlonToXY(lat, lon); return [p.x, p.y]; },
      inv: (x, y) => { const p = geodesy.xyToLatlon(x, y); return [p.lat, p.lon]; } };
  }
  const [lat0, lon0] = ref || [0, 0], k = M_PER_DEG * Math.cos(lat0 * Math.PI / 180);
  return { local: false,
    fwd: (lat, lon) => [(lon - lon0) * k, (lat - lat0) * M_PER_DEG],
    inv: (x, y) => [lat0 + y / M_PER_DEG, lon0 + x / k] };
}

export function num(v, d = 2) {
  const s = Number(v).toFixed(d).replace(/\.?0+$/, '');
  return s === '-0' ? '0' : s;
}

export function bearing(dx, dy) { return (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360; }

// Legs (length, compass bearing), total length and, for polygons, perimeter and area.
export function measure(shape, P) {
  const xy = shape.pts.map(p => P.fwd(p[0], p[1]));
  const legs = [];
  const n = xy.length, closed = shape.kind === 'polygon' && n >= 3;
  for (let i = 0; i < n - 1 + (closed ? 1 : 0); i++) {
    const a = xy[i], b = xy[(i + 1) % n], dx = b[0] - a[0], dy = b[1] - a[1];
    legs.push({ len: Math.hypot(dx, dy), brg: bearing(dx, dy), mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] });
  }
  const length = legs.reduce((s, l) => s + l.len, 0);
  let area = 0;
  if (closed) { for (let i = 0; i < n; i++) { const a = xy[i], b = xy[(i + 1) % n]; area += a[0] * b[1] - b[0] * a[1]; } area = Math.abs(area) / 2; }
  if (shape.kind === 'circle') area = Math.PI * shape.radius * shape.radius;
  return { xy, legs, length, area };
}

export function fmtLen(m) { return m >= 1000 ? `${num(m / 1000, 3)} km` : `${num(m, 1)} m`; }
export function fmtArea(a) { return a >= 10000 ? `${num(a / 10000, 3)} ha` : `${num(a, 0)} m²`; }

export function summary(shape, P) {
  const m = measure(shape, P);
  if (shape.kind === 'point') return '';
  if (shape.kind === 'circle') return `r ${fmtLen(shape.radius)} · ${fmtArea(m.area)}`;
  if (shape.kind === 'polygon') return `${shape.pts.length} pts · ${fmtArea(m.area)} · perimeter ${fmtLen(m.length)}`;
  return `${shape.pts.length} pts · ${fmtLen(m.length)}`;
}

// Rotate (degrees, clockwise as on a compass) and scale about the centroid.
export function transform(shape, P, degs = 0, scale = 1, dx = 0, dy = 0) {
  const xy = shape.pts.map(p => P.fwd(p[0], p[1]));
  const cx = xy.reduce((s, p) => s + p[0], 0) / xy.length, cy = xy.reduce((s, p) => s + p[1], 0) / xy.length;
  const t = -degs * Math.PI / 180, c = Math.cos(t), s = Math.sin(t);
  return xy.map(([x, y]) => {
    const u = (x - cx) * scale, v = (y - cy) * scale;
    return P.inv(cx + u * c - v * s + dx, cy + u * s + v * c + dy);
  });
}

const LL = 8;

function localSpec(shape, P) {
  const xy = shape.pts.map(p => P.fwd(p[0], p[1]));
  if (shape.kind === 'point' || shape.kind === 'circle') {
    const [x, y] = xy[0];
    return `x=${num(x)},y=${num(y)}` + (shape.kind === 'circle' ? `,radius=${num(shape.radius)}` : '');
  }
  return `pts={${xy.map(([x, y]) => `${num(x)},${num(y)}`).join(':')}}`;
}

const VIEW = { point: 'VIEW_POINT', seglist: 'VIEW_SEGLIST', polygon: 'VIEW_POLYGON', circle: 'VIEW_CIRCLE' };
const KEY = { point: 'point', seglist: 'points', polygon: 'polygon', circle: 'circle' };

export const FORMATS = [['moos', 'MOOS'], ['view', 'VIEW_*'], ['csv', 'CSV'], ['geojson', 'GeoJSON']];

export function formatShapes(shapes, format, geodesy) {
  if (format === 'csv') {
    const P = geodesy ? planar(geodesy) : null;
    const rows = ['label,kind,index,lat,lon,local_x,local_y,radius_m'];
    for (const s of shapes) s.pts.forEach((p, i) => {
      const xy = P ? P.fwd(p[0], p[1]) : null;
      rows.push([s.label, s.kind, i, p[0].toFixed(LL), p[1].toFixed(LL), xy ? num(xy[0]) : '', xy ? num(xy[1]) : '',
                 s.kind === 'circle' ? num(s.radius) : ''].join(','));
    });
    return rows.join('\n');
  }
  if (format === 'geojson') {
    const ring = (s) => { const r = s.pts.map(p => [Number(p[1].toFixed(LL)), Number(p[0].toFixed(LL))]); r.push(r[0]); return r; };
    const geom = (s) => s.kind === 'point' || s.kind === 'circle' ? { type: 'Point', coordinates: [Number(s.pts[0][1].toFixed(LL)), Number(s.pts[0][0].toFixed(LL))] }
      : s.kind === 'seglist' ? { type: 'LineString', coordinates: s.pts.map(p => [Number(p[1].toFixed(LL)), Number(p[0].toFixed(LL))]) }
      : { type: 'Polygon', coordinates: [ring(s)] };
    return JSON.stringify({ type: 'FeatureCollection', features: shapes.map(s => ({ type: 'Feature',
      properties: Object.assign({ label: s.label, kind: s.kind, color: s.color }, s.kind === 'circle' ? { radius_m: s.radius } : {}),
      geometry: geom(s) })) }, null, 1);
  }
  if (!geodesy) return '// no origin: local x/y need one. Right-click the map, "Set origin here",\n// or start with a mission file or --origin. CSV and GeoJSON work without it.';
  const P = planar(geodesy);
  const head = `// LatOrigin = ${num(geodesy.lat0, LL)}   LongOrigin = ${num(geodesy.lon0, LL)}`;
  if (format === 'view') {
    return [head, ...shapes.map(s => {
      const style = s.kind === 'point' ? `vertex_color=${s.color},vertex_size=6` : s.kind === 'circle' ? `edge_color=${s.color}`
        : `edge_color=${s.color},vertex_color=${s.color}`;
      return `${VIEW[s.kind]} = ${localSpec(s, P)},label=${s.label},${style}`;
    })].join('\n');
  }
  return [head, ...shapes.map(s => `${KEY[s.kind]} = ${localSpec(s, P)},label=${s.label}`)].join('\n');
}
