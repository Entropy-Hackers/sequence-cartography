import { Heading, sectionsFrom } from './headings';
import { paragraphsOf } from './layout';
import { Work, WorkWord } from './work';

const h = (start: number, style: string): Heading => ({ start, style, title: '' });
const word = (start: number, end: number, bars: number, paragraph = 0): WorkWord => ({
  start, end, width: 100 * bars, breaks: Array.from({ length: bars + 1 }, (_, i) => i * 100), files: {}, paragraph, label: '', info: '', stretch: 1,
});
const work = {
  length: 120,
  chapters: [{ title: 'I', start: 0, end: 80 }, { title: 'II', start: 80, end: 120 }],
  paragraphs: [{ start: 0, label: 'eins' }, { start: 40, label: '' }, { start: 80, label: '' }],
  words: [word(0, 20, 4), word(20, 40, 4), word(40, 60, 4, 1), word(60, 80, 4, 1), word(80, 100, 4, 2), word(100, 120, 4, 2)],
} as Work;
const set = (...headings: Heading[]) => paragraphsOf(work, sectionsFrom(headings, work));
const shape = (...headings: Heading[]) => set(...headings).map((p) => `${p.headings.map((x) => x.style).join('+')}: ${p.words.map((w) => `${w.index}/${w.columns.length}`).join(' ')}`);

describe('without headings', () => {
  it('sets the paragraphs as the work brings them', () => {
    const p = paragraphsOf(work, null);
    expect(p.map((x) => x.words.map((w) => w.index))).toEqual([[0, 1], [2, 3], [4, 5]]);
    expect(p.map((x) => x.chapter)).toEqual([0, null, 1]);
    expect(p[0].label).toBe('eins');
  });
  it('lets music run on, ending a paragraph after a while and with a chapter', () => {
    expect(shape()).toEqual([': 0/4 1/4 2/4', ': 3/4', ': 4/4 5/4']);
  });
});

describe('with headings', () => {
  it('begins a paragraph with every heading, also inside a word', () => {
    expect(shape(h(0, 'Thema A'), h(30, 'Thema B'))).toEqual(['Thema A: 0/4 1/2', 'Thema B: 1/2 2/4 3/4', ': 4/4 5/4']);
  });
  it('sets two at one place over one paragraph', () => {
    expect(shape(h(40, 'Reprise'), h(40, 'Thema A'))).toEqual([': 0/4 1/4', 'Reprise+Thema A: 2/4 3/4', ': 4/4 5/4']);
  });
  it('shows one that is not on a bar line at the nearest', () => {
    expect(shape(h(31, 'Coda'))).toEqual([': 0/4 1/2', 'Coda: 1/2 2/4 3/4', ': 4/4 5/4']);
    expect(shape(h(34, 'Coda'))).toEqual([': 0/4 1/3', 'Coda: 1/1 2/4 3/4', ': 4/4 5/4']);
  });
  it('names the chapters that begin', () => {
    expect(set(h(80, 'Thema A')).map((p) => [p.chapter, p.headings.length])).toEqual([[0, 0], [null, 0], [1, 1]]);
  });
  it('shows every column once, with keys of their own', () => {
    const words = set(h(0, 'Thema A'), h(25, 'Thema B'), h(95, 'Coda')).flatMap((p) => p.words);
    expect(words.reduce((n, w) => n + w.columns.length, 0)).toBe(24);
    expect(new Set(words.map((w) => w.key)).size).toBe(words.length);
  });
});
