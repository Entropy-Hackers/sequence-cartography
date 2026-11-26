import { HierarchySection, SourceDerivative, StructureTag } from '../core/models';

/** Geometry of the roll (Kreiskarte): one track wound as a spiral that
 * starts outside at the top, winds clockwise and ends in the middle.
 * Position maps to the way along the track -- r² falls linearly with t,
 * so equal times get equal lengths on every winding. Same mapping as the
 * precomputed picture (workers/video icon.py), so a position sits at the
 * same place on both. Pure functions, no Angular. `t` is the fraction
 * 0..1 along the whole track. */
export interface SpiralGeometry {
  size: number;
  turns: number;
  innerRadius: number;
  outerRadius: number;
  /** The picture's height across the track. */
  band: number;
}

export const ROLL_GEOMETRY: SpiralGeometry = { size: 256, turns: 6, innerRadius: 16, outerRadius: 118, band: 14 };

export interface Point {
  x: number;
  y: number;
}

function radiusAt(t: number, g: SpiralGeometry): number {
  return Math.sqrt(g.outerRadius ** 2 - (g.outerRadius ** 2 - g.innerRadius ** 2) * t);
}

function angleAt(t: number, g: SpiralGeometry): number {
  return (2 * Math.PI * g.turns * (g.outerRadius - radiusAt(t, g))) / (g.outerRadius - g.innerRadius);
}

/** `outwards`: how far off the track's middle line, away from the centre. */
export function spiralPoint(t: number, outwards = 0, g: SpiralGeometry = ROLL_GEOMETRY): Point {
  const c = g.size / 2;
  const r = radiusAt(t, g) + outwards;
  const a = angleAt(t, g);
  return { x: c + r * Math.sin(a), y: c - r * Math.cos(a) };
}

/** What the track covers, its band included: the spiral is a little higher
 * than wide and lies off the middle, so it is shown fitted into a square --
 * then it looks round (the user found it oval, 2026-11-26). */
export function spiralBox(g: SpiralGeometry = ROLL_GEOMETRY): { x: number; y: number; width: number; height: number } {
  let [x0, x1, y0, y1] = [Infinity, -Infinity, Infinity, -Infinity];
  for (let i = 0; i <= 4000; i++) {
    const p = spiralPoint(i / 4000, g.band / 2, g);
    [x0, x1, y0, y1] = [Math.min(x0, p.x), Math.max(x1, p.x), Math.min(y0, p.y), Math.max(y1, p.y)];
  }
  return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
}

/** The track's length in the geometry's units. */
export function spiralLength(g: SpiralGeometry = ROLL_GEOMETRY): number {
  return Math.PI * g.turns * (g.outerRadius + g.innerRadius);
}

/** SVG path data for the track between t0 and t1, as a polyline fine
 * enough to look smooth (about one point per 2 degrees). */
export function spiralPath(t0: number, t1: number, outwards = 0, g: SpiralGeometry = ROLL_GEOMETRY): string {
  const from = Math.max(0, Math.min(1, t0));
  const to = Math.max(from, Math.min(1, t1));
  const degrees = ((angleAt(to, g) - angleAt(from, g)) * 180) / Math.PI;
  const steps = Math.max(2, Math.ceil(degrees / 2 - 1e-9));
  let d = '';
  for (let i = 0; i <= steps; i++) {
    const p = spiralPoint(from + ((to - from) * i) / steps, outwards, g);
    d += `${i === 0 ? 'M' : 'L'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`;
  }
  return d;
}

/** The track position (0..1) of a point: at its angle, the winding whose
 * radius is closest, as icon.py resolves its pixels. */
export function spiralFraction(x: number, y: number, g: SpiralGeometry = ROLL_GEOMETRY): number {
  const dx = x - g.size / 2;
  const dy = y - g.size / 2;
  const fromRadius = (g.outerRadius - Math.hypot(dx, dy)) / (g.outerRadius - g.innerRadius);
  const angle = ((Math.atan2(dx, -dy) + 2 * Math.PI) % (2 * Math.PI)) / (2 * Math.PI);
  const k = Math.max(0, Math.min(g.turns, Math.round(fromRadius * g.turns - angle)));
  const wound = Math.min(1, (angle + k) / g.turns);
  const r = g.outerRadius - (g.outerRadius - g.innerRadius) * wound;
  return (g.outerRadius ** 2 - r ** 2) / (g.outerRadius ** 2 - g.innerRadius ** 2);
}

/** A space cut into the track where a paragraph or a section starts. */
export interface SpiralGap {
  t: number;
  /** Its width along the track, in the geometry's units. */
  width: number;
  /** A line across the track; drawn `width` wide it is the space. */
  d: string;
}

/** Widths of the spaces: by depth for headings -- the coarser the section
 * that starts, the wider -- and narrowest for a plain paragraph. */
const HEADING_GAPS = [13, 9.5, 7, 5.5];
const PARAGRAPH_GAP = 3.4;

/** Where paragraphs start (level 1; level 2 is text between two clips).
 * Several at one position -- empty lines, a heading and its text -- are
 * one start. */
export function paragraphStarts(tags: StructureTag[]): number[] {
  return [...new Set(tags.filter((t) => t.level === 1).map((t) => t.at))].sort((a, b) => a - b);
}

/** Paragraphs and hierarchy as spaces in the track: one per position, as
 * wide as the coarsest thing starting there. None at the very start or
 * end -- there the track begins and ends anyway. However short, what lies
 * between two spaces keeps a tenth of its room. */
export function spiralGaps(sections: HierarchySection[], paragraphs: number[], length: number, g: SpiralGeometry = ROLL_GEOMETRY): SpiralGap[] {
  if (length <= 0) {
    return [];
  }
  const asked = new Map<number, number>();
  const ask = (at: number, width: number) => {
    if (at > 0 && at < length) {
      asked.set(at, Math.max(asked.get(at) ?? 0, width));
    }
  };
  paragraphs.forEach((at) => ask(at, PARAGRAPH_GAP));
  const depths: number[] = [];
  sections.forEach((s, i) => {
    depths[i] = s.parent_index === null ? 0 : depths[s.parent_index] + 1;
    ask(s.start, HEADING_GAPS[Math.min(depths[i], HEADING_GAPS.length - 1)]);
  });

  const starts = [...asked.keys()].sort((a, b) => a - b);
  const units = spiralLength(g) / length;
  const across = g.band / 2 + 1;
  return starts.map((at, i) => {
    const wanted = asked.get(at)!;
    let half = wanted / 2;
    // towards a finer neighbour (or the track's end) it may take more of
    // the room than towards one as coarse or coarser: 0.6 + 0.3 at most
    for (const neighbour of [starts[i - 1] ?? 0, starts[i + 1] ?? length]) {
      const share = (asked.get(neighbour) ?? 0) >= wanted ? 0.3 : 0.6;
      half = Math.min(half, share * Math.abs(neighbour - at) * units);
    }
    const t = at / length;
    const a = spiralPoint(t, -across, g);
    const b = spiralPoint(t, across, g);
    return { t, width: 2 * half, d: `M${a.x.toFixed(2)} ${a.y.toFixed(2)}L${b.x.toFixed(2)} ${b.y.toFixed(2)}` };
  });
}

/** The geometry a spiral picture was rendered with, if it says so. */
function geometryOf(d: SourceDerivative): SpiralGeometry | null {
  const g = d.extra['geometry'] as Partial<SpiralGeometry> | undefined;
  const keys = Object.keys(ROLL_GEOMETRY) as (keyof SpiralGeometry)[];
  return g && keys.every((k) => typeof g[k] === 'number' && Number.isFinite(g[k])) && g.turns! > 0 && g.outerRadius! > g.innerRadius! ? (Object.fromEntries(keys.map((k) => [k, g[k]])) as unknown as SpiralGeometry) : null;
}

/** The source's precomputed spiral picture, and the geometry to draw over
 * it: preferably the one by its length (same radius, windings by length;
 * decided 2026-11-26), else the one of six windings; older icons wind the
 * other way and are left out. */
export function spiralPicture(derivatives: SourceDerivative[]): { id: string; geometry: SpiralGeometry } | null {
  const icons = derivatives.filter((d) => d.kind === 'icon');
  const byLength = icons.find((d) => (d.extra['geometry'] as { by_length?: boolean } | undefined)?.by_length && geometryOf(d));
  const plain = icons.find((d) => {
    const g = geometryOf(d);
    return g && (Object.keys(ROLL_GEOMETRY) as (keyof SpiralGeometry)[]).every((k) => g[k] === ROLL_GEOMETRY[k]);
  });
  const chosen = byLength ?? plain;
  return chosen ? { id: chosen.id, geometry: geometryOf(chosen)! } : null;
}

/** The id of that picture (spiralPicture). */
export function spiralPictureId(derivatives: SourceDerivative[]): string | null {
  return spiralPicture(derivatives)?.id ?? null;
}
