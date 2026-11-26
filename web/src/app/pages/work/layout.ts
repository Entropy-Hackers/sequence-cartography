import { Section } from './headings';
import { Work, WorkWord } from './work';

/* How a work is set: paragraphs of words of columns. A heading begins a
 * new paragraph, also inside a word. */

export interface Column {
  /** Its place in the word's picture. */
  x: number;
  width: number;
}

export interface ShownWord {
  /** A word divided by a heading shows as two. */
  key: string;
  index: number;
  word: WorkWord;
  columns: Column[];
}

export interface ShownParagraph {
  key: string;
  /** The chapter that begins here. */
  chapter: number | null;
  headings: Section[];
  label: string;
  words: ShownWord[];
}

/** Running text: how long a paragraph becomes before it ends, s. */
const RUNNING = 50;
const EPS = 0.03;

export function columnsOf(word: WorkWord): Column[] {
  return word.breaks.slice(0, -1).map((x, i) => ({ x, width: word.breaks[i + 1] - x }));
}

export function timeOf(word: WorkWord, x: number): number {
  return word.start + (x / word.width) * (word.end - word.start);
}

/** `sections`: music, with its headings; null: as the work brings it. */
export function paragraphsOf(work: Work, sections: readonly Section[] | null): ShownParagraph[] {
  return sections ? byHeadings(work, sections) : asBrought(work);
}

function asBrought(work: Work): ShownParagraph[] {
  const starts = new Map(work.chapters.map((c, i) => [c.start, i]));
  const out: ShownParagraph[] = work.paragraphs.map((p, i) => ({ key: `p${i}`, chapter: starts.get(p.start) ?? null, headings: [], label: p.label, words: [] }));
  work.words.forEach((word, index) => out[word.paragraph]?.words.push({ key: `${index}`, index, word, columns: columnsOf(word) }));
  return out;
}

function byHeadings(work: Work, sections: readonly Section[]): ShownParagraph[] {
  const out: ShownParagraph[] = [];
  let next = 0; // the next heading
  let chapter = -1;
  let begun = 0; // when the paragraph began
  work.words.forEach((word, index) => {
    let shown: ShownWord | null = null;
    for (const column of columnsOf(word)) {
      const start = timeOf(word, column.x);
      // a heading belongs to the column it stands at, or lies in the first half of
      const reach = Math.max(EPS, (timeOf(word, column.x + column.width) - start) / 2);
      const heads: Section[] = [];
      while (next < sections.length && sections[next].start < start + reach) {
        heads.push(sections[next++]);
      }
      let begins: number | null = null;
      while (chapter + 1 < work.chapters.length && work.chapters[chapter + 1].start <= start + EPS) {
        begins = ++chapter;
      }
      if (heads.length || begins !== null || !out.length || (start - begun >= RUNNING && shown === null)) {
        begun = start;
        shown = null;
        out.push({ key: `t${start}`, chapter: begins, headings: heads, label: '', words: [] });
      }
      if (shown) {
        shown.columns.push(column);
      } else {
        shown = { key: `${index}:${column.x}`, index, word, columns: [column] };
        out[out.length - 1].words.push(shown);
      }
    }
  });
  return out;
}
