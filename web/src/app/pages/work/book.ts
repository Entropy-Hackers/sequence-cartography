import { Section } from './headings';
import { Column, ShownParagraph, ShownWord } from './layout';

/* A work set as a book: words broken into lines, lines onto pages. Widths
 * are known beforehand (the words are pictures), so all of it is computed;
 * only the pages in view are drawn. */

export interface PageGeometry {
  width: number;
  height: number;
  top: number;
  right: number;
  bottom: number;
  left: number;
}

const FORMAT_MM: Record<string, [number, number]> = { A3: [297, 420], A4: [210, 297], A5: [148, 210] };
export const FORMATS = Object.keys(FORMAT_MM);
const MM = 96 / 25.4;

export function pageGeometry(format: string, landscape: boolean): PageGeometry {
  const [a, b] = FORMAT_MM[format] ?? FORMAT_MM['A4'];
  const [w, h] = landscape ? [b, a] : [a, b];
  return { width: Math.round(w * MM), height: Math.round(h * MM), top: 22 * MM, right: 20 * MM, bottom: 22 * MM, left: 20 * MM };
}

/** Part of a word on one line. */
export interface LineWord {
  key: string;
  shown: ShownWord;
  columns: { column: Column; width: number }[];
  /** It goes on in the next line. */
  divided: boolean;
}

interface Placed {
  y: number;
  height: number;
}

export type Block =
  | (Placed & { kind: 'chapter'; chapter: number })
  | (Placed & { kind: 'heading'; section: Section })
  | (Placed & { kind: 'label'; text: string })
  | (Placed & { kind: 'line'; words: LineWord[]; last: boolean });

export interface BookPage {
  blocks: Block[];
  /** The chapter it is in when it ends. */
  chapter: number;
}

export interface Book {
  pages: BookPage[];
  /** Page each chapter begins on. */
  chapterPage: number[];
  /** Page each heading stands on, by its place in the list. */
  headingPage: Map<number, number>;
  /** Where a column stands: "word:x". */
  places: Map<string, { page: number; y: number; height: number }>;
}

export interface Setting {
  width: number;
  height: number;
  wordHeight: number;
  /** A column's width as shown. */
  widthOf: (shown: ShownWord, column: Column) => number;
}

const WORD_GAP = 10;
const LINE_GAP = 16;
const PARAGRAPH_GAP = 16;
/** Height, and the space before it unless it is first on a page. */
const CHAPTER = { height: 34, before: 22 };
const HEADING = { height: 26, before: 8 };
const LARGE = { height: 32, before: 16 };
const LABEL = { height: 20, before: 4 };
export const GAPS = { word: WORD_GAP };

/** A paragraph's words as lines. A line divides a word only between its
 * columns; the last line is the one that isn't filled. */
export function linesOf(words: readonly ShownWord[], setting: Setting): { words: LineWord[]; last: boolean }[] {
  const lines: { words: LineWord[]; last: boolean }[] = [];
  let line: LineWord[] = [];
  let used = 0;
  const end = (last: boolean) => {
    if (line.length) {
      lines.push({ words: line, last });
    }
    line = [];
    used = 0;
  };
  for (const shown of words) {
    let part: LineWord | null = null;
    for (const column of shown.columns) {
      // one wider than the page is drawn narrower
      const width = Math.min(setting.width, setting.widthOf(shown, column));
      const gap = part || !line.length ? 0 : WORD_GAP;
      if (line.length && used + gap + width > setting.width + 0.5) {
        if (part) {
          part.divided = true;
        }
        end(false);
        part = null;
      }
      used += width + (part || !line.length ? 0 : WORD_GAP);
      if (part) {
        part.columns.push({ column, width });
      } else {
        part = { key: `${shown.key}/${column.x}`, shown, columns: [{ column, width }], divided: false };
        line.push(part);
      }
    }
  }
  end(true);
  return lines;
}

type Unplaced = Block extends infer B ? (B extends Placed ? Omit<B, 'y'> : never) : never;

/** The first page is left to the title; text begins on the second. */
export function bookOf(paragraphs: readonly ShownParagraph[], setting: Setting): Book {
  const pages: BookPage[] = [{ blocks: [], chapter: -1 }];
  const chapterPage: number[] = [];
  const headingPage = new Map<number, number>();
  const places: Book['places'] = new Map();
  let y = Infinity; // the first block opens a page
  let chapter = -1;
  let space = 0; // asked for before the next block

  const put = (block: Unplaced, before: number) => {
    const page = pages[pages.length - 1];
    const at = page.blocks.length ? y + Math.max(space, before) : 0;
    page.blocks.push({ ...block, y: at } as Block);
    y = at + block.height;
    space = 0;
    page.chapter = chapter;
    return { page: pages.length - 1, y: at };
  };
  const open = () => {
    pages.push({ blocks: [], chapter });
    y = 0;
    space = 0;
  };

  for (const p of paragraphs) {
    const heads: { block: Unplaced; before: number }[] = [];
    if (p.chapter !== null) {
      heads.push({ block: { kind: 'chapter', chapter: p.chapter, height: CHAPTER.height }, before: CHAPTER.before });
    }
    for (const section of p.headings) {
      const size = section.level === 1 ? LARGE : HEADING;
      heads.push({ block: { kind: 'heading', section, height: size.height }, before: size.before });
    }
    if (p.label) {
      heads.push({ block: { kind: 'label', text: p.label, height: LABEL.height }, before: LABEL.before });
    }
    const lines = linesOf(p.words, setting);
    // headings stay with the first line under them
    const needed = heads.reduce((sum, h) => sum + h.block.height + h.before, 0) + (lines.length ? setting.wordHeight : 0) + space;
    if (y + needed > setting.height) {
      open();
    }
    for (const { block, before } of heads) {
      if (block.kind === 'chapter') {
        chapter = block.chapter;
      }
      const at = put(block, before);
      if (block.kind === 'chapter') {
        chapterPage[block.chapter] = at.page;
      } else if (block.kind === 'heading') {
        headingPage.set(block.section.index, at.page);
      }
    }
    lines.forEach((line, i) => {
      if (y + Math.max(space, i ? LINE_GAP : 0) + setting.wordHeight > setting.height && pages[pages.length - 1].blocks.some((b) => b.kind === 'line')) {
        open();
      }
      const at = put({ kind: 'line', ...line, height: setting.wordHeight }, i ? LINE_GAP : 0);
      for (const w of line.words) {
        for (const { column } of w.columns) {
          places.set(`${w.shown.index}:${column.x}`, { ...at, height: setting.wordHeight });
        }
      }
    });
    space = PARAGRAPH_GAP;
  }
  return { pages, chapterPage, headingPage, places };
}

/** Like a book: the first page alone on the right, then two by two. */
export function rowOf(page: number, spread: boolean): number {
  return spread ? Math.floor((page + 1) / 2) : page;
}

/** The pages from row `first` to row `last`, kept within the book. */
export function pagesIn(first: number, last: number, spread: boolean, count: number): [number, number] {
  return [Math.max(0, spread ? 2 * first - 1 : first), Math.min(count - 1, spread ? 2 * last : last)];
}
