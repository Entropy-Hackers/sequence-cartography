import { Work } from './work';

/* The form of a piece, as headings: each stands at a bar line and has a
 * style, like the headings of a document. What a heading heads goes on to
 * the next one of its level or above, or to the end of its chapter. All
 * functions return a new list, in order. */

export interface Heading {
  start: number;
  style: string;
  title: string;
}

export interface HeadingStyle {
  name: string;
  /** 1 = a large part (exposition, reprise), 2 = what it consists of. */
  level: 1 | 2;
  color: string;
}

/** A heading with what it heads. */
export interface Section extends Heading {
  end: number;
  level: 1 | 2;
  color: string;
  chapter: number;
  /** Its place in the list of headings. */
  index: number;
}

const EPS = 0.03;

/** Themes are told apart by everyone, in this fixed order, always with
 * their name beside them; whatever is no theme stays quiet. */
const THEME_COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
const LARGE = '#cfc5b6';
const QUIET = '#e3dbcf';

// api/src/seqcarto_api/blueprints/workshop.py has the same list
export const STYLES: readonly HeadingStyle[] = [
  ...['Exposition', 'Durchführung', 'Reprise', 'Trio', 'Coda'].map((name): HeadingStyle => ({ name, level: 1, color: LARGE })),
  { name: 'Einleitung', level: 2, color: QUIET },
  ...THEME_COLORS.map((color, i): HeadingStyle => ({ name: `Thema ${String.fromCharCode(65 + i)}`, level: 2, color })),
  { name: 'Überleitung', level: 2, color: QUIET },
  { name: 'Ritornell', level: 2, color: '#a8c6ee' },
  { name: 'Episode', level: 2, color: QUIET },
  { name: 'Variation', level: 2, color: '#f3c8b3' },
  { name: 'Zwischenspiel', level: 2, color: QUIET },
  { name: 'Schlussgruppe', level: 2, color: QUIET },
];

const BY_NAME = new Map(STYLES.map((s) => [s.name, s]));

export function styleOf(name: string): HeadingStyle {
  return BY_NAME.get(name) ?? { name, level: 2, color: QUIET };
}

/** "Thema A: das Flussthema" */
export function headingText(h: Heading): string {
  return h.title ? `${h.style}: ${h.title}` : h.style;
}

function sorted(headings: readonly Heading[]): Heading[] {
  return [...headings].sort((a, b) => a.start - b.start || styleOf(a.style).level - styleOf(b.style).level);
}

function chapterAt(work: Work, at: number): number {
  for (let i = work.chapters.length - 1; i > 0; i--) {
    if (work.chapters[i].start <= at + EPS) {
      return i;
    }
  }
  return 0;
}

/** Only what the work can have, in order. */
export function fitting(headings: readonly Heading[], work: Work): Heading[] {
  return sorted(headings.filter((h) => h.start > -EPS && h.start < work.length - EPS).map((h) => ({ start: h.start, style: h.style, title: h.title })));
}

export function sectionsFrom(headings: readonly Heading[], work: Work): Section[] {
  return headings.map((h, index) => {
    const { level, color } = styleOf(h.style);
    const chapter = chapterAt(work, h.start);
    const next = headings.slice(index + 1).find((n) => styleOf(n.style).level <= level && n.start > h.start + EPS);
    return { ...h, end: Math.min(next?.start ?? Infinity, work.chapters[chapter]?.end ?? work.length), level, color, chapter, index };
  });
}

/** The deepest section a position lies in, or null before the first. */
export function sectionAt(sections: readonly Section[], at: number): Section | null {
  const inside = sections.filter((s) => at >= s.start - EPS && at < s.end - EPS);
  return inside.reduce<Section | null>((best, s) => (!best || s.level >= best.level ? s : best), null);
}

/** Bar lines per chapter, its start and end included: the places a heading
 * may stand. */
export function barLines(work: Work): number[][] {
  return work.chapters.map((chapter) => {
    const lines: number[] = [];
    for (const word of work.words) {
      if (word.start < chapter.start - EPS || word.start >= chapter.end - EPS) {
        continue;
      }
      for (const x of word.breaks) {
        const at = word.start + (x / word.width) * (word.end - word.start);
        if (!lines.length || at > lines[lines.length - 1] + EPS) {
          lines.push(at);
        }
      }
    }
    if (lines.length) {
      lines[0] = chapter.start;
      lines[lines.length - 1] = chapter.end;
    }
    return lines;
  });
}

export function linesAt(lines: readonly (readonly number[])[], work: Work, at: number): readonly number[] {
  return lines[chapterAt(work, at)] ?? [];
}

export function nearest(lines: readonly number[], at: number): number {
  return lines.reduce((best, x) => (Math.abs(x - at) < Math.abs(best - at) ? x : best), lines[0]);
}

/** The bar a position lies in: [its start, its end]. */
export function barAt(lines: readonly number[], at: number): [number, number] {
  let i = 0;
  while (i < lines.length - 2 && lines[i + 1] <= at + EPS) {
    i++;
  }
  return [lines[i], lines[i + 1]];
}

/** A heading of this style at a bar line; it takes the place of one of the
 * same level there, whose title it keeps. */
export function setHeading(headings: readonly Heading[], at: number, style: string): Heading[] {
  const level = styleOf(style).level;
  const there = headings.find((h) => Math.abs(h.start - at) <= EPS && styleOf(h.style).level === level);
  return sorted([...headings.filter((h) => h !== there), { start: there?.start ?? at, style, title: there?.title ?? '' }]);
}

export function removeHeading(headings: readonly Heading[], index: number): Heading[] {
  return headings.filter((_, i) => i !== index);
}

export function renameHeading(headings: readonly Heading[], index: number, title: string): Heading[] {
  return headings.map((h, i) => (i === index ? { ...h, title: title.trim() } : h));
}

/** The bar lines a heading may move to: between its neighbours of the same
 * level, within its chapter. */
export function moveRange(headings: readonly Heading[], index: number, lines: readonly number[]): number[] {
  const level = styleOf(headings[index].style).level;
  const same = headings.filter((h) => styleOf(h.style).level === level);
  const i = same.indexOf(headings[index]);
  const from = same[i - 1]?.start ?? -Infinity;
  const to = same[i + 1]?.start ?? Infinity;
  return lines.slice(0, -1).filter((x) => x > from + EPS && x < to - EPS);
}

/** Moves a heading, and says where it now is in the list. */
export function moveHeading(headings: readonly Heading[], index: number, to: number, lines: readonly number[]): { headings: Heading[]; index: number } {
  const range = moveRange(headings, index, lines);
  if (!range.length) {
    return { headings: [...headings], index };
  }
  const moved = { ...headings[index], start: nearest(range, to) };
  const out = sorted(headings.map((h, i) => (i === index ? moved : h)));
  return { headings: out, index: out.indexOf(moved) };
}

/** A bar earlier (-1) or later (+1). */
export function nudgeHeading(headings: readonly Heading[], index: number, bars: number, lines: readonly number[]): { headings: Heading[]; index: number } {
  const range = moveRange(headings, index, lines);
  const now = range.findIndex((x) => Math.abs(x - headings[index].start) <= EPS);
  const next = range[now + bars];
  return now < 0 || next === undefined ? { headings: [...headings], index } : moveHeading(headings, index, next, lines);
}

/** "Einleitung · Thema A · Thema B": what a chapter is made of. */
export function formText(sections: readonly Section[], chapter: number): string {
  const names = sections.filter((s) => s.chapter === chapter).map((s) => s.style.replace(/^Thema /, ''));
  return names.length > 1 ? names.join(' · ') : '';
}

export function sameHeadings(a: readonly Heading[], b: readonly Heading[]): boolean {
  return a.length === b.length && a.every((h, i) => h.start === b[i].start && h.style === b[i].style && h.title === b[i].title);
}
