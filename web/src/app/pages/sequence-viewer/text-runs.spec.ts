import fc from 'fast-check';
import vectors from '../../../../../spec/fixtures/runs-utf16.json';
import { CharacterAttributes, TextRun } from '../../core/models';
import { applyRunPatch, clearRunKeys, normalizeRuns, removeRange, runsEqual, sliceRuns, styleAt } from './text-runs';

/* Runs are checked against the simplest model of what they mean: one
 * style per character (UTF-16 code unit). Every operation must do to
 * that per-character list exactly what it says, and leave the runs
 * normalized. */

const STYLES: CharacterAttributes[] = [{}, { bold: true }, { italic: true }, { bold: true, color: '#c2410c' }, { size: 14 }];

/** A canonical, order-independent key for a style (null/undefined values count as absent). */
function key(style: CharacterAttributes): string {
  const entries = Object.entries(style)
    .filter(([, v]) => v !== null && v !== undefined)
    .sort(([a], [b]) => a.localeCompare(b));
  return JSON.stringify(entries);
}

/** The style of every character, from runs. */
function perChar(runs: TextRun[], length: number): string[] {
  const out = Array.from({ length }, () => key({}));
  for (const r of runs) {
    for (let i = r.start; i < r.end; i++) {
      out[i] = key(r.style);
    }
  }
  return out;
}

/** One run per character -- the least normalized input there is. */
function runsFromChars(chars: CharacterAttributes[]): TextRun[] {
  return chars.map((style, i) => ({ start: i, end: i + 1, style }));
}

function expectNormalized(runs: TextRun[], length: number): void {
  for (let i = 0; i < runs.length; i++) {
    const r = runs[i];
    expect(r.start).toBeGreaterThanOrEqual(0);
    expect(r.end).toBeLessThanOrEqual(length);
    expect(r.start).toBeLessThan(r.end);
    expect(Object.keys(r.style).length).toBeGreaterThan(0);
    expect(Object.values(r.style).every((v) => v !== null && v !== undefined)).toBe(true);
    if (i > 0) {
      const prev = runs[i - 1];
      expect(prev.end).toBeLessThanOrEqual(r.start);
      // Touching neighbours with the same look would have been merged.
      if (prev.end === r.start) {
        expect(key(prev.style)).not.toBe(key(r.style));
      }
    }
  }
}

const charsArb = fc.array(fc.constantFrom(...STYLES), { maxLength: 24 });
/** Characters plus a range [from, to) inside them. */
const charsAndRangeArb = charsArb.chain((chars) =>
  fc
    .tuple(fc.nat({ max: chars.length }), fc.nat({ max: chars.length }))
    .map(([a, b]) => ({ chars, from: Math.min(a, b), to: Math.max(a, b) })),
);

describe('normalizeRuns', () => {
  it('keeps every character’s style and comes out normalized', () => {
    fc.assert(
      fc.property(charsArb, (chars) => {
        const runs = normalizeRuns(runsFromChars(chars), chars.length);
        expect(perChar(runs, chars.length)).toEqual(chars.map(key));
        expectNormalized(runs, chars.length);
      }),
    );
  });

  it('is idempotent', () => {
    fc.assert(
      fc.property(charsArb, (chars) => {
        const once = normalizeRuns(runsFromChars(chars), chars.length);
        expect(runsEqual(normalizeRuns(once, chars.length), once)).toBe(true);
      }),
    );
  });

  it('sorts, clips to the text and drops empty or unstyled runs', () => {
    const runs = normalizeRuns(
      [
        { start: 6, end: 20, style: { italic: true } },
        { start: 0, end: 3, style: { bold: true } },
        { start: 3, end: 3, style: { bold: true } },
        { start: 3, end: 5, style: { color: null as unknown as string } },
      ],
      8,
    );
    expect(runs).toEqual([
      { start: 0, end: 3, style: { bold: true } },
      { start: 6, end: 8, style: { italic: true } },
    ]);
  });

  it('merges touching runs with the same look regardless of key order', () => {
    const runs = normalizeRuns(
      [
        { start: 0, end: 2, style: { bold: true, italic: true } },
        { start: 2, end: 4, style: { italic: true, bold: true } },
      ],
      4,
    );
    expect(runs).toEqual([{ start: 0, end: 4, style: { bold: true, italic: true } }]);
  });

  it('lets the earlier run win where runs overlap', () => {
    const runs = normalizeRuns(
      [
        { start: 0, end: 4, style: { bold: true } },
        { start: 2, end: 6, style: { italic: true } },
      ],
      6,
    );
    expect(runs).toEqual([
      { start: 0, end: 4, style: { bold: true } },
      { start: 4, end: 6, style: { italic: true } },
    ]);
  });
});

describe('sliceRuns and removeRange', () => {
  it('sliceRuns gives exactly the characters of [from, to)', () => {
    fc.assert(
      fc.property(charsAndRangeArb, ({ chars, from, to }) => {
        const runs = normalizeRuns(runsFromChars(chars), chars.length);
        const slice = sliceRuns(runs, from, to);
        expect(perChar(slice, to - from)).toEqual(chars.slice(from, to).map(key));
        expectNormalized(slice, to - from);
      }),
    );
  });

  it('removeRange gives exactly the characters outside [from, to)', () => {
    fc.assert(
      fc.property(charsAndRangeArb, ({ chars, from, to }) => {
        const runs = normalizeRuns(runsFromChars(chars), chars.length);
        const rest = [...chars.slice(0, from), ...chars.slice(to)];
        const removed = removeRange(runs, from, to, rest.length);
        expect(perChar(removed, rest.length)).toEqual(rest.map(key));
        expectNormalized(removed, rest.length);
      }),
    );
  });

  it('what is cut out plus what remains is the original (cut and paste back)', () => {
    fc.assert(
      fc.property(charsAndRangeArb, ({ chars, from, to }) => {
        const runs = normalizeRuns(runsFromChars(chars), chars.length);
        const cut = sliceRuns(runs, from, to);
        const restLength = chars.length - (to - from);
        const rest = removeRange(runs, from, to, restLength);
        // Paste back: what remains before the cut point, the cut, what remains after it.
        const before = sliceRuns(rest, 0, from);
        const after = sliceRuns(rest, from, restLength);
        const pasted = normalizeRuns(
          [
            ...before,
            ...cut.map((r) => ({ ...r, start: r.start + from, end: r.end + from })),
            ...after.map((r) => ({ ...r, start: r.start + to, end: r.end + to })),
          ],
          chars.length,
        );
        expect(runsEqual(pasted, runs)).toBe(true);
      }),
    );
  });

  it('counts in UTF-16 code units, like the API (an emoji is two)', () => {
    const text = 'a😀b';
    expect(text.length).toBe(4);
    const runs: TextRun[] = [{ start: 1, end: 3, style: { bold: true } }];
    expect(sliceRuns(runs, 1, 3)).toEqual([{ start: 0, end: 2, style: { bold: true } }]);
    expect(removeRange(runs, 0, 1, 3)).toEqual([{ start: 0, end: 2, style: { bold: true } }]);
    expect(styleAt(runs, text.indexOf('b'), text.length)).toEqual({});
  });
});

describe('applyRunPatch', () => {
  const patchArb = fc.constantFrom<CharacterAttributes>(
    { bold: true },
    { italic: true },
    { color: '#0f766e' },
    { bold: null as unknown as boolean },
    { bold: null as unknown as boolean, italic: true },
  );

  it('formats exactly [from, to) and leaves the rest alone', () => {
    fc.assert(
      fc.property(charsAndRangeArb, patchArb, ({ chars, from, to }, patch) => {
        const runs = normalizeRuns(runsFromChars(chars), chars.length);
        const patched = applyRunPatch(runs, from, to, patch, chars.length);
        const expected = chars.map((style, i) => key(i >= from && i < to ? { ...style, ...patch } : style));
        expect(perChar(patched, chars.length)).toEqual(expected);
        expectNormalized(patched, chars.length);
      }),
    );
  });

  it('a null value takes the run’s own value away', () => {
    const runs: TextRun[] = [{ start: 0, end: 6, style: { bold: true, italic: true } }];
    expect(applyRunPatch(runs, 2, 4, { bold: null as unknown as boolean }, 6)).toEqual([
      { start: 0, end: 2, style: { bold: true, italic: true } },
      { start: 2, end: 4, style: { italic: true } },
      { start: 4, end: 6, style: { bold: true, italic: true } },
    ]);
  });
});

describe('styleAt and clearRunKeys', () => {
  const runs: TextRun[] = [
    { start: 0, end: 2, style: { bold: true } },
    { start: 4, end: 6, style: { italic: true, color: '#be185d' } },
  ];

  it('styleAt reads the character after the offset, at the end the one before', () => {
    expect(styleAt(runs, 0, 6)).toEqual({ bold: true });
    expect(styleAt(runs, 2, 6)).toEqual({});
    expect(styleAt(runs, 6, 6)).toEqual({ italic: true, color: '#be185d' });
    expect(styleAt([], 0, 0)).toEqual({});
  });

  it('clearRunKeys removes the keys and drops runs left unstyled', () => {
    expect(clearRunKeys(runs, ['bold', 'color'], 6)).toEqual([{ start: 4, end: 6, style: { italic: true } }]);
  });

  it('runsEqual compares ranges and looks, not object identity or key order', () => {
    expect(runsEqual(runs, runs.map((r) => ({ ...r, style: { ...r.style } })))).toBe(true);
    expect(runsEqual(runs, [{ start: 0, end: 2, style: { bold: true } }, { start: 4, end: 6, style: { color: '#be185d', italic: true } }])).toBe(true);
    expect(runsEqual(runs, runs.slice(1))).toBe(false);
    expect(runsEqual(runs, [{ ...runs[0], end: 3 }, runs[1]])).toBe(false);
  });
});

/* spec/fixtures/runs-utf16.json -- the API (core normalize_runs) checks
 * the same file, so what the server stores is what the editor computes. */
describe('shared vectors (spec/fixtures/runs-utf16.json)', () => {
  it.each(vectors.cases)('$name', ({ title, runs, expect: expected }) => {
    // toEqual would let `true` and `1` pass for each other: compare as JSON.
    const canonical = (rs: unknown) => JSON.stringify(rs, (_k, v) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => a.localeCompare(b))) : v));
    expect(canonical(normalizeRuns(runs as TextRun[], title.length))).toBe(canonical(expected));
  });
});
