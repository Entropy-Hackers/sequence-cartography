import fc from 'fast-check';
import { Section } from './headings';
import { Band, bandHeights, formatPosition, inkOn, outlineOf, periodPoint, periodPosition, positionOf, rowAt, Work, wordAt, WorkSpiral, WorkWord, xOf } from './work';

const word = (start: number, end: number): WorkWord => ({ start, end, width: 200, breaks: [0, 200], files: {}, paragraph: 0, label: '', info: '', stretch: 1 });

describe('bandHeights', () => {
  const bands: Band[] = [['key', 150], ['glyph', 60], ['strip', 46]].map(([id, height]) => ({ id: id as string, name: '', height: height as number, options: [] }));
  it('divides the height as the bands are high', () => {
    expect(bandHeights(bands, new Set(), 128)).toEqual([75, 30, 23]);
  });
  it('keeps the scale of the others when a band is off', () => {
    expect(bandHeights(bands, new Set(['glyph']), 128)).toEqual([75, 0, 23]);
  });
});

describe('wordAt', () => {
  const words = [word(0, 10), word(10, 12), word(12, 30)];
  it.each([[0, 0], [9.99, 0], [10, 1], [12, 2], [99, 2], [-1, -1]])('%d -> %d', (p, i) => expect(wordAt(words, p)).toBe(i));
  it('is none without words', () => expect(wordAt([], 3)).toBe(-1));
});

describe('xOf and positionOf', () => {
  it('are each other’s inverse inside a word', () => {
    fc.assert(
      fc.property(fc.double({ min: 10, max: 12, noNaN: true }), (p) => {
        expect(positionOf(word(10, 12), xOf(word(10, 12), p))).toBeCloseTo(p, 9);
      }),
    );
  });
  it('stay within the word', () => {
    expect(xOf(word(10, 12), 50)).toBe(200);
    expect(positionOf(word(10, 12), -5)).toBe(10);
  });
});

describe('formatPosition', () => {
  it.each([
    ['s', 725.9, 2894, '12:05'],
    ['s', 13.426, 28, '13,43 s'],
    ['Base', 3306, 16569, 'Base 3.307'],
    ['Base', 16569, 16569, 'Base 16.569'],
    ['Umlauf', 2.256, 64, 'Umlauf 3,25'],
  ])('%s %d', (unit, p, length, text) => expect(formatPosition(unit, p, length)).toBe(text));
});

describe('the spiral with one winding per period', () => {
  const s: WorkSpiral = { id: 'p', label: '', kind: 'period', file: '', turns: 64, inner: 0.14, outer: 0.98 };
  it('finds every position again', () => {
    fc.assert(
      fc.property(fc.double({ min: 0.001, max: 63.999, noNaN: true }), (p) => {
        const at = periodPoint(s, p);
        expect(periodPosition(s, at.x, at.y)).toBeCloseTo(p, 6);
      }),
    );
  });
  it('puts the same phase in the same direction', () => {
    const [a, b] = [periodPoint(s, 3.25), periodPoint(s, 40.25)];
    expect(a.y).toBeCloseTo(0.5, 9);
    expect(b.y).toBeCloseTo(0.5, 9);
    expect(a.x).toBeGreaterThan(b.x);
    expect(b.x).toBeGreaterThan(0.5);
  });
  it('knows nothing in the hole and outside', () => {
    expect(periodPosition(s, 0.5, 0.5)).toBeNull();
    expect(periodPosition(s, 0, 0)).toBeNull();
  });
});

describe('inkOn', () => {
  it.each([['#008300', '#ffffff'], ['#6250d6', '#ffffff'], ['#eda100', '#1c1917'], ['#e3dbcf', '#1c1917']])('%s', (color, ink) => expect(inkOn(color)).toBe(ink));
});

describe('outlineOf', () => {
  const w = (chapters: number) => ({ length: 100, chapters: Array.from({ length: chapters }, (_, i) => ({ title: `K${i}`, start: (i * 100) / chapters, end: ((i + 1) * 100) / chapters })), words: [] }) as unknown as Work;
  const part = (start: number, style: string, level: 1 | 2, chapter: number, index: number): Section => ({ start, end: start + 10, style, title: '', level, color: '#000', chapter, index });
  it('lists chapters with their headings under them', () => {
    const rows = outlineOf(w(2), [part(0, 'Exposition', 1, 0, 0), part(0, 'Thema A', 2, 0, 1), part(60, 'Coda', 1, 1, 2)]);
    expect(rows.map((r) => `${r.depth} ${r.address} ${r.title}`)).toEqual(['0 1 K0', '1 1.1 Exposition', '2 1.1.1 Thema A', '0 2 K1', '1 2.1 Coda']);
  });
  it('lets a piece of one chapter begin with its headings', () => {
    const rows = outlineOf(w(1), [part(0, 'Thema A', 2, 0, 0), part(30, 'Thema B', 2, 0, 1)]);
    expect(rows.map((r) => `${r.depth} ${r.address}`)).toEqual(['0 1', '0 2']);
  });
  it('finds the deepest row a position is in', () => {
    const rows = outlineOf(w(2), [part(0, 'Exposition', 1, 0, 0), part(0, 'Thema A', 2, 0, 1)]);
    expect([rowAt(rows, 5), rowAt(rows, 30), rowAt(rows, 70)]).toEqual([2, 0, 3]);
  });
});
