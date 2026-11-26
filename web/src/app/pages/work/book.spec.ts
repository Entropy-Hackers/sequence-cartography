import fc from 'fast-check';
import { bookOf, linesOf, pageGeometry, pagesIn, rowOf, Setting } from './book';
import { sectionsFrom } from './headings';
import { paragraphsOf, ShownWord } from './layout';
import { Work, WorkWord } from './work';

const word = (start: number, end: number, columns: number, paragraph = 0): WorkWord => ({
  start, end, width: 100 * columns, breaks: Array.from({ length: columns + 1 }, (_, i) => i * 100), files: {}, paragraph, label: '', info: '', stretch: 1,
});
const shown = (index: number, columns: number): ShownWord => ({
  key: `${index}`, index, word: word(index, index + 1, columns), columns: Array.from({ length: columns }, (_, i) => ({ x: i * 100, width: 100 })),
});
const setting = (over: Partial<Setting> = {}): Setting => ({ width: 500, height: 700, wordHeight: 100, widthOf: (_, c) => c.width, ...over });
const text = (lines: ReturnType<typeof linesOf>) => lines.map((l) => l.words.map((w) => `${w.shown.index}x${w.columns.length}${w.divided ? '-' : ''}`).join(' '));

describe('linesOf', () => {
  it('fills a line, dividing words between columns', () => {
    // 3 + gap + 1 = 410; one more column would be 510
    expect(text(linesOf([shown(0, 3), shown(1, 4), shown(2, 1)], setting()))).toEqual(['0x3 1x1-', '1x3 2x1']);
  });
  it('counts no gap before the first word and between columns of one', () => {
    expect(text(linesOf([shown(0, 5)], setting()))).toEqual(['0x5']);
    expect(text(linesOf([shown(0, 4), shown(1, 1)], setting()))).toEqual(['0x4', '1x1']);
  });
  it('marks only the line that ends the paragraph as last', () => {
    expect(linesOf([shown(0, 12)], setting()).map((l) => l.last)).toEqual([false, false, true]);
    expect(linesOf([], setting())).toEqual([]);
  });
  it('narrows a column that is wider than the page', () => {
    const lines = linesOf([shown(0, 2)], setting({ widthOf: () => 900 }));
    expect(lines.map((l) => l.words[0].columns[0].width)).toEqual([500, 500]);
  });
  it('loses no column, keeps their order and never overfills', () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: 1, max: 9 }), { minLength: 1, maxLength: 30 }), fc.integer({ min: 120, max: 900 }), (counts, width) => {
        const words = counts.map((n, i) => shown(i, n));
        const lines = linesOf(words, setting({ width }));
        const all = lines.flatMap((l) => l.words.flatMap((w) => w.columns.map((c) => `${w.shown.index}:${c.column.x}`)));
        expect(all).toEqual(words.flatMap((w) => w.columns.map((c) => `${w.index}:${c.x}`)));
        for (const l of lines) {
          const used = l.words.reduce((sum, w) => sum + w.columns.reduce((a, c) => a + c.width, 0), 0) + 10 * (l.words.length - 1);
          expect(used).toBeLessThanOrEqual(width + 0.5);
        }
        const keys = lines.flatMap((l) => l.words.map((w) => w.key));
        expect(new Set(keys).size).toBe(keys.length);
      }),
    );
  });
});

const work = {
  length: 400,
  chapters: [{ title: 'I', start: 0, end: 200 }, { title: 'II', start: 200, end: 400 }],
  paragraphs: [{ start: 0, label: 'eins' }, { start: 200, label: '' }],
  words: Array.from({ length: 40 }, (_, i) => word(i * 10, i * 10 + 10, 5, i < 20 ? 0 : 1)),
} as Work;

describe('bookOf', () => {
  const book = bookOf(paragraphsOf(work, null), setting());
  it('leaves the first page to the title', () => {
    expect(book.pages[0].blocks).toEqual([]);
    expect(book.pages[1].blocks.map((b) => b.kind).slice(0, 3)).toEqual(['chapter', 'label', 'line']);
    expect(book.pages[1].blocks[0].y).toBe(0);
  });
  it('keeps everything on the page', () => {
    for (const p of book.pages) {
      for (const b of p.blocks) {
        expect(b.y).toBeGreaterThanOrEqual(0);
        expect(b.y + b.height).toBeLessThanOrEqual(700);
      }
    }
  });
  it('never lets blocks overlap', () => {
    for (const p of book.pages) {
      p.blocks.slice(1).forEach((b, i) => expect(b.y).toBeGreaterThanOrEqual(p.blocks[i].y + p.blocks[i].height));
    }
  });
  it('keeps a heading with the line under it', () => {
    for (const p of book.pages.slice(1)) {
      expect(p.blocks[p.blocks.length - 1].kind).toBe('line');
    }
  });
  it('knows where chapters begin and what chapter a page is in', () => {
    expect(book.chapterPage[0]).toBe(1);
    const second = book.chapterPage[1];
    expect(book.pages[second].blocks.some((b) => b.kind === 'chapter' && b.chapter === 1)).toBe(true);
    expect(book.pages[second].chapter).toBe(1);
    expect(book.pages[second - 1].chapter).toBe(0);
  });
  it('finds every column again', () => {
    expect(book.places.size).toBe(200);
    const place = book.places.get('39:400')!;
    expect(place.page).toBe(book.pages.length - 1);
  });
  it('puts headings set by hand on their pages', () => {
    const headings = [{ start: 0, style: 'Thema A', title: '' }, { start: 150, style: 'Reprise', title: '' }];
    const set = bookOf(paragraphsOf(work, sectionsFrom(headings, work)), setting());
    expect(set.headingPage.get(0)).toBe(1);
    expect(set.headingPage.get(1)).toBeGreaterThan(1);
  });
  it('draws a word higher than the page all the same, one to a page', () => {
    const tall = bookOf(paragraphsOf(work, null), setting({ wordHeight: 900 }));
    expect(tall.pages.slice(1).every((p) => p.blocks.filter((b) => b.kind === 'line').length === 1)).toBe(true);
  });
  it('is only a title without words', () => {
    expect(bookOf([], setting()).pages).toHaveLength(1);
  });
});

describe('pages side by side', () => {
  it('begin with a right page', () => expect([0, 1, 2, 3, 4].map((p) => rowOf(p, true))).toEqual([0, 1, 1, 2, 2]));
  it('stand one below the other otherwise', () => expect([0, 1, 2].map((p) => rowOf(p, false))).toEqual([0, 1, 2]));
  it('are those of the rows in view', () => {
    expect(pagesIn(0, 1, true, 9)).toEqual([0, 2]);
    expect(pagesIn(1, 2, true, 4)).toEqual([1, 3]);
    expect(pagesIn(2, 9, false, 5)).toEqual([2, 4]);
  });
});

describe('pageGeometry', () => {
  it('turns the page for landscape', () => {
    const a = pageGeometry('A4', false);
    const b = pageGeometry('A4', true);
    expect([a.width, a.height]).toEqual([b.height, b.width]);
  });
  it('takes A4 for what it does not know', () => expect(pageGeometry('B17', false)).toEqual(pageGeometry('A4', false)));
});
