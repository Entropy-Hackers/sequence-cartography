import fc from 'fast-check';
import { Band, bandHeights, formatPosition, formText, FormTheme, periodPoint, periodPosition, positionOf, themeArcs, wordAt, WorkSpiral, WorkWord, xOf } from './work';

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

describe('the form of a piece', () => {
  const theme = (start: number, end: number, letter: string | null, chapter = 0): FormTheme => ({ start, end, letter, chapter, color: null, shift: 0, sure: 1 });
  const piece = [theme(0, 10, 'A'), theme(10, 20, 'B'), theme(20, 24, null), theme(24, 34, 'A'), theme(40, 50, 'A', 1), theme(50, 60, 'A', 1), theme(60, 70, 'A', 1)];
  it('is written as letters, chapter by chapter', () => {
    expect(formText(piece, 0)).toBe('A B A');
    expect(formText(piece, 1)).toBe('A A A');
  });
  it('joins every appearance to the next, never across chapters', () => {
    expect(themeArcs(piece).map((a) => [a.from, a.to])).toEqual([[5, 29], [45, 55], [55, 65]]);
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
