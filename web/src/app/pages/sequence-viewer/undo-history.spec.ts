import { TYPING_MERGE_MS, UndoEntry, UndoHistory } from './undo-history';

type Entry = UndoEntry<string, string>;

/** An action that moved the sequence from revision `before` to `after`. */
function step(label: string, before: string, after: string, time = 0, typingKey?: string): Entry {
  return { label, revision: { before, after, current: after }, time, typingKey };
}

describe('UndoHistory', () => {
  let history: UndoHistory<string, string>;

  beforeEach(() => {
    history = new UndoHistory<string, string>();
  });

  it('starts empty', () => {
    expect(history.canUndo).toBe(false);
    expect(history.canRedo).toBe(false);
    expect(history.undoLabel).toBeNull();
    expect(history.peekUndo()).toBeNull();
    expect(history.peekRedo()).toBeNull();
  });

  it('undo then redo moves the entry across and back', () => {
    history.record(step('Stil', 'r1', 'r2'));
    expect(history.undoLabel).toBe('Stil');

    history.completeUndo('r3'); // the revert made r3
    expect(history.canUndo).toBe(false);
    expect(history.redoLabel).toBe('Stil');
    // Redo now expects the revert revision to be current.
    expect(history.peekRedo()!.revision!.current).toBe('r3');
    expect(UndoHistory.applies(history.peekRedo()!, 'r3')).toBe(true);
    expect(UndoHistory.applies(history.peekRedo()!, 'r2')).toBe(false);

    history.completeRedo('r4');
    expect(history.undoLabel).toBe('Stil');
    expect(history.peekUndo()!.revision).toEqual({ before: 'r1', after: 'r2', current: 'r4' });
  });

  it('a new action clears the redo stack', () => {
    history.record(step('A', 'r1', 'r2'));
    history.completeUndo('r3');
    expect(history.canRedo).toBe(true);
    history.record(step('B', 'r3', 'r4'));
    expect(history.canRedo).toBe(false);
  });

  it('applies only when the expected revision is current; entries without a revision step always apply', () => {
    history.record(step('A', 'r1', 'r2'));
    expect(UndoHistory.applies(history.peekUndo()!, 'r2')).toBe(true);
    expect(UndoHistory.applies(history.peekUndo()!, 'r9')).toBe(false);
    expect(UndoHistory.applies(history.peekUndo()!, null)).toBe(false);
    expect(UndoHistory.applies({ label: 'Seite', page: { before: 'a', after: 'b' }, time: 0 }, 'r9')).toBe(true);
  });

  describe('typing merges into one step', () => {
    it('when the text, the time window and the revision chain all match', () => {
      history.record(step('Tippen', 'r1', 'r2', 0, 'tag:a'));
      history.record(step('Tippen', 'r2', 'r3', 3000, 'tag:a'));
      history.record(step('Tippen', 'r3', 'r4', 3000 + TYPING_MERGE_MS, 'tag:a'));
      expect(history.peekUndo()!.revision).toEqual({ before: 'r1', after: 'r4', current: 'r4' });
      history.completeUndo('r5');
      expect(history.canUndo).toBe(false);
    });

    it('not for another text', () => {
      history.record(step('Tippen', 'r1', 'r2', 0, 'tag:a'));
      history.record(step('Tippen', 'r2', 'r3', 100, 'tag:b'));
      history.completeUndo('r4');
      expect(history.canUndo).toBe(true);
    });

    it('not after the time window', () => {
      history.record(step('Tippen', 'r1', 'r2', 0, 'tag:a'));
      history.record(step('Tippen', 'r2', 'r3', TYPING_MERGE_MS + 1, 'tag:a'));
      history.completeUndo('r4');
      expect(history.canUndo).toBe(true);
    });

    it('not across a gap in the revision chain (someone else saved in between)', () => {
      history.record(step('Tippen', 'r1', 'r2', 0, 'tag:a'));
      history.record(step('Tippen', 'r5', 'r6', 100, 'tag:a'));
      history.completeUndo('r7');
      expect(history.canUndo).toBe(true);
    });

    it('not when either step also carries a snapshot', () => {
      history.record({ ...step('Tippen', 'r1', 'r2', 0, 'tag:a'), features: { before: 'f0', after: 'f1' } });
      history.record(step('Tippen', 'r2', 'r3', 100, 'tag:a'));
      history.completeUndo('r4');
      expect(history.canUndo).toBe(true);
    });

    it('not onto a step that came back by redo', () => {
      history.record(step('Tippen', 'r1', 'r2', 0, 'tag:a'));
      history.completeUndo('r3');
      history.completeRedo('r4');
      history.record(step('Tippen', 'r4', 'r5', 100, 'tag:a'));
      history.completeUndo('r6');
      expect(history.canUndo).toBe(true);
    });
  });

  it('keeps at most 200 entries, dropping the oldest', () => {
    for (let i = 0; i < 205; i++) {
      history.record(step(`A${i}`, `r${i}`, `r${i + 1}`));
    }
    let count = 0;
    let last = '';
    while (history.canUndo) {
      last = history.undoLabel!;
      history.completeUndo(null);
      count++;
    }
    expect(count).toBe(200);
    expect(last).toBe('A5');
  });

  it('completeUndo without a new revision keeps the expected one', () => {
    history.record({ label: 'Seite', page: { before: 'a', after: 'b' }, time: 0 });
    history.completeUndo(null);
    expect(history.peekRedo()!.page).toEqual({ before: 'a', after: 'b' });
    expect(history.peekRedo()!.revision).toBeUndefined();
  });

  it('clear drops both stacks; completing on an empty stack does nothing', () => {
    history.record(step('A', 'r1', 'r2'));
    history.record(step('B', 'r2', 'r3'));
    history.completeUndo('r4');
    history.clear();
    expect(history.canUndo).toBe(false);
    expect(history.canRedo).toBe(false);
    history.completeUndo('x');
    history.completeRedo('x');
    expect(history.canUndo).toBe(false);
    expect(history.canRedo).toBe(false);
  });
});
