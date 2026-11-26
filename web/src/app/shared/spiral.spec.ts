import fc from 'fast-check';
import vectors from '../../../../spec/fixtures/spiral.json';
import { HierarchySection, SourceDerivative, StructureTag } from '../core/models';
import { paragraphStarts, ROLL_GEOMETRY, spiralBox, spiralFraction, spiralPicture, spiralGaps, spiralLength, spiralPath, spiralPictureId, spiralPoint } from './spiral';

const { size, turns, innerRadius, outerRadius, band } = ROLL_GEOMETRY;
const c = size / 2;
const fraction = fc.double({ min: 0, max: 1, noNaN: true });

function points(d: string): { x: number; y: number }[] {
  return [...d.matchAll(/[ML]([-\d.]+) ([-\d.]+)/g)].map((m) => ({ x: Number(m[1]), y: Number(m[2]) }));
}

function pathLength(d: string): number {
  const pts = points(d);
  return pts.slice(1).reduce((sum, p, i) => sum + Math.hypot(p.x - pts[i].x, p.y - pts[i].y), 0);
}

describe('spiralPoint', () => {
  it('starts outside at the top and ends in the middle', () => {
    expect(spiralPoint(0).x).toBeCloseTo(c, 9);
    expect(spiralPoint(0).y).toBeCloseTo(c - outerRadius, 9);
    expect(spiralPoint(1).x).toBeCloseTo(c, 9);
    expect(spiralPoint(1).y).toBeCloseTo(c - innerRadius, 9);
  });

  it('winds clockwise on screen and inwards all the way', () => {
    expect(spiralPoint(0.01).x).toBeGreaterThan(c);
    fc.assert(
      fc.property(fraction, fraction, (a, b) => {
        fc.pre(Math.abs(a - b) > 1e-6);
        const r = (t: number) => Math.hypot(spiralPoint(t).x - c, spiralPoint(t).y - c);
        expect(r(Math.min(a, b))).toBeGreaterThan(r(Math.max(a, b)));
      }),
    );
  });

  it('gives equal times equal lengths of track, outside and in the middle', () => {
    const tenth = spiralLength() / 10;
    for (let i = 0; i < 10; i++) {
      const length = pathLength(spiralPath(i / 10, (i + 1) / 10));
      expect(Math.abs(length - tenth) / tenth).toBeLessThan(0.02);
    }
  });

  it('keeps the picture on the canvas and its windings apart', () => {
    expect(outerRadius + band / 2).toBeLessThanOrEqual(c);
    expect((outerRadius - innerRadius) / turns).toBeGreaterThan(band);
  });
});

describe('spiralFraction', () => {
  it('finds the position of every point on the track again, also off its middle line', () => {
    fc.assert(
      // off the two ends: there is no winding beyond them to belong to
      fc.property(fc.double({ min: 0.001, max: 0.999, noNaN: true }), fc.double({ min: -band / 2, max: band / 2, noNaN: true }), (t, outwards) => {
        const p = spiralPoint(t, outwards);
        expect(spiralFraction(p.x, p.y)).toBeCloseTo(t, 6);
      }),
    );
  });

  it('stays within 0..1 for any point', () => {
    fc.assert(
      fc.property(fc.double({ min: 0, max: size, noNaN: true }), fc.double({ min: 0, max: size, noNaN: true }), (x, y) => {
        const t = spiralFraction(x, y);
        expect(t).toBeGreaterThanOrEqual(0);
        expect(t).toBeLessThanOrEqual(1);
      }),
    );
  });
});

describe('spiralPath', () => {
  it('runs from the point at t0 to the point at t1', () => {
    const pts = points(spiralPath(0.25, 0.4));
    expect(pts[0].x).toBeCloseTo(spiralPoint(0.25).x, 2);
    expect(pts[pts.length - 1].y).toBeCloseTo(spiralPoint(0.4).y, 2);
  });

  it('clamps to the track and never runs backwards', () => {
    expect(spiralPath(-1, 2)).toBe(spiralPath(0, 1));
    expect(pathLength(spiralPath(0.6, 0.3))).toBeLessThan(0.01);
  });
});

describe('spiralGaps', () => {
  const section = (level: number, start: number, end: number, parent_index: number | null): HierarchySection => ({
    tag_id: `${level}-${start}`, level, level_name: null, address: '', title: '', start, end, parent_index,
  });

  it('is wider the coarser the section that starts, whatever its level number; narrowest for a paragraph', () => {
    // H2 as the coarsest, H4 under it: depth counts
    const gaps = spiralGaps([section(2, 0, 500, null), section(4, 250, 500, 0), section(2, 500, 1000, null)], [0, 250, 500, 750], 1000);
    expect(gaps.map((g) => g.t)).toEqual([0.25, 0.5, 0.75]);
    const [fine, coarse, paragraph] = gaps.map((g) => g.width);
    expect(coarse).toBeGreaterThan(fine);
    expect(fine).toBeGreaterThan(paragraph);
    expect(paragraph).toBeGreaterThan(0);
  });

  it('shows paragraphs without any heading', () => {
    expect(spiralGaps([], [0, 300, 700, 1000], 1000).map((g) => g.t)).toEqual([0.3, 0.7]);
  });

  it('is one space where a paragraph and several levels start, the coarsest one’s', () => {
    const all = spiralGaps([section(1, 0, 500, null), section(1, 500, 1000, null), section(2, 500, 1000, 1)], [500], 1000);
    expect(all).toEqual(spiralGaps([section(1, 0, 500, null), section(1, 500, 1000, null)], [], 1000));
    expect(all).toHaveLength(1);
  });

  it('cuts nothing at the very start or end, and nothing without a length', () => {
    expect(spiralGaps([section(1, 0, 1000, null), section(1, 1000, 1000, null)], [0, 1000], 1000)).toEqual([]);
    expect(spiralGaps([section(1, 5, 5, null)], [5], 0)).toEqual([]);
  });

  it('leaves at least a tenth of everything between two spaces, however dense', () => {
    const at = fc.uniqueArray(fc.integer({ min: 0, max: 1000 }), { maxLength: 60 });
    fc.assert(
      fc.property(at, at, at, (chapters, scenes, paragraphs) => {
        const sections = [...chapters.map((x) => section(1, x, 1000, null)), ...scenes.map((x) => section(2, x, 1000, chapters.length ? 0 : null))];
        const gaps = spiralGaps(sections, paragraphs, 1000);
        const edges = [{ t: 0, width: 0 }, ...gaps, { t: 1, width: 0 }];
        edges.slice(1).forEach((gap, i) => {
          const room = (gap.t - edges[i].t) * spiralLength();
          expect(room - gap.width / 2 - edges[i].width / 2).toBeGreaterThanOrEqual(room * 0.1 - 1e-9);
        });
      }),
    );
  });

  it('keeps a chapter’s space wider than that of a paragraph right beside it', () => {
    const gaps = spiralGaps([section(1, 0, 500, null), section(1, 500, 1000, null)], [502], 1000);
    expect(gaps[0].width).toBeGreaterThan(gaps[1].width);
  });

  it('lies across the whole band at its place on the track', () => {
    const [gap] = spiralGaps([], [300], 1000);
    const [a, b] = points(gap.d);
    const p = spiralPoint(0.3);
    expect((a.x + b.x) / 2).toBeCloseTo(p.x, 1);
    expect((a.y + b.y) / 2).toBeCloseTo(p.y, 1);
    expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(band);
  });
});

describe('paragraphStarts', () => {
  it('is every position a paragraph starts at, once; text between clips is none', () => {
    const tag = (at: number, level: number, ordinal = 0) => ({ at, level, ordinal }) as StructureTag;
    expect(paragraphStarts([tag(500, 1), tag(0, 1), tag(0, 1, 1), tag(0, 1, 2), tag(300, 2), tag(500, 1, 1)])).toEqual([0, 500]);
  });
});

describe('spiralPictureId', () => {
  const icon = (id: string, extra: Record<string, unknown>): SourceDerivative => ({ id, kind: 'icon', url: '', extra });

  it('takes only a picture rendered with this geometry, never an older icon', () => {
    expect(spiralPictureId([icon('old', {}), icon('new', { geometry: { ...ROLL_GEOMETRY } })])).toBe('new');
    expect(spiralPictureId([icon('old', {}), icon('other', { geometry: { ...ROLL_GEOMETRY, turns: 8 } })])).toBeNull();
    expect(spiralPictureId([{ ...icon('om', { geometry: { ...ROLL_GEOMETRY } }), kind: 'om_tile' }])).toBeNull();
  });
});

/* spec/fixtures/spiral.json -- the precomputed picture (workers/video
 * icon.py) checks the same file, so a position sits at the same place on
 * the picture and on the overlay. */
describe('shared vectors (spec/fixtures/spiral.json)', () => {
  const tol = -Math.log10(vectors.tolerance);

  it('use the roll’s geometry', () => {
    expect(vectors.geometry).toEqual(ROLL_GEOMETRY);
  });

  it.each(vectors.points)('point at t=$t', ({ t, x, y }) => {
    expect(spiralPoint(t).x).toBeCloseTo(x, tol);
    expect(spiralPoint(t).y).toBeCloseTo(y, tol);
  });

  it.each(vectors.fractions)('fraction: $name', ({ x, y, t }) => {
    expect(spiralFraction(x, y)).toBeCloseTo(t, tol);
  });
});

describe('spiralBox', () => {
  it('holds the whole track and nothing much besides', () => {
    const box = spiralBox();
    for (let i = 0; i <= 200; i++) {
      for (const out of [-7, 7]) {
        const p = spiralPoint(i / 200, out);
        expect(p.x).toBeGreaterThanOrEqual(box.x - 1e-6);
        expect(p.x).toBeLessThanOrEqual(box.x + box.width + 1e-6);
        expect(p.y).toBeGreaterThanOrEqual(box.y - 1e-6);
        expect(p.y).toBeLessThanOrEqual(box.y + box.height + 1e-6);
      }
    }
    expect(box.y).toBeCloseTo(3, 1); // the start, at the top
    expect(box.height / box.width).toBeGreaterThan(1.02); // why it is fitted
  });
});

describe('spiralPicture', () => {
  const icon = (id: string, geometry: unknown) => ({ id, kind: 'icon' as const, url: '', extra: { geometry } });
  const byLength = { ...ROLL_GEOMETRY, turns: 0.5, innerRadius: 109.5, by_length: true };
  it('prefers the spiral by length, with its geometry', () => {
    expect(spiralPicture([icon('six', ROLL_GEOMETRY), icon('len', byLength)])).toEqual({ id: 'len', geometry: { ...ROLL_GEOMETRY, turns: 0.5, innerRadius: 109.5 } });
  });
  it('takes the six windings otherwise, and never an older or broken geometry', () => {
    expect(spiralPicture([icon('old', { ...ROLL_GEOMETRY, turns: 5 }), icon('six', ROLL_GEOMETRY)])?.id).toBe('six');
    expect(spiralPicture([icon('old', { ...ROLL_GEOMETRY, turns: 5 })])).toBeNull();
    expect(spiralPicture([icon('bad', { ...byLength, turns: 0 })])).toBeNull();
  });
  it('maps clicks back in its own geometry', () => {
    const g = { ...ROLL_GEOMETRY, turns: 9.4, band: 14 * 6 / 9.4 };
    for (const t of [0.1, 0.5, 0.93]) {
      const p = spiralPoint(t, 0, g);
      expect(spiralFraction(p.x, p.y, g)).toBeCloseTo(t, 6);
    }
  });
});
