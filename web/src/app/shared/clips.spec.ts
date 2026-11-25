import vectors from '../../../../spec/fixtures/clips.json';
import { SourceDerivative } from '../core/models';
import { clipsOf, isPending, omTilesOf, percent, usedShare } from './clips';

/* spec/fixtures/clips.json -- core's clips() checks the same file. */
describe('shared vectors (spec/fixtures/clips.json)', () => {
  it.each(vectors.cases)('$name', ({ placements, expect: expected }) => {
    expect(clipsOf(placements.map(({ source, ...p }) => ({ source_id: source, ...p })))).toEqual(expected);
  });
});

describe('omTilesOf', () => {
  const picture = (id: string, start_ms: number, end_ms: number, keyframes = 1, kind: SourceDerivative['kind'] = 'om_tile'): SourceDerivative => ({
    id, kind, url: '', extra: { start_ms, end_ms, keyframes_ms: Array.from({ length: keyframes }, (_, i) => i) },
  });
  const use = (source_start: number, source_end: number, ...cuts: number[]) => ({ source_id: 's', source_start, source_end, cuts });

  it('shows the picture drawn for exactly the range, whatever others there are', () => {
    const tiles = omTilesOf([use(0, 10_000, 4000)], [picture('whole', 0, 10_000, 2), picture('b', 4000, 10_000, 3), picture('stripe', 0, 4000, 1, 'stripe_tile'), picture('a', 0, 4000)]);
    expect(tiles.map((t) => [t.derivativeId, t.startMs, t.endMs, t.columns, t.sceneIndex])).toEqual([['a', 0, 4000, 1, 0], ['b', 4000, 10_000, 3, 1]]);
    expect(tiles.some(isPending)).toBe(false);
  });

  it('holds the place of a clip not drawn yet, as wide as it will be', () => {
    const tiles = omTilesOf([use(0, 40_000, 2000, 26_000)], [picture('a', 0, 2000)]);
    expect(tiles.map(isPending)).toEqual([false, true, true]);
    expect(tiles.map((t) => t.columns)).toEqual([1, 5, 3]);
    expect(new Set(tiles.map((t) => t.derivativeId)).size).toBe(3);
  });

  it('counts positions in the document, not in the film', () => {
    expect(omTilesOf([use(5000, 9000, 6000)], []).map((t) => [t.startMs, t.endMs])).toEqual([[0, 1000], [1000, 4000]]);
  });
});

describe('usedShare and percent', () => {
  it.each([
    [undefined, 100, '0 %'],
    [[], 100, '0 %'],
    [[[0, 100]], 100, '100 %'],
    [[[0, 25], [50, 75]], 100, '50 %'],
    [[[0, 1]], 100_000, '1 %'],
    [[[0, 99_999]], 100_000, '99 %'],
    [[[0, 5]], null, '0 %'],
  ] as [[number, number][] | undefined, number | null, string][])('%j of %s is %s', (ranges, length, text) => expect(percent(usedShare(ranges, length))).toBe(text));
});
