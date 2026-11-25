import { HierarchySection } from '../../core/models';

/** A sequence of other data than film, as tools/werkstatt/export.py writes
 * it. Positions run from 0 to `length` in the sequence's own unit. */
export interface Work {
  id: string;
  /** When it was computed. */
  version: number;
  title: string;
  short: string;
  subtitle: string;
  unit: string;
  length: number;
  /** Word height it is first shown at, in px. */
  height: number;
  /** The bands of every word, from top to bottom. */
  bands: Band[];
  chapters: { title: string; start: number; end: number }[];
  paragraphs: WorkParagraph[];
  words: WorkWord[];
  spirals: WorkSpiral[];
  audio: { file: string; start: number; end: number }[];
  legend: [string, string][];
  key: [string, string][];
  /** Music: what the whole piece is made of. */
  form?: Form;
}

export interface Band {
  id: string;
  name: string;
  height: number;
  /** Different pictures to choose from. */
  options: { id: string; label: string }[];
}

export interface WorkParagraph {
  start: number;
  label: string;
  /** Music: the theme it is. */
  letter?: string | null;
  color?: string | null;
  chapter?: number;
}

export interface Form {
  themes: FormTheme[];
  leading: { start: number; end: number; name: string; sure: number; solo: boolean; chapter: number }[];
  /** 0..1, evenly over the whole piece. */
  loudness: number[];
  lanes: { name: string; values: number[] }[];
}

export interface FormTheme {
  start: number;
  end: number;
  letter: string | null;
  color: string | null;
  chapter: number;
  /** Semitones above its first appearance. */
  shift: number;
  sure: number;
}

export interface WorkWord {
  start: number;
  end: number;
  width: number;
  /** x of every place a line may divide the word, 0 and the width included. */
  breaks: number[];
  /** Picture per band and option, "key-melodie". */
  files: Record<string, string>;
  paragraph: number;
  label: string;
  info: string;
  /** How much of its picture's width it takes up unless stretched by hand. */
  stretch: number;
}

export interface WorkSpiral {
  id: string;
  label: string;
  kind: 'equal' | 'period' | 'plain';
  file: string;
  /** Without spaces for paragraphs and chapters. */
  bare?: boolean;
  turns?: number;
  inner?: number;
  outer?: number;
}

/** Heights of the bands as shown. The word keeps its scale when a band is
 * switched off; it gets lower. */
export function bandHeights(bands: readonly Band[], hidden: ReadonlySet<string>, height: number): number[] {
  const scale = height / bands.reduce((sum, b) => sum + b.height, 0);
  return bands.map((b) => (hidden.has(b.id) ? 0 : b.height * scale));
}

/** Arcs from every appearance of a theme to its next one, within a chapter
 * (after Wattenberg's "Shape of Song"). */
export function themeArcs(themes: readonly FormTheme[]): { from: number; to: number; theme: FormTheme }[] {
  const last = new Map<string, FormTheme>();
  const arcs: { from: number; to: number; theme: FormTheme }[] = [];
  for (const theme of themes) {
    if (!theme.letter) {
      continue;
    }
    const key = `${theme.chapter}${theme.letter}`;
    const before = last.get(key);
    if (before) {
      arcs.push({ from: (before.start + before.end) / 2, to: (theme.start + theme.end) / 2, theme });
    }
    last.set(key, theme);
  }
  return arcs;
}

/** "A A B C A" per chapter; what never comes back is left out. */
export function formText(themes: readonly FormTheme[], chapter: number): string {
  return themes
    .filter((t) => t.chapter === chapter && t.letter)
    .map((t) => t.letter)
    .join(' ');
}

/** The word at a position: the last one that starts at or before it. */
export function wordAt(words: readonly WorkWord[], position: number): number {
  let lo = 0;
  let hi = words.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].start <= position) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  return lo - 1;
}

/** x in the word's picture for a position, and back. */
export function xOf(word: WorkWord, position: number): number {
  const t = word.end > word.start ? (position - word.start) / (word.end - word.start) : 0;
  return Math.min(1, Math.max(0, t)) * word.width;
}

export function positionOf(word: WorkWord, x: number): number {
  return word.start + Math.min(1, Math.max(0, x / word.width)) * (word.end - word.start);
}

/** "12:05", "Base 3.307", "Umlauf 3,25". */
export function formatPosition(unit: string, position: number, length: number): string {
  if (unit === 's') {
    if (length < 60) {
      return `${position.toLocaleString('de', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} s`;
    }
    const s = Math.floor(position);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }
  if (unit === 'Umlauf') {
    return `Umlauf ${(Math.floor(position * 100) / 100 + 1).toLocaleString('de', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  return `${unit} ${Math.min(length, Math.floor(position) + 1).toLocaleString('de')}`;
}

export function sectionsOf(work: Work): HierarchySection[] {
  return work.chapters.map((c, i) => ({ tag_id: `c${i}`, level: 1, level_name: null, address: String(i + 1), title: c.title, start: c.start, end: c.end, parent_index: null }));
}

/** Where a position lies on the spiral with one winding per period, as
 * fractions of the picture's side. Starts at the top, runs clockwise and
 * inwards, like the app's own. */
export function periodPoint(s: WorkSpiral, position: number): { x: number; y: number } {
  const pitch = ((s.outer ?? 1) - (s.inner ?? 0)) / (s.turns ?? 1);
  const r = ((s.outer ?? 1) - (position + 0.5) * pitch) / 2;
  const a = 2 * Math.PI * position;
  return { x: 0.5 + r * Math.sin(a), y: 0.5 - r * Math.cos(a) };
}

/** The position under a point of that spiral, or null off the track. */
export function periodPosition(s: WorkSpiral, x: number, y: number): number | null {
  const pitch = ((s.outer ?? 1) - (s.inner ?? 0)) / (s.turns ?? 1);
  const dx = x - 0.5;
  const dy = y - 0.5;
  const turn = Math.atan2(dx, -dy) / (2 * Math.PI);
  const angle = turn - Math.floor(turn);
  const k = Math.floor(((s.outer ?? 1) - 2 * Math.hypot(dx, dy)) / pitch - angle);
  return k >= 0 && k < (s.turns ?? 1) ? k + angle : null;
}
