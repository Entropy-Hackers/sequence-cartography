import fc from 'fast-check';
import vectors from '../../../../spec/fixtures/spiral.json';
import { ROLL_GEOMETRY, spiralFraction, spiralPath, spiralPoint } from './spiral';

const { size, turns, innerRadius, maxRadius } = ROLL_GEOMETRY;
const c = size / 2;

describe('spiralPoint', () => {
  it('starts at the top of the centre and ends at the top of the outermost winding', () => {
    const start = spiralPoint(0);
    expect(start.x).toBeCloseTo(c, 9);
    expect(start.y).toBeCloseTo(c - innerRadius, 9);
    const end = spiralPoint(1);
    expect(end.x).toBeCloseTo(c, 9);
    expect(end.y).toBeCloseTo(c - maxRadius, 9);
  });

  it('winds clockwise on screen (y down): a quarter turn in is to the right', () => {
    const p = spiralPoint(1 / (4 * turns));
    expect(p.x).toBeGreaterThan(c);
    expect(p.y).toBeCloseTo(c, 9);
  });

  it('grows its radius linearly from inner to max', () => {
    fc.assert(
      fc.property(fc.double({ min: 0, max: 1, noNaN: true }), (t) => {
        const p = spiralPoint(t);
        expect(Math.hypot(p.x - c, p.y - c)).toBeCloseTo(innerRadius + (maxRadius - innerRadius) * t, 9);
      }),
    );
  });
});

describe('spiralFraction', () => {
  it('finds the position of every point on the track again (t → point → t)', () => {
    fc.assert(
      fc.property(fc.double({ min: 0, max: 1, noNaN: true }), (t) => {
        const p = spiralPoint(t);
        expect(spiralFraction(p.x, p.y)).toBeCloseTo(t, 9);
      }),
    );
  });

  it('also at the start of every winding, where the angle wraps around', () => {
    for (let k = 0; k <= turns; k++) {
      const p = spiralPoint(k / turns);
      expect(spiralFraction(p.x, p.y)).toBeCloseTo(k / turns, 9);
    }
  });

  it('snaps a point between windings to the nearer one', () => {
    const t = 0.5;
    const step = (maxRadius - innerRadius) / turns;
    const p = spiralPoint(t);
    // A little outwards from the track at the top: still this winding.
    expect(spiralFraction(p.x, p.y - step * 0.3)).toBeCloseTo(t, 9);
    // Most of the way to the next winding: that one, one turn later.
    expect(spiralFraction(p.x, p.y - step * 0.7)).toBeCloseTo(t + 1 / turns, 9);
  });

  it('stays within 0..1 for any point, even the centre and the corners', () => {
    fc.assert(
      fc.property(fc.double({ min: 0, max: size, noNaN: true }), fc.double({ min: 0, max: size, noNaN: true }), (x, y) => {
        const t = spiralFraction(x, y);
        expect(t).toBeGreaterThanOrEqual(0);
        expect(t).toBeLessThanOrEqual(1);
      }),
    );
    // The centre has no angle of its own; like icon.py it resolves along
    // the angle to the first winding.
    expect(spiralFraction(c, c)).toBeLessThanOrEqual(1 / turns);
    expect(spiralFraction(size, 0)).toBeLessThanOrEqual(1);
  });
});

describe('spiralPath', () => {
  function points(d: string): { x: number; y: number }[] {
    return [...d.matchAll(/[ML]([-\d.]+) ([-\d.]+)/g)].map((m) => ({ x: Number(m[1]), y: Number(m[2]) }));
  }

  it('runs from the point at t0 to the point at t1', () => {
    const pts = points(spiralPath(0.25, 0.4));
    const a = spiralPoint(0.25);
    const b = spiralPoint(0.4);
    expect(pts[0].x).toBeCloseTo(a.x, 2);
    expect(pts[0].y).toBeCloseTo(a.y, 2);
    expect(pts[pts.length - 1].x).toBeCloseTo(b.x, 2);
    expect(pts[pts.length - 1].y).toBeCloseTo(b.y, 2);
  });

  it('uses about one point per 2 degrees, at least two segments', () => {
    expect(points(spiralPath(0, 1))).toHaveLength((turns * 360) / 2 + 1);
    expect(points(spiralPath(0.5, 0.5))).toHaveLength(3);
  });

  it('clamps to the track and never runs backwards', () => {
    expect(spiralPath(-1, 2)).toBe(spiralPath(0, 1));
    const reversed = points(spiralPath(0.6, 0.3));
    expect(reversed.every((p) => Math.abs(p.x - reversed[0].x) < 0.01 && Math.abs(p.y - reversed[0].y) < 0.01)).toBe(true);
  });
});

/* spec/fixtures/spiral.json -- the Atlas icon (workers/video icon.py)
 * checks the same file, so a position sits at the same place on the
 * icon and on the roll. */
describe('shared vectors (spec/fixtures/spiral.json)', () => {
  const tol = -Math.log10(vectors.tolerance);

  it('use the roll’s geometry', () => {
    expect(vectors.geometry).toEqual(ROLL_GEOMETRY);
  });

  it.each(vectors.points)('point at t=$t', ({ t, x, y }) => {
    const p = spiralPoint(t);
    expect(p.x).toBeCloseTo(x, tol);
    expect(p.y).toBeCloseTo(y, tol);
  });

  it.each(vectors.fractions)('fraction: $name', ({ x, y, t }) => {
    expect(spiralFraction(x, y)).toBeCloseTo(t, tol);
  });
});
