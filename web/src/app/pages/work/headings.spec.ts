import fc from 'fast-check';
import { barAt, barLines, fitting, formText, Heading, headingText, moveHeading, moveRange, nudgeHeading, removeHeading, renameHeading, sameHeadings, sectionAt, sectionsFrom, setHeading, STYLES, styleOf } from './headings';
import { Work } from './work';

const h = (start: number, style: string, title = ''): Heading => ({ start, style, title });
const work = {
  length: 100,
  chapters: [{ title: 'I', start: 0, end: 60 }, { title: 'II', start: 60, end: 100 }],
  words: [
    { start: 0, end: 20, width: 200, breaks: [0, 100, 200] },
    { start: 20, end: 60, width: 400, breaks: [0, 100, 200, 300, 400] },
    { start: 60, end: 100, width: 400, breaks: [0, 100, 200, 300, 400] },
  ],
} as Work;
const LINES = barLines(work);
const piece = [h(0, 'Exposition'), h(0, 'Thema A'), h(20, 'Thema B'), h(40, 'Reprise'), h(40, 'Thema A', 'kehrt wieder'), h(60, 'Thema A')];

describe('barLines', () => {
  it('are the places a heading may stand, chapter by chapter', () => {
    expect(LINES).toEqual([[0, 10, 20, 30, 40, 50, 60], [60, 70, 80, 90, 100]]);
  });
  it('find the bar of a position', () => {
    expect([barAt(LINES[0], 0), barAt(LINES[0], 19.99), barAt(LINES[0], 25), barAt(LINES[0], 60)]).toEqual([[0, 10], [20, 30], [20, 30], [50, 60]]);
  });
});

describe('styles', () => {
  it('have names of their own, and themes colours of their own', () => {
    expect(new Set(STYLES.map((s) => s.name)).size).toBe(STYLES.length);
    const themes = STYLES.filter((s) => s.name.startsWith('Thema'));
    expect(new Set(themes.map((s) => s.color)).size).toBe(themes.length);
  });
  it('takes an unknown one as it is', () => expect(styleOf('Fuge')).toMatchObject({ name: 'Fuge', level: 2 }));
});

describe('sectionsFrom', () => {
  it('ends a section with the next of its level or above, or with its chapter', () => {
    expect(sectionsFrom(piece, work).map((s) => [s.style, s.start, s.end, s.chapter])).toEqual([
      ['Exposition', 0, 40, 0], ['Thema A', 0, 20, 0], ['Thema B', 20, 40, 0], ['Reprise', 40, 60, 0], ['Thema A', 40, 60, 0], ['Thema A', 60, 100, 1],
    ]);
  });
  it('knows the deepest section at a position', () => {
    const s = sectionsFrom([h(10, 'Exposition'), h(20, 'Thema B')], work);
    expect([5, 12, 25, 59.9, 60].map((at) => sectionAt(s, at)?.style ?? null)).toEqual([null, 'Exposition', 'Thema B', 'Thema B', null]);
  });
  it('says what a chapter is made of', () => {
    expect(formText(sectionsFrom(piece, work), 0)).toBe('Exposition · A · B · Reprise · A');
    expect(formText(sectionsFrom(piece, work), 1)).toBe('');
  });
});

describe('setHeading', () => {
  it('sets one at a bar, in order', () => {
    expect(setHeading(piece, 10, 'Überleitung').map((x) => `${x.start} ${x.style}`)[2]).toBe('10 Überleitung');
  });
  it('takes the place of one of the same level, whose title it keeps', () => {
    expect(setHeading(piece, 40, 'Thema C').filter((x) => x.start === 40)).toEqual([h(40, 'Reprise'), h(40, 'Thema C', 'kehrt wieder')]);
  });
  it('stands beside one of the other level, the larger first', () => {
    expect(setHeading([h(20, 'Thema B')], 20, 'Durchführung')).toEqual([h(20, 'Durchführung'), h(20, 'Thema B')]);
  });
});

describe('changing', () => {
  it('removes and renames', () => {
    expect(removeHeading(piece, 3).map((x) => x.style)).not.toContain('Reprise');
    expect(renameHeading(piece, 2, '  gesanglich ')[2]).toEqual(h(20, 'Thema B', 'gesanglich'));
    expect(headingText(h(0, 'Thema B', 'gesanglich'))).toBe('Thema B: gesanglich');
  });
  it('moves between its neighbours of the same level, within the chapter', () => {
    expect(moveRange(piece, 2, LINES[0])).toEqual([10, 20, 30]);
    expect(moveRange(piece, 3, LINES[0])).toEqual([10, 20, 30, 40, 50]);
    expect(moveRange(piece, 5, LINES[1])).toEqual([60, 70, 80, 90]);
    expect(moveHeading(piece, 2, 999, LINES[0]).headings[2].start).toBe(30);
  });
  it('says where it is when it passes one of the other level', () => {
    const moved = moveHeading([h(0, 'Thema A'), h(10, 'Thema B'), h(40, 'Coda')], 2, 10, LINES[0]);
    expect(moved.headings.map((x) => x.style)).toEqual(['Thema A', 'Coda', 'Thema B']);
    expect(moved.headings[moved.index].style).toBe('Coda');
  });
  it('goes bar by bar and stops at its neighbours', () => {
    const at = (bars: number) => nudgeHeading(piece, 2, bars, LINES[0]).headings[2].start;
    expect([at(1), at(-1), at(2), at(-2)]).toEqual([30, 10, 20, 20]);
  });
  it('never loses, doubles or disorders headings, whatever is done', () => {
    const step = fc.oneof(
      fc.record({ do: fc.constant('set'), bar: fc.integer({ min: 0, max: 5 }), style: fc.constantFrom(...STYLES.map((s) => s.name)) }),
      fc.record({ do: fc.constantFrom('move', 'remove', 'nudge'), i: fc.nat(20), to: fc.integer({ min: -20, max: 120 }) }),
    );
    fc.assert(
      fc.property(fc.array(step, { maxLength: 25 }), (steps) => {
        let list = piece;
        for (const s of steps) {
          if ('bar' in s) {
            list = setHeading(list, LINES[0][s.bar], s.style);
          } else if (list.length) {
            const i = s.i % list.length;
            const lines = list[i].start >= 60 ? LINES[1] : LINES[0];
            const before = list.length;
            list = s.do === 'remove' ? removeHeading(list, i) : s.do === 'move' ? moveHeading(list, i, s.to, lines).headings : nudgeHeading(list, i, s.to > 50 ? 1 : -1, lines).headings;
            expect(list.length).toBe(before - (s.do === 'remove' ? 1 : 0));
          }
          const keys = list.map((x) => `${x.start}/${styleOf(x.style).level}`);
          expect(new Set(keys).size).toBe(keys.length);
          list.slice(1).forEach((x, k) => expect(x.start).toBeGreaterThanOrEqual(list[k].start));
          list.forEach((x) => expect([...LINES[0], ...LINES[1]]).toContain(x.start));
          sectionsFrom(list, work).forEach((x) => expect(x.end).toBeGreaterThan(x.start));
        }
      }),
    );
  });
});

describe('fitting', () => {
  it('drops what lies outside and puts the rest in order', () => {
    expect(fitting([h(50, 'Coda'), h(-5, 'Thema A'), h(100, 'Thema B'), h(10, 'Thema C')], work)).toEqual([h(10, 'Thema C'), h(50, 'Coda')]);
  });
  it('is the same as what was saved', () => {
    expect(sameHeadings(fitting(piece, work), piece)).toBe(true);
    expect(sameHeadings(piece, renameHeading(piece, 0, 'x'))).toBe(false);
  });
});
