import { CharacterAttributes, TextRun } from '../../core/models';

/** Formatting of parts of a text ("runs"): character ranges [start, end)
 * with their own text attributes. Pure helpers -- the editor keeps runs
 * normalized: sorted, non-overlapping, non-empty, never two neighbours
 * with the same look. */

function sameStyle(a: CharacterAttributes, b: CharacterAttributes): boolean {
  const ka = Object.keys(a).sort();
  const kb = Object.keys(b).sort();
  return ka.length === kb.length && ka.every((k, i) => k === kb[i] && (a as Record<string, unknown>)[k] === (b as Record<string, unknown>)[k]);
}

function cleanStyle(style: CharacterAttributes): CharacterAttributes {
  return Object.fromEntries(Object.entries(style).filter(([, v]) => v !== null && v !== undefined)) as CharacterAttributes;
}

export function normalizeRuns(runs: TextRun[], length: number): TextRun[] {
  const out: TextRun[] = [];
  for (const run of [...runs].sort((a, b) => a.start - b.start)) {
    const start = Math.max(0, run.start, out.length ? out[out.length - 1].end : 0);
    const end = Math.min(length, run.end);
    const style = cleanStyle(run.style);
    if (start >= end || !Object.keys(style).length) {
      continue;
    }
    const last = out[out.length - 1];
    if (last && last.end === start && sameStyle(last.style, style)) {
      last.end = end;
    } else {
      out.push({ start, end, style });
    }
  }
  return out;
}

export function runsEqual(a: TextRun[], b: TextRun[]): boolean {
  return a.length === b.length && a.every((r, i) => r.start === b[i].start && r.end === b[i].end && sameStyle(r.style, b[i].style));
}

/** The runs of text[from, to), shifted to start at 0. */
export function sliceRuns(runs: TextRun[], from: number, to: number): TextRun[] {
  return normalizeRuns(
    runs.map((r) => ({ start: Math.max(r.start, from) - from, end: Math.min(r.end, to) - from, style: r.style })),
    to - from,
  );
}

/** The runs after text[from, to) is cut out. */
export function removeRange(runs: TextRun[], from: number, to: number, newLength: number): TextRun[] {
  const width = to - from;
  const shift = (x: number) => (x <= from ? x : x >= to ? x - width : from);
  return normalizeRuns(runs.map((r) => ({ start: shift(r.start), end: shift(r.end), style: r.style })), newLength);
}

/** Every run, formatted additionally with `patch` over [from, to) -- a
 * key set to null there takes that run's own value away (the paragraph's
 * then shows). */
export function applyRunPatch(runs: TextRun[], from: number, to: number, patch: CharacterAttributes, length: number): TextRun[] {
  const cuts = new Set<number>([from, to]);
  for (const r of runs) {
    cuts.add(r.start);
    cuts.add(r.end);
  }
  const points = [...cuts].filter((x) => x >= 0 && x <= length).sort((a, b) => a - b);
  const pieces: TextRun[] = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const start = points[i];
    const end = points[i + 1];
    const own = runs.find((r) => r.start <= start && end <= r.end)?.style ?? {};
    const style = start >= from && end <= to ? { ...own, ...patch } : own;
    pieces.push({ start, end, style: style as CharacterAttributes });
  }
  return normalizeRuns(pieces, length);
}

/** The run's own attributes at a character position (the character
 * after it; at the very end, the one before). */
export function styleAt(runs: TextRun[], offset: number, length: number): CharacterAttributes {
  const at = offset >= length ? Math.max(0, length - 1) : offset;
  return runs.find((r) => r.start <= at && at < r.end)?.style ?? {};
}

/** Takes the given keys out of every run (the paragraph's value then
 * shows everywhere). */
export function clearRunKeys(runs: TextRun[], keys: string[], length: number): TextRun[] {
  return normalizeRuns(
    runs.map((r) => ({ ...r, style: Object.fromEntries(Object.entries(r.style).filter(([k]) => !keys.includes(k))) as CharacterAttributes })),
    length,
  );
}
