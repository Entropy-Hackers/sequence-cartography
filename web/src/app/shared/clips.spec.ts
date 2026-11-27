import vectors from '../../../../spec/fixtures/clips.json';
import { SourceDerivative } from '../core/models';
import { clipsOf, frameStep, isPending, omTilesOf, percent, pieceAt, piecesOf, usedShare, variantKey, variantPictures } from './clips';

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
    expect(tiles.map((t) => [t.derivativeId, t.startMs, t.endMs, t.breaks.length - 1, t.sceneIndex])).toEqual([['a', 0, 4000, 1, 0], ['b', 4000, 10_000, 3, 1]]);
    expect(tiles.some(isPending)).toBe(false);
  });

  it('holds the place of a clip not drawn yet, as wide as it will be', () => {
    const tiles = omTilesOf([use(0, 40_000, 2000, 26_000)], [picture('a', 0, 2000)]);
    expect(tiles.map(isPending)).toEqual([false, true, true]);
    expect(tiles.map((t) => t.breaks)).toEqual([[0, 500], [0, 500, 1000, 1500, 2000, 2500], [0, 500, 1000, 1500]]);
    expect(new Set(tiles.map((t) => t.derivativeId)).size).toBe(3);
  });

  it('divides a picture where it says it may', () => {
    const bars = { ...picture('m', 0, 8000), extra: { start_ms: 0, end_ms: 8000, breaks: [0, 120, 410, 600] } };
    const odd = { ...picture('o', 8000, 9000), extra: { start_ms: 8000, end_ms: 9000, breaks: [0, 30, 20], keyframes_ms: [1, 2] } };
    expect(omTilesOf([use(0, 9000, 8000)], [bars, odd]).map((t) => t.breaks)).toEqual([[0, 120, 410, 600], [0, 500, 1000]]);
  });

  it('takes each clip\'s picture from its own raw sequence', () => {
    const p = (id: string) => ({ id, kind: 'om_tile' as const, url: '', extra: { start_ms: 0, end_ms: 10 } });
    const tiles = omTilesOf([{ source_id: 'a', source_start: 0, source_end: 10 }, { source_id: 'b', source_start: 0, source_end: 10 }], new Map([['a', [p('fromA')]], ['b', [p('fromB')]]]));
    expect(tiles.map((t) => [t.derivativeId, t.sourceId, t.startMs])).toEqual([['fromA', 'a', 0], ['fromB', 'b', 10]]);
  });

  it('tells apart the same range shown twice: one picture, two clips', () => {
    const tiles = omTilesOf([use(0, 4000), use(0, 4000), use(0, 4000)], [picture('a', 0, 4000)]);
    expect(tiles.map((t) => [t.derivativeId, t.key])).toEqual([['a', 'a'], ['a', 'a#2'], ['a', 'a#3']]);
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

describe('pieces of a picture', () => {
  it('are its stretches between breaks, as fractions', () => {
    expect(piecesOf([0, 100, 400])).toEqual([{ index: 0, from: 0, to: 0.25 }, { index: 1, from: 0.25, to: 1 }]);
    expect(piecesOf([7])).toEqual([{ index: 0, from: 0, to: 1 }]);
  });
  it('find the piece a place is in, and how far into it', () => {
    const pieces = piecesOf([0, 100, 400]);
    expect([0, 0.1, 0.25, 0.625, 1].map((f) => pieceAt(pieces, f))).toEqual([
      { index: 0, within: 0 }, { index: 0, within: 0.4 }, { index: 1, within: 0 }, { index: 1, within: 0.5 }, { index: 1, within: 1 },
    ]);
  });
});

describe('variants', () => {
  const attributes = [
    { id: 'noten', options: [['noten', 'N'], ['stimmen', 'S']] as [string, string][] },
    { id: 'harmonie', options: [['kreis', 'K'], ['uhr', 'U']] as [string, string][] },
    { id: 'einzig', options: [['a', 'A']] as [string, string][] },
  ];
  it('name only the choices that differ from the first option, in order', () => {
    expect(variantKey(undefined, attributes)).toBe('');
    expect(variantKey({ noten: 'noten' }, attributes)).toBe('');
    expect(variantKey({ harmonie: 'uhr', noten: 'stimmen' }, attributes)).toBe('noten=stimmen;harmonie=uhr');
    expect(variantKey({ noten: 'unbekannt', einzig: 'a' }, attributes)).toBe('');
  });
  it('keep their pictures apart from the clip\'s own', () => {
    const d = (id: string, extra: Record<string, unknown>) => ({ id, kind: 'om_tile' as const, url: '', extra: { start_ms: 0, end_ms: 10, ...extra } });
    const all = [d('own', {}), d('v', { variant: 'noten=stimmen' })];
    expect([...variantPictures(all).entries()].map(([k, p]) => [k, p.id])).toEqual([['0-10|noten=stimmen', 'v']]);
    expect(omTilesOf([{ source_id: 's', source_start: 0, source_end: 10 }], all)[0].derivativeId).toBe('own');
  });
});

describe('frameStep', () => {
  it('goes one frame on or back, landing inside it', () => {
    expect([frameStep(0, 25, 1), frameStep(40, 25, 1), frameStep(79, 25, 1), frameStep(80, 25, -1)]).toEqual([40, 80, 80, 40]);
    // 24 frames a second: frames begin at 41.67, 83.33, 125 ms
    expect([frameStep(0, 24, 1), frameStep(42, 24, 1), frameStep(84, 24, 1), frameStep(125, 24, -1), frameStep(30, 24, -1)]).toEqual([42, 84, 125, 84, 0]);
    // NTSC: 29.97
    expect(frameStep(frameStep(0, 30000 / 1001, 1), 30000 / 1001, 1)).toBe(67);
  });
});
