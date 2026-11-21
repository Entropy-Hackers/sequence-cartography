/** Geometry of the roll (Kreiskarte): one track wound as an Archimedean
 * spiral, starting in the centre (top) and ending outside, clockwise.
 * Same mapping as the Atlas icon (workers/video icon.py), so a position
 * sits at the same place on the icon and on the editor's roll. Pure
 * functions, no Angular. `t` is the fraction 0..1 along the whole track. */

export interface SpiralGeometry {
  size: number;
  turns: number;
  innerRadius: number;
  maxRadius: number;
}

export const ROLL_GEOMETRY: SpiralGeometry = { size: 256, turns: 8, innerRadius: 10, maxRadius: 110 };

export interface Point {
  x: number;
  y: number;
}

export function spiralPoint(t: number, g: SpiralGeometry = ROLL_GEOMETRY): Point {
  const c = g.size / 2;
  const r = g.innerRadius + (g.maxRadius - g.innerRadius) * t;
  const a = 2 * Math.PI * g.turns * t;
  return { x: c + r * Math.sin(a), y: c - r * Math.cos(a) };
}

/** SVG path data for the track between t0 and t1, as a polyline fine
 * enough to look smooth (about one point per 2 degrees). */
export function spiralPath(t0: number, t1: number, g: SpiralGeometry = ROLL_GEOMETRY): string {
  const from = Math.max(0, Math.min(1, t0));
  const to = Math.max(from, Math.min(1, t1));
  const steps = Math.max(2, Math.ceil(((to - from) * g.turns * 360) / 2));
  let d = '';
  for (let i = 0; i <= steps; i++) {
    const p = spiralPoint(from + ((to - from) * i) / steps, g);
    d += `${i === 0 ? 'M' : 'L'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`;
  }
  return d;
}

/** The track position (0..1) nearest to a point -- the winding whose
 * radius at that angle is closest, as icon.py resolves its pixels. */
export function spiralFraction(x: number, y: number, g: SpiralGeometry = ROLL_GEOMETRY): number {
  const c = g.size / 2;
  const dx = x - c;
  const dy = y - c;
  const r = Math.hypot(dx, dy);
  const angle = (Math.atan2(dx, -dy) + 2 * Math.PI) % (2 * Math.PI);
  const step = (g.maxRadius - g.innerRadius) / g.turns;
  const k = Math.max(0, Math.round((r - g.innerRadius) / step - angle / (2 * Math.PI)));
  const candidates = [k - 1, k, k + 1].filter((n) => n >= 0);
  let best = 0;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const n of candidates) {
    const t = Math.min(1, (angle / (2 * Math.PI) + n) / g.turns);
    const p = spiralPoint(t, g);
    const distance = Math.hypot(p.x - x, p.y - y);
    if (distance < bestDistance) {
      bestDistance = distance;
      best = t;
    }
  }
  return best;
}
