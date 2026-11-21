/** Undo/redo for the editor (Bauprompt section 9: "Rückgängig und
 * Wiederholen erzeugen neue Revisionen").
 *
 * One entry per user action. What it can restore:
 * - the revision content (paragraphs, texts, structure): by making an
 *   earlier revision's content current again on the server (revert),
 *   always as a new revision on top -- history is never rewritten;
 * - the sequence-scoped parts outside revisions (clip formatting
 *   features, page setup): as snapshots, restored by an explicit apply;
 * - anything else (e.g. splitting a clip): its own undo/redo functions.
 *
 * Every revision entry remembers which revision must be current for it to
 * apply. If the sequence moved on in between (another tab, another
 * person), undoing would silently throw that work away -- so it refuses,
 * and the history is dropped. Pure logic, no Angular, no I/O. */

export interface RevisionStep {
  /** A revision holding the content before / after the action. */
  before: string;
  after: string;
  /** The revision that must be current for this step to apply. */
  current: string;
}

export interface SnapshotStep<T> {
  before: T;
  after: T;
}

export interface UndoEntry<F, P> {
  label: string;
  revision?: RevisionStep;
  features?: SnapshotStep<F>;
  page?: SnapshotStep<P>;
  custom?: { undo: () => Promise<void>; redo: () => Promise<void> };
  /** Consecutive saves of typing into the same text merge into one entry. */
  typingKey?: string;
  time: number;
}

const MAX_ENTRIES = 200;
/** Typing saves into the same text within this time are one undo step. */
export const TYPING_MERGE_MS = 8000;

export class UndoHistory<F, P> {
  private undoStack: UndoEntry<F, P>[] = [];
  private redoStack: UndoEntry<F, P>[] = [];

  get canUndo(): boolean {
    return this.undoStack.length > 0;
  }

  get canRedo(): boolean {
    return this.redoStack.length > 0;
  }

  get undoLabel(): string | null {
    return this.undoStack[this.undoStack.length - 1]?.label ?? null;
  }

  get redoLabel(): string | null {
    return this.redoStack[this.redoStack.length - 1]?.label ?? null;
  }

  /** Records a finished action. A new action clears the redo stack. */
  record(entry: UndoEntry<F, P>): void {
    const last = this.undoStack[this.undoStack.length - 1];
    if (
      entry.typingKey &&
      last?.typingKey === entry.typingKey &&
      entry.time - last.time <= TYPING_MERGE_MS &&
      last.revision &&
      entry.revision &&
      last.revision.current === entry.revision.before &&
      !last.features &&
      !last.page &&
      !entry.features &&
      !entry.page
    ) {
      last.revision = { before: last.revision.before, after: entry.revision.after, current: entry.revision.current };
      last.time = entry.time;
    } else {
      this.undoStack.push(entry);
      if (this.undoStack.length > MAX_ENTRIES) {
        this.undoStack.shift();
      }
    }
    this.redoStack = [];
  }

  peekUndo(): UndoEntry<F, P> | null {
    return this.undoStack[this.undoStack.length - 1] ?? null;
  }

  peekRedo(): UndoEntry<F, P> | null {
    return this.redoStack[this.redoStack.length - 1] ?? null;
  }

  /** Whether an entry's revision step still applies to the current revision. */
  static applies(entry: UndoEntry<unknown, unknown>, currentRevisionId: string | null): boolean {
    return !entry.revision || entry.revision.current === currentRevisionId;
  }

  /** After the top undo entry was applied: `newCurrent` is the revision
   * the revert created (null if the entry had no revision step). */
  completeUndo(newCurrent: string | null): void {
    const entry = this.undoStack.pop();
    if (!entry) {
      return;
    }
    if (entry.revision && newCurrent) {
      entry.revision = { ...entry.revision, current: newCurrent };
    }
    this.redoStack.push(entry);
  }

  completeRedo(newCurrent: string | null): void {
    const entry = this.redoStack.pop();
    if (!entry) {
      return;
    }
    if (entry.revision && newCurrent) {
      entry.revision = { ...entry.revision, current: newCurrent };
    }
    entry.typingKey = undefined;
    this.undoStack.push(entry);
  }

  /** Moving on outside of this history (a revision someone else made)
   * makes every recorded step stale. */
  clear(): void {
    this.undoStack = [];
    this.redoStack = [];
  }
}
