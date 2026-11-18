import { ChangeDetectionStrategy, Component, computed, ElementRef, HostListener, signal, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { ActivatedRoute, RouterLink } from '@angular/router';
import {
  ClipStyleAttributes,
  effectiveClipStyle,
  effectiveTextStyle,
  Feature,
  OmTile,
  omTilesFromDerivatives,
  ParagraphStyle,
  Sequence,
  SourceAsset,
  StructureTag,
  TextStyleAttributes,
} from '../../core/models';
import { SequencesService } from '../../core/sequences.service';
import { SourcesService } from '../../core/sources.service';

/** One leveled hierarchy: a paragraph-start and a fine cut are the same
 * StructureTag concept at different depth, purely structural. Level 0
 * means "nothing here yet" (never persisted); 1 starts a paragraph
 * (titled or not -- whether it *looks* like a heading is entirely a
 * matter of style, see effectiveStyle, never the level); 2 is a fine,
 * title-less cut rendered as a small inline marker. */
const HEADING_LEVEL = 1;
/** A click within this fraction of a clip's own left/right edge acts like
 * clicking the adjacent gap instead of selecting the clip -- found live:
 * "ein Clip zu selektieren genügt, wenn man in den inneren 70% klickt". */
const CLIP_EDGE_GAP_FRACTION = 0.15;
const LEVEL_LABEL: Record<number, string> = { 0: 'Entfernen', 1: 'Absatz', 2: 'Satzzeichen' };
/** Found live: "Zeilenabstand ist das gleiche für Clips und Text-
 * Paragraphen, wir geben das in Punkten an" -- one shared default, in
 * points, for both effectiveStyle(tag).lineSpacing (text) and
 * effectiveClipStyle(...).lineSpacing (clips). */
const DEFAULT_LINE_SPACING_PT = 6;
/** 1pt = 1/72in, CSS px = 1/96in. */
const PT_TO_PX = 96 / 72;

/** The predefined styles that read as an actual heading, as opposed to
 * body text -- used only to decide first-line indent (see displayIndent),
 * not a structural concept (that's the deferred Phase 4 hierarchy work). */
const HEADING_STYLE_NAMES = new Set(['Title', 'H1', 'H2', 'H3', 'H4']);

/** .page's own fixed CSS width -- kept in sync with the SCSS value. Fit
 * Width/Fit Page need this exact number to compute a zoom ratio; reading
 * it back from the DOM (getBoundingClientRect) would already be *scaled*
 * by the current zoom, which is the one thing we can't divide back out
 * reliably once CSS zoom is in play. */
const PAGE_WIDTH_PX = 760;

/** A real document has a defined page size independent of how much content
 * happens to be on it -- found live: "Gesamte Seite" was computing its
 * target height from the content's own (unbounded, ever-growing)
 * scrollHeight, which made "fit page" keep shrinking as more clips got
 * added instead of showing one page-sized view. A4's own aspect ratio
 * (297/210) applied to PAGE_WIDTH_PX, same idea as a real word processor
 * assuming A4/Letter rather than measuring whatever's currently typed. */
const PAGE_HEIGHT_PX = Math.round((PAGE_WIDTH_PX * 297) / 210);

/** The whole document -- titles and clips alike -- is one flat, time-ordered
 * list rendered inside a single real `contenteditable` region ("einen
 * einzigen durchgehenden editierbaren Fluss"). A title is a plain inline
 * span, directly editable because it sits inside the editable parent --
 * no per-span contenteditable toggle, no hand-rolled caret placement. A
 * cut or a clip is an atomic `contenteditable="false"` island, exactly
 * like an inline image in Google Docs: the browser treats it as one unit
 * for cursor movement/selection, and native drag-selection spanning text
 * and clips together just works. */
type FlowItem = { kind: 'cut'; tag: StructureTag } | { kind: 'clip'; tile: OmTile };

/** One paragraph block in the flow: a block-level element (so it starts on
 * its own line, like any real paragraph) whose own title text and
 * following clips/cuts are still all inside the ONE shared contenteditable
 * region -- found live: making titles `display:inline` with no block
 * grouping at all lost paragraph line breaks entirely ("du hast jetzt die
 * Absätze verloren, quasi das Linebreak"). No border/background/padding
 * box, just block-level stacking -- that's the "no Klammern" part, which
 * is a different concern from "no line breaks at all". `headingTag` is
 * only ever null for the leading run of clips before the sequence's first
 * paragraph tag (shouldn't normally happen -- every sequence is seeded
 * with one at position 0 -- but handled defensively). */
interface FlowParagraph {
  headingTag: StructureTag | null;
  items: FlowItem[];
}

/** Where the native caret currently sits, resolved from the real DOM
 * Selection (see resolveCaretContext) -- replaces the old hand-maintained
 * `active` click-state entirely. `gap` is a bare boundary position with no
 * tag yet (a caret landed directly in the flow between two atomic
 * children, which contenteditable always allows even with no text node
 * there); `at` is the ms position a new tag would land at. */
type CaretContext =
  | { kind: 'title'; tag: StructureTag }
  | { kind: 'cut'; tag: StructureTag }
  | { kind: 'gap'; at: number }
  | null;

/** There's no persistent mode toggle any more -- the document is always
 * in "edit" behavior (click/type edits structure and text, Backspace/Enter
 * edit structure) except while Cmd is physically held, which is a momentary
 * peek at "navigate" (the cursor becomes a draggable scrubber, the whole
 * flow goes inert except the clips themselves, which stay clickable to
 * seek) for exactly as long as it's down -- see metaHeld/effectiveMode. */
type ViewerMode = 'navigate' | 'edit';

@Component({
  selector: 'app-sequence-viewer',
  standalone: true,
  imports: [MatButtonModule, MatButtonToggleModule, MatIconModule, RouterLink],
  templateUrl: './sequence-viewer.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './sequence-viewer.component.scss',
})
export class SequenceViewerComponent {
  /** Visible at the very top of the page, bumped by hand on every change
   * to this component -- found live: after a burst of rapid rebuilds, a
   * browser tab can end up showing a stale bundle with no visible sign of
   * it (a hard reload sometimes isn't enough if the tab never actually
   * re-fetched). This is the one unambiguous way to confirm which build a
   * given screenshot/live-test is actually looking at. */
  protected readonly buildMarker = 'build 2026-11-18 23:30 -- guard against creating a tag at sequence end';

  protected readonly projectId: string;
  protected readonly sequenceId: string;
  protected readonly sequence = signal<Sequence | null>(null);
  protected readonly source = signal<SourceAsset | null>(null);
  protected readonly positionMs = signal(0);
  protected readonly caretContext = signal<CaretContext>(null);
  /** A clip (or contiguous range of clips) selected for clip formatting --
   * either a plain click on one clip, or a native drag-selection spanning
   * several (see onSelectionChange/clipsInSelection). A separate concern
   * from caretContext: only one of the two shows a format section at a
   * time. */
  protected readonly clipSelection = signal<OmTile[]>([]);
  protected readonly formatEditorOpen = signal(false);
  /** Word's "Formatierungszeichen anzeigen"/¶ toggle -- found live: "mach
   * im Menü auch ein Zeichen, dass die Paragraphen- und andere
   * Formatierungszeichen angezeigt bzw ausgeblendet werden, die es auch
   * [in] Word gibt". Purely visual (CSS ::before/::after content, see
   * .show-marks in the stylesheet) -- never touches real DOM text, so it
   * can't affect caret placement/click resolution. */
  protected readonly showFormattingMarks = signal(false);
  protected readonly zoom = signal(1);
  protected readonly error = signal<string | null>(null);
  protected readonly metaHeld = signal(false);
  protected readonly playing = signal(false);

  /** Holding Cmd (Meta -- not Ctrl, which macOS already overloads as a
   * right-click/secondary-button simulator) is a momentary peek at
   * navigate, same idea as holding Space to pan in a design tool --
   * the only way to move the playhead with the mouse now that there's no
   * persistent Navigate/Edit toggle. */
  protected readonly effectiveMode = computed<ViewerMode>(() => (this.metaHeld() ? 'navigate' : 'edit'));

  private readonly video = viewChild<ElementRef<HTMLVideoElement>>('video');
  private readonly pageScroll = viewChild<ElementRef<HTMLDivElement>>('pageScroll');
  private readonly flowRoot = viewChild<ElementRef<HTMLDivElement>>('flowRoot');
  private dragging = false;

  protected readonly omTiles = () => (this.source() ? omTilesFromDerivatives(this.source()!.derivatives) : []);
  protected readonly videoUrl = () => (this.source() ? this.sourcesService.fileUrl(this.source()!.id) : '');
  protected readonly sortedTags = computed<StructureTag[]>(() =>
    [...(this.sequence()?.current_revision?.tags ?? [])].sort((a, b) => a.at - b.at),
  );

  protected readonly textStyles = computed<ParagraphStyle[]>(
    () => this.sequence()?.styles.filter((s) => s.target === 'text') ?? [],
  );
  protected readonly clipStyles = computed<ParagraphStyle[]>(
    () => this.sequence()?.styles.filter((s) => s.target === 'clip') ?? [],
  );

  /** The flow grouped into paragraph blocks -- every level-1 tag starts a
   * new block; a level-2 (fine cut) tag never does, it's just an atomic
   * marker item inside whichever paragraph it falls in. */
  protected readonly flowParagraphs = computed<FlowParagraph[]>(() => {
    const byAt = new Map(this.sortedTags().map((t) => [t.at, t]));
    const groups: FlowParagraph[] = [];
    let current: FlowParagraph = { headingTag: null, items: [] };
    let started = false;
    for (const tile of this.omTiles()) {
      const tag = byAt.get(tile.startMs);
      if (tag?.level === HEADING_LEVEL) {
        if (started) {
          groups.push(current);
        }
        current = { headingTag: tag, items: [] };
        started = true;
      } else {
        started = true;
        if (tag) {
          current.items.push({ kind: 'cut', tag });
        }
      }
      current.items.push({ kind: 'clip', tile });
    }
    if (started) {
      groups.push(current);
    }
    return groups;
  });

  protected trackParagraph(para: FlowParagraph): string {
    return para.headingTag?.id ?? 'leading';
  }

  protected trackFlowItem(item: FlowItem): string {
    return item.kind === 'clip' ? `clip:${item.tile.derivativeId}` : `cut:${item.tag.id}`;
  }

  /** Formatting (style assignment, bold/size/indent/...) only makes sense
   * while the caret actually sits inside a title's text, never on a fine
   * cut (no text of its own) or a bare gap. */
  protected readonly canFormatText = computed<boolean>(() => this.caretContext()?.kind === 'title');

  protected readonly canFormatClip = computed<boolean>(() => this.clipSelection().length > 0);

  protected readonly newStyleName = signal('');
  protected readonly newClipStyleName = signal('');
  protected readonly colorPalette = ['#211c1a', '#0f766e', '#b45309', '#b91c1c', '#1d4ed8', '#6d28d9'];
  protected readonly fontChoices = ['Georgia, serif', '"Helvetica Neue", Arial, sans-serif', '"Courier New", monospace'];
  protected readonly clipStyleChoices = ['default', 'framed', 'muted', 'highlight'];
  protected readonly alignChoices: Array<'left' | 'center' | 'right' | 'justify'> = ['left', 'center', 'right', 'justify'];

  protected readonly currentLevel = computed<number | null>(() => {
    const ctx = this.caretContext();
    if (!ctx) {
      return null;
    }
    return ctx.kind === 'gap' ? 0 : ctx.tag.level;
  });
  protected readonly levelLabel = computed(() => {
    const level = this.currentLevel();
    return level === null ? '–' : LEVEL_LABEL[level];
  });

  constructor(
    route: ActivatedRoute,
    private readonly sequencesService: SequencesService,
    private readonly sourcesService: SourcesService,
  ) {
    this.projectId = route.snapshot.paramMap.get('id')!;
    this.sequenceId = route.snapshot.paramMap.get('sequenceId')!;
    void this.load();
  }

  private async load(): Promise<void> {
    const sequence = await this.sequencesService.get(this.sequenceId);
    this.sequence.set(sequence);
    const sourceId = sequence.current_revision?.placements[0]?.source_id;
    if (sourceId) {
      this.source.set(await this.sourcesService.get(sourceId));
    }
    // Found live: "beim Neuladen soll er auf der ersten Position sein" --
    // setTimeout(0) to let Angular actually render the flow (the DOM
    // elements this queries don't exist yet in the same tick the source
    // signal is set), same pattern as every other post-render caret
    // placement in this file.
    setTimeout(() => this.placeCaretAtDocumentStart(), 0);
  }

  private placeCaretAtDocumentStart(): void {
    const tiles = this.omTiles();
    if (tiles.length === 0) {
      return;
    }
    const ms = tiles[0].startMs;
    const existing = this.tagAt(ms);
    if (existing) {
      this.caretContext.set(existing.level === HEADING_LEVEL ? { kind: 'title', tag: existing } : { kind: 'cut', tag: existing });
      this.placeCaretAtStartOfTitle(existing.id);
      return;
    }
    const marker = this.gapMarkerBeforeMs(ms);
    if (marker) {
      this.placeCaretAtGapMarker(marker);
    }
  }

  protected togglePlayback(): void {
    const video = this.video()?.nativeElement;
    if (!video) {
      return;
    }
    if (video.paused) {
      void video.play();
    } else {
      video.pause();
    }
  }

  protected toggleFormattingMarks(): void {
    this.showFormattingMarks.update((v) => !v);
  }

  // ---- the usual editing tools -- Copy/Cut act on whatever's currently
  // selected in the flow (execCommand works directly on the browser's own
  // selection and, unlike the async Clipboard API, doesn't need a secure
  // context, which this dev stack often isn't over Tailscale). Now that the
  // whole flow is one real contenteditable region, a selection can
  // genuinely span text and clips together, not just within one title.
  // Paste tries the modern API first for a real clipboard read, falling
  // back to execCommand's own (more restricted) paste. ----

  protected copySelection(): void {
    document.execCommand('copy');
  }

  protected cutSelection(): void {
    document.execCommand('cut');
  }

  protected async pasteAtCaret(): Promise<void> {
    try {
      const text = await navigator.clipboard.readText();
      document.execCommand('insertText', false, text);
    } catch {
      if (!document.execCommand('paste')) {
        this.error.set('Einfügen fehlgeschlagen -- Zugriff auf die Zwischenablage verweigert.');
      }
    }
  }

  // ---- Cut/Join: structural editing driven straight by the playhead,
  // the topbar equivalent of Backspace/Enter but without needing a
  // boundary already selected first. Cut splits whichever clip the
  // playhead currently sits inside, exactly at that position, into two;
  // Join removes the boundary the playhead (or the currently selected
  // boundary) sits on, merging its neighbors. ----

  protected canCut(): boolean {
    const pos = this.positionMs();
    if (this.tagAt(pos)) {
      return false;
    }
    return this.omTiles().some((t) => pos > t.startMs && pos < t.endMs);
  }

  protected canJoin(): boolean {
    const ctx = this.caretContext();
    return !!this.tagAt(this.positionMs()) || ctx?.kind === 'title' || ctx?.kind === 'cut';
  }

  protected async cutAtPlayhead(): Promise<void> {
    const sequence = this.sequence();
    const at = this.positionMs();
    if (!sequence?.current_revision_id || !this.canCut()) {
      return;
    }
    this.error.set(null);
    try {
      // A level-2 tag is a sentence mark (a literal punctuation character
      // placed after a clip, see the Phase 3bis plan) -- defaults to "."
      // so a freshly-cut mark reads as a real character immediately,
      // rather than an empty editable span the user has to type into
      // first.
      const updated = await this.sequencesService.addTag(sequence.id, sequence.current_revision_id, at, '.', 2);
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === at && t.level === 2);
      if (newTag) {
        this.caretContext.set({ kind: 'cut', tag: newTag });
      }
    } catch {
      this.error.set('Schneiden fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected async joinAtPlayhead(): Promise<void> {
    const sequence = this.sequence();
    const ctx = this.caretContext();
    const tag = this.tagAt(this.positionMs()) ?? (ctx?.kind === 'title' || ctx?.kind === 'cut' ? ctx.tag : null);
    if (!sequence?.current_revision_id || !tag) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.deleteTag(sequence.id, sequence.current_revision_id, tag.id);
      this.sequence.set(updated);
      this.caretContext.set(null);
    } catch {
      this.error.set('Verbinden fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected derivativeUrl(derivativeId: string): string {
    const sourceId = this.source()?.id;
    return sourceId ? this.sourcesService.derivativeUrl(sourceId, derivativeId) : '';
  }

  // ---- cursor (A): the position in the sequence itself, same thing the
  // video element's own playhead shows. Only a click on an actual clip
  // moves it (seekWithinTile/onTimeUpdate) -- clicking/typing in the text
  // flow to edit structure never does. ----

  protected seekWithinTile(tile: OmTile, event: MouseEvent): void {
    const img = (event.currentTarget as HTMLElement).querySelector('img');
    const rect = (img ?? (event.currentTarget as HTMLElement)).getBoundingClientRect();
    const fraction = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    this.seekTo(Math.round(tile.startMs + fraction * (tile.endMs - tile.startMs)));
  }

  protected cursorFraction(tile: OmTile): number {
    const span = tile.endMs - tile.startMs;
    if (span <= 0) {
      return 0;
    }
    return (100 * (this.positionMs() - tile.startMs)) / span;
  }

  protected isActiveTile(tile: OmTile): boolean {
    return this.positionMs() >= tile.startMs && this.positionMs() < tile.endMs;
  }

  protected seekTo(positionMs: number): void {
    this.positionMs.set(positionMs);
    const placement = this.sequence()?.current_revision?.placements[0];
    const video = this.video()?.nativeElement;
    if (!placement || !video) {
      return;
    }
    video.currentTime = (placement.source_start + positionMs) / 1000;
  }

  protected onTimeUpdate(): void {
    const video = this.video()?.nativeElement;
    const placement = this.sequence()?.current_revision?.placements[0];
    if (!video || !placement) {
      return;
    }
    this.positionMs.set(Math.round(video.currentTime * 1000) - placement.source_start);
  }

  /** The tag already sitting at this ms position, if any -- used both for
   * Cut/Join and to build flowItems. */
  protected tagAt(ms: number): StructureTag | undefined {
    return this.sortedTags().find((t) => Math.abs(t.at - ms) < 1);
  }

  /** What a title should actually render as right now: its named style's
   * attributes (if any) with its own local override on top. */
  protected effectiveStyle(tag: StructureTag): TextStyleAttributes {
    return effectiveTextStyle(tag, this.textStyles());
  }

  /** underline and strikethrough are independent toggles but CSS only
   * takes one text-decoration value, so they're combined here rather
   * than fighting over the same template binding. */
  protected textDecorationFor(tag: StructureTag): string {
    const style = this.effectiveStyle(tag);
    const parts: string[] = [];
    if (style.underline) {
      parts.push('underline');
    }
    if (style.strikethrough) {
      parts.push('line-through');
    }
    return parts.length ? parts.join(' ') : 'none';
  }

  private isHeadingStyled(tag: StructureTag): boolean {
    const name = tag.style_id ? this.textStyles().find((s) => s.id === tag.style_id)?.name : undefined;
    return !!name && HEADING_STYLE_NAMES.has(name);
  }

  private previousParagraphTag(tag: StructureTag): StructureTag | null {
    const tags = this.sortedTags().filter((t) => t.level === HEADING_LEVEL);
    const idx = tags.findIndex((t) => t.id === tag.id);
    return idx > 0 ? tags[idx - 1] : null;
  }

  /** First-line indent, TeX-style: a heading uses its own configured
   * indent as-is (normally 0); a body paragraph that's the *first* one
   * after a heading (or the very first paragraph of the document) never
   * indents, regardless of its style's indent setting; a body paragraph
   * that directly follows *another* body paragraph (no heading between
   * them) indents by whatever its style specifies -- found live: "der
   * erste Paragraph rückt nicht ein ... dann rückt er so viel ein wie im
   * Format eines Paragraphen angegeben ist". */
  protected displayIndent(tag: StructureTag): number {
    const configured = this.effectiveStyle(tag).indent || 0;
    if (this.isHeadingStyled(tag)) {
      return configured;
    }
    const prev = this.previousParagraphTag(tag);
    if (!prev || this.isHeadingStyled(prev)) {
      return 0;
    }
    return configured;
  }

  // ---- title text: the DOM, not a reactive {{ }} binding, is the source
  // of truth for whatever's currently being typed -- see displayTitle and
  // the "persisting title text edits" block below for why. ----

  // Keyed by `at` (ms position), NOT tag id -- found live, a seemingly
  // unrelated bug (Return/promote silently not updating the side panel
  // afterward) turned out to share one root cause with this map: *every*
  // StructureTag mutation forks the revision, which regenerates the ids of
  // ALL tags in it, not just the one being edited (confirmed directly:
  // PATCHing one tag's level changed a completely different tag's id too).
  // A tag's `id` is therefore not a safe key to hold onto across an await;
  // `at` is the one property that's actually stable across a fork.
  private readonly liveTitleEdits = new Map<number, string>();
  private titleSyncTimer: ReturnType<typeof setTimeout> | null = null;

  /** Whatever's currently in the DOM for this title (the live, possibly
   * unsynced buffer) if it differs from the server, otherwise the server's
   * own value. Property bindings only touch the DOM when the bound value
   * actually changes, so once a span's live text is reflected here, an
   * unrelated re-render (e.g. a different title's own PATCH resolving)
   * becomes a no-op write for THIS span -- the classic
   * contenteditable-vs-reactive-framework trap (stomping the caret
   * mid-keystroke) this is specifically here to avoid. */
  protected displayTitle(tag: StructureTag): string {
    return this.liveTitleEdits.get(tag.at) ?? tag.title;
  }

  /** What actually goes in the span's text node. A truly empty element (no
   * text node at all -- the "Normaler Text …" placeholder is only CSS
   * ::before content, never real DOM) turned out to give the browser
   * nothing stable to anchor a caret to: verified live that clicking an
   * empty title showed the *correct* caretContext/readout, yet subsequent
   * typing landed in a completely different, unrelated paragraph (the
   * very first one in the document). A zero-width space didn't fix it
   * either -- also verified live: Gecko's real click-to-selection
   * resolution treats a zero-width-space-only text node as if it weren't
   * there and falls back to the very start of the editable region, even
   * though `caretRangeFromPoint` at that exact point geometrically finds
   * it correctly. A non-breaking space is real, visible-width content
   * Gecko (and other engines) reliably click-resolve into -- the standard
   * placeholder trick production editors use for exactly this reason.
   * Stripped back out in onFlowInput before anything is ever persisted. */
  private static readonly EMPTY_PLACEHOLDER = ' ';

  protected renderedTitle(tag: StructureTag): string {
    return this.displayTitle(tag) || SequenceViewerComponent.EMPTY_PLACEHOLDER;
  }

  protected onFlowInput(event: Event): void {
    const target = event.target as HTMLElement;
    const tagEl = target.closest<HTMLElement>('[data-tag-id]');
    const ms = tagEl ? Number(tagEl.dataset['ms']) : NaN;
    if (!tagEl || !Number.isFinite(ms) || !tagEl.isContentEditable) {
      return;
    }
    const text = (tagEl.textContent ?? '').replaceAll(SequenceViewerComponent.EMPTY_PLACEHOLDER, '');
    this.liveTitleEdits.set(ms, text);
    if (this.titleSyncTimer) {
      clearTimeout(this.titleSyncTimer);
    }
    this.titleSyncTimer = setTimeout(() => void this.syncTitleEdits(), 600);
  }

  protected onFlowFocusOut(): void {
    if (this.titleSyncTimer) {
      clearTimeout(this.titleSyncTimer);
      this.titleSyncTimer = null;
    }
    void this.syncTitleEdits();
  }

  private async syncTitleEdits(): Promise<void> {
    if (this.liveTitleEdits.size === 0) {
      return;
    }
    for (const [at, text] of [...this.liveTitleEdits]) {
      // Re-read the sequence and re-look-up the tag fresh every iteration,
      // both by the stable `at` -- an earlier iteration in this same loop
      // may already have forked the revision (regenerating every tag's id,
      // this one included, *and* current_revision_id) by the time we get
      // here; a captured-once revision id would fail the next PATCH's
      // optimistic-concurrency check.
      const sequence = this.sequence();
      if (!sequence?.current_revision_id) {
        return;
      }
      const tag = this.sortedTags().find((t) => t.at === at);
      const title = text.trim();
      if (!tag || tag.title === title) {
        if (this.liveTitleEdits.get(at) === text) {
          this.liveTitleEdits.delete(at);
        }
        continue;
      }
      this.error.set(null);
      try {
        const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, { title });
        this.sequence.set(updated);
        // Only clear the buffer if nothing newer was typed while this
        // PATCH was in flight -- otherwise the next sync picks it up.
        if (this.liveTitleEdits.get(at) === text) {
          this.liveTitleEdits.delete(at);
        }
        const ctx = this.caretContext();
        if (ctx?.kind === 'title' && ctx.tag.at === at) {
          const newTag = updated.current_revision?.tags.find((t) => t.at === at);
          if (newTag) {
            this.caretContext.set({ kind: 'title', tag: newTag });
          }
        }
      } catch {
        this.error.set('Umbenennen fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
      }
    }
  }

  // ---- the sequence's own leading title: "ein ganz normaler Text der
  // editiert werden kann" -- editable in place exactly like any paragraph
  // title, just backed by Sequence.title (via updateSequence) instead of a
  // StructureTag. Same live-buffer idea as displayTitle/liveTitleEdits
  // above, just for the one field instead of a per-tag Map. ----

  private pageTitleBuffer: string | null = null;
  private pageTitleSyncTimer: ReturnType<typeof setTimeout> | null = null;

  protected displayPageTitle(): string {
    return this.pageTitleBuffer ?? this.sequence()?.title ?? '';
  }

  protected onPageTitleInput(event: Event): void {
    this.pageTitleBuffer = (event.target as HTMLElement).textContent ?? '';
    if (this.pageTitleSyncTimer) {
      clearTimeout(this.pageTitleSyncTimer);
    }
    this.pageTitleSyncTimer = setTimeout(() => void this.syncPageTitle(), 600);
  }

  protected onPageTitleFocusOut(): void {
    if (this.pageTitleSyncTimer) {
      clearTimeout(this.pageTitleSyncTimer);
      this.pageTitleSyncTimer = null;
    }
    void this.syncPageTitle();
  }

  private async syncPageTitle(): Promise<void> {
    const sequence = this.sequence();
    const text = this.pageTitleBuffer;
    if (!sequence || text === null) {
      return;
    }
    const title = text.trim();
    if (!title || title === sequence.title) {
      if (this.pageTitleBuffer === text) {
        this.pageTitleBuffer = null;
      }
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.updateSequence(sequence.id, { title });
      this.sequence.set(updated);
      if (this.pageTitleBuffer === text) {
        this.pageTitleBuffer = null;
      }
    } catch {
      this.error.set('Titel ändern fehlgeschlagen.');
    }
  }

  // ---- caret/selection: the single source of truth is the real DOM
  // Selection, resolved on every selectionchange. Replaces the old
  // hand-maintained active/editingTagId/pendingCaretPoint/placeCaretAt
  // machinery entirely -- native caret placement is free once there's one
  // real contenteditable region. ----

  @HostListener('document:selectionchange')
  protected onSelectionChange(): void {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    if (!root || !sel || !sel.anchorNode || !root.contains(sel.anchorNode)) {
      // Selection is elsewhere (a sidebar input, nothing at all, ...) --
      // leave caretContext/clipSelection exactly as they were, same as a
      // real editor keeps showing the last selection's formatting while
      // you're typing a style name in a side panel.
      return;
    }
    if (sel.isCollapsed) {
      this.clipSelection.set([]);
      this.caretContext.set(this.resolveCaretContext(sel, root));
    } else {
      this.caretContext.set(null);
      this.clipSelection.set(this.clipsInSelection(sel, root));
    }
  }

  private resolveCaretContext(sel: Selection, root: HTMLDivElement): CaretContext {
    const node = sel.anchorNode!;
    const parentEl = node instanceof HTMLElement ? node : node.parentElement;
    const tagEl = parentEl?.closest<HTMLElement>('[data-tag-id]');
    if (tagEl && root.contains(tagEl)) {
      const tag = this.sortedTags().find((t) => t.id === tagEl.dataset['tagId']);
      if (tag) {
        return tag.level === HEADING_LEVEL ? { kind: 'title', tag } : { kind: 'cut', tag };
      }
    }
    // The caret landed directly inside a gap marker itself, not its
    // parent -- found live: clicking the very first gap in a paragraph
    // (right after a title's own real text) resolves this way, unlike a
    // gap sitting between two atomic clip/cut islands with no adjacent
    // text, which resolves to the parent container instead (next branch
    // below). The item right after THIS specific marker is simply its
    // next sibling.
    if (node instanceof HTMLElement && node.classList.contains('flow-gap') && root.contains(node)) {
      const after = node.nextElementSibling as HTMLElement | null;
      const ms = after ? Number(after.dataset['ms']) : NaN;
      if (Number.isFinite(ms)) {
        return this.resolveTagOrGapAt(ms);
      }
    }
    // The caret sits directly in a container, positioned just before
    // whichever item (clip/cut/title) comes next -- contenteditable always
    // allows this even with no text node there. Either the flow root
    // (between paragraph blocks) or, far more commonly, inside one
    // paragraph block (between its title and the first clip, or between
    // two clips/cuts). If that next item already has a tag (landing right
    // before an existing cut, not literally "inside" it via [data-tag-id])
    // resolve to that tag, not a bare gap -- found live: not handling this
    // case meant the native selectionchange that follows a programmatic
    // arrow-key step onto an existing cut silently overwrote the correct
    // caretContext this method's caller had just set, with null.
    if (node instanceof HTMLElement && (node === root || (node.classList.contains('flow-paragraph') && root.contains(node)))) {
      const after = this.elementAtChildOffset(node, sel.anchorOffset);
      const ms = after ? Number(after.dataset['ms']) : NaN;
      if (Number.isFinite(ms)) {
        return this.resolveTagOrGapAt(ms);
      }
      // Nothing comes after this position at all -- the very end of a
      // paragraph or the whole document (no next item to anchor on).
      // Found live: placing the caret past the last clip resolved to
      // null here, which onFlowBeforeInput's "typing in a bare gap
      // creates a paragraph" check silently ignored -- the Selection
      // itself landed correctly, but typing there did nothing ("Anfang
      // und Ende lassen sich immer noch nicht selektieren"). Fall back
      // to the nearest *preceding* content element's end position.
      const before = this.elementBeforeChildOffset(node, sel.anchorOffset);
      if (before?.classList.contains('flow-clip')) {
        const startMs = Number(before.dataset['ms']);
        const tile = this.omTiles().find((t) => t.startMs === startMs);
        if (tile) {
          return this.resolveTagOrGapAt(tile.endMs);
        }
      }
    }
    return null;
  }

  /** Shared by both resolveCaretContext branches above: a position that
   * already has a tag resolves to that tag (title/cut), otherwise it's a
   * bare gap. */
  private resolveTagOrGapAt(ms: number): CaretContext {
    const existing = this.tagAt(ms);
    if (existing) {
      return existing.level === HEADING_LEVEL ? { kind: 'title', tag: existing } : { kind: 'cut', tag: existing };
    }
    return { kind: 'gap', at: ms };
  }

  /** `Selection.anchorOffset` (like `Range.setStart`'s offset) indexes
   * into `childNodes` -- ALL nodes, comments included -- not `.children`.
   * Angular's `@if`/`@for`/`@switch` control-flow blocks insert comment
   * nodes as view anchors, so indexing `.children` with that offset (or
   * vice versa) silently lands on the wrong element, or no element at
   * all. Also skips `.flow-gap` markers themselves: a Range set to a gap
   * marker's own position (see onGapMarkerClick) lands exactly ON that
   * marker, which has no data-ms of its own -- verified live with a
   * headless Firefox instance driven directly: the click handler set
   * caretContext correctly, but the very next selectionchange re-resolved
   * the same position, found the marker itself (not the real clip after
   * it), got NaN, and silently overwrote the correct value with null.
   * Walks forward from the raw offset to the next actual *content*
   * element. */
  private elementAtChildOffset(parent: Element, offset: number): HTMLElement | undefined {
    const nodes = parent.childNodes;
    for (let i = offset; i < nodes.length; i++) {
      const n = nodes[i];
      if (n.nodeType === Node.ELEMENT_NODE && !(n as Element).classList.contains('flow-gap')) {
        return nodes[i] as HTMLElement;
      }
    }
    return undefined;
  }

  /** Mirror of elementAtChildOffset, searching backward -- used when
   * nothing comes after the caret's position at all (the very end of a
   * paragraph or the whole document). */
  private elementBeforeChildOffset(parent: Element, offset: number): HTMLElement | undefined {
    const nodes = parent.childNodes;
    for (let i = Math.min(offset, nodes.length) - 1; i >= 0; i--) {
      const n = nodes[i];
      if (n.nodeType === Node.ELEMENT_NODE && !(n as Element).classList.contains('flow-gap')) {
        return n as HTMLElement;
      }
    }
    return undefined;
  }

  private clipsInSelection(sel: Selection, root: HTMLDivElement): OmTile[] {
    const range = sel.getRangeAt(0);
    const tiles: OmTile[] = [];
    for (const el of root.querySelectorAll<HTMLElement>('.flow-clip')) {
      if (range.intersectsNode(el)) {
        const id = el.dataset['derivativeId'];
        const tile = id ? this.omTiles().find((t) => t.derivativeId === id) : undefined;
        if (tile) {
          tiles.push(tile);
        }
      }
    }
    return tiles;
  }

  protected isClipSelected(tile: OmTile): boolean {
    return this.clipSelection().some((t) => t.derivativeId === tile.derivativeId);
  }

  protected isCutSelected(tag: StructureTag): boolean {
    const ctx = this.caretContext();
    return !!ctx && ctx.kind === 'cut' && ctx.tag.id === tag.id;
  }

  /** Navigate: this click only seeks, nothing is "selected". Edit: a plain
   * click selects the clip itself for clip formatting (Clips und Text sind
   * gleichwertig); shift-click lets the browser's own native selection
   * extend across clips/text, picked up by onSelectionChange -- whether a
   * simple click on an atomic contenteditable=false node collapses to an
   * adjacent caret or selects the node itself differs across engines, so
   * the deterministic single-click case is set explicitly here rather
   * than inferred from that selection. */
  protected onTileClick(tile: OmTile, event: MouseEvent): void {
    if (this.effectiveMode() === 'navigate') {
      this.seekWithinTile(tile, event);
      return;
    }
    if (event.shiftKey) {
      return;
    }
    // A genuine drag spanning several clips/text can still fire a
    // trailing click in some browsers -- only force a single-clip
    // selection for a real plain click (nothing dragged); never collapse
    // an actual multi-item selection the user just made (onSelectionChange
    // already picked it up) back down to just the one clip under the
    // pointer at mouseup. Found live: "das Selektieren soll sehr intuitiv
    // gehen, wie man auch Text selektiert".
    if (window.getSelection()?.isCollapsed === false) {
      return;
    }
    // Clicking near the clip's own edge acts like clicking the adjacent
    // gap marker instead of selecting the clip.
    const el = event.currentTarget as HTMLElement;
    const rect = el.getBoundingClientRect();
    const fraction = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0.5;
    let gap: HTMLElement | null = null;
    if (fraction < CLIP_EDGE_GAP_FRACTION) {
      gap = el.previousElementSibling as HTMLElement | null;
    } else if (fraction > 1 - CLIP_EDGE_GAP_FRACTION) {
      gap = el.nextElementSibling as HTMLElement | null;
    }
    if (gap?.classList.contains('flow-gap')) {
      this.placeCaretAtGapMarker(gap);
      return;
    }
    // Found live: "Anfang und Ende lassen sich immer noch nicht
    // selektieren" -- the very first/last clip in the whole document has
    // no adjacent .flow-gap to redirect an edge click to (nothing comes
    // before the first item of a paragraph besides its title, nothing
    // comes after the last item of the last paragraph at all). Leaving
    // native click resolution in charge there silently falls back to the
    // very start of the whole editable region (same class of bug fixed
    // earlier for gap markers) -- place the caret explicitly instead.
    if (fraction > 1 - CLIP_EDGE_GAP_FRACTION && !gap) {
      this.clipSelection.set([]);
      this.placeCaretAdjacentToElement(el, 'after');
      this.caretContext.set({ kind: 'gap', at: tile.endMs });
      return;
    }
    if (fraction < CLIP_EDGE_GAP_FRACTION && !gap) {
      this.clipSelection.set([]);
      this.placeCaretAdjacentToElement(el, 'before');
      this.caretContext.set({ kind: 'gap', at: tile.startMs });
      return;
    }
    this.clipSelection.set([tile]);
    this.caretContext.set(null);
  }

  /** Places the caret directly before/after `el` within its own parent --
   * the same Range-construction placeCaretAtGapMarker already uses, just
   * anchored on an arbitrary element instead of a .flow-gap marker (for
   * document/paragraph edges where no gap marker exists at all). */
  private placeCaretAdjacentToElement(el: HTMLElement, side: 'before' | 'after'): void {
    const parent = el.parentElement;
    const root = this.flowRoot()?.nativeElement;
    if (!parent || !root) {
      return;
    }
    const idx = Array.prototype.indexOf.call(parent.childNodes, el) + (side === 'after' ? 1 : 0);
    const range = document.createRange();
    range.setStart(parent, idx);
    range.collapse(true);
    root.focus();
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
  }

  /** Native click-to-caret is precise and reliable for a title or sentence
   * mark (Phase 3bis -- a mark is genuinely editable text too now) with
   * real content (verified live, character-exact) -- only overridden for
   * an empty/placeholder one. Verified live with a headless Firefox,
   * several different ways: Gecko's own click-driven selection resolution
   * is unreliable there, consistently falling back to the very start of
   * the whole editable region (a completely different, unrelated
   * paragraph) even though the click geometrically lands exactly on the
   * right element (confirmed via caretRangeFromPoint/elementFromPoint at
   * the same coordinates) and even with a non-breaking-space placeholder
   * character giving it real, visible-width content to click on.
   * Programmatically placing the Range, the same technique already
   * proven reliable for gap markers, sidesteps it entirely. */
  protected onTitleClick(event: MouseEvent, tag: StructureTag): void {
    if (this.effectiveMode() !== 'edit' || this.displayTitle(tag)) {
      return;
    }
    const el = event.currentTarget as HTMLElement;
    el.focus();
    const range = document.createRange();
    range.selectNodeContents(el);
    range.collapse(false);
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    this.clipSelection.set([]);
    this.caretContext.set(tag.level === HEADING_LEVEL ? { kind: 'title', tag } : { kind: 'cut', tag });
  }

  /** The item (clip or cut) this gap marker sits right before -- its own
   * ms position is where a new paragraph would land. */
  protected gapMs(item: FlowItem): number {
    return item.kind === 'clip' ? item.tile.startMs : item.tag.at;
  }

  protected isGapSelected(item: FlowItem): boolean {
    const ctx = this.caretContext();
    return !!ctx && ctx.kind === 'gap' && ctx.at === this.gapMs(item);
  }

  /** The actual, reliable way to place a caret in a bare gap -- letting
   * the browser resolve an ambiguous click to "the empty space between two
   * atomic contenteditable=false islands" turned out not to work
   * consistently (found live: typing/Return between two clips still
   * didn't do anything). A dedicated marker element, explicitly placed
   * right before every clip/cut, sidesteps that entirely: on click, it
   * programmatically builds a Range at its own DOM position and focuses
   * the flow, so the native caret genuinely lands there -- everything
   * downstream (onSelectionChange, onFlowKeydown/onFlowBeforeInput) then
   * works exactly as it already does for a title. */
  protected onGapMarkerClick(event: MouseEvent): void {
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    this.placeCaretAtGapMarker(event.currentTarget as HTMLElement);
  }

  /** Shared by onGapMarkerClick (a real click on the marker itself) and
   * onTileClick's edge redirect (clicking near a clip's own left/right
   * edge -- found live: "ein Clip zu selektieren genügt, wenn man in den
   * inneren 70% klickt", i.e. the outer 15% on each side should act like
   * clicking the adjacent gap instead of selecting the clip). */
  private placeCaretAtGapMarker(marker: HTMLElement | null): void {
    const parent = marker?.parentElement;
    const after = marker?.nextElementSibling as HTMLElement | null;
    const root = this.flowRoot()?.nativeElement;
    if (!marker || !parent || !after || !root) {
      return;
    }
    const ms = Number(after.dataset['ms']);
    if (!Number.isFinite(ms)) {
      return;
    }
    const existing = this.tagAt(ms);
    this.clipSelection.set([]);
    if (existing) {
      // Already occupied -- found live: leaving the native Selection
      // wherever the browser's own click resolution put it (inside this
      // very marker span, a contenteditable=false childless element with
      // no line box) meant caretContext correctly tracked "at the title"
      // while the real caret rendered at ~0px height, invisible. Place it
      // explicitly at the start of the existing tag's own text instead,
      // same mechanism arrow-key stepping already relies on.
      this.caretContext.set(existing.level === HEADING_LEVEL ? { kind: 'title', tag: existing } : { kind: 'cut', tag: existing });
      this.placeCaretAtStartOfTitle(existing.id);
      return;
    }
    // Range.setStart's offset indexes into childNodes (comments included,
    // Angular's @for/@switch anchors among them), not .children -- found
    // live: indexing .children here was the actual reason the caret never
    // landed where this marker was clicked.
    const idx = Array.prototype.indexOf.call(parent.childNodes, marker);
    const range = document.createRange();
    range.setStart(parent, idx);
    range.collapse(true);
    root.focus();
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    this.caretContext.set({ kind: 'gap', at: ms });
  }

  // ---- navigate mode: the cursor handle itself is a draggable scrubber.
  // Listeners live on `document`, not on the handle element itself: the
  // handle only exists inside whichever clip is currently "active"
  // (`@if (isActiveTile(tile))` in the template), so the moment a drag
  // crosses into a different clip -- i.e. the normal case of scrubbing
  // across more than one clip or line -- Angular destroys that exact DOM
  // node and creates a new one elsewhere. Pointer capture or listeners
  // bound to the old node would silently stop receiving events right
  // there, breaking the drag at every clip/line boundary; elementFromPoint
  // from document-level events has no such dependency. ----

  private readonly boundDocPointerMove = (event: PointerEvent) => this.onDocumentPointerMove(event);
  private readonly boundDocPointerUp = (event: PointerEvent) => this.onDocumentPointerUp(event);

  protected onCursorPointerDown(event: PointerEvent): void {
    if (this.effectiveMode() !== 'navigate') {
      return;
    }
    // preventDefault on pointerdown both stops the browser's native
    // text/image selection from starting -- dragging the handle was
    // highlighting every clip it passed over, since an <img> is
    // selectable/draggable by default -- and, per the Pointer Events spec,
    // suppresses this gesture's compatibility mouse events (mousedown/up,
    // click), so releasing over a clip doesn't *also* fire that clip's own
    // click-to-seek with a different, less precise position.
    event.preventDefault();
    event.stopPropagation();
    this.dragging = true;
    document.addEventListener('pointermove', this.boundDocPointerMove);
    document.addEventListener('pointerup', this.boundDocPointerUp, { once: true });
  }

  private onDocumentPointerMove(event: PointerEvent): void {
    if (!this.dragging) {
      return;
    }
    event.preventDefault();
    this.seekAtClientPoint(event.clientX, event.clientY);
  }

  private onDocumentPointerUp(event: PointerEvent): void {
    this.dragging = false;
    document.removeEventListener('pointermove', this.boundDocPointerMove);
    this.seekAtClientPoint(event.clientX, event.clientY);
  }

  private seekAtClientPoint(clientX: number, clientY: number): void {
    const el = document.elementFromPoint(clientX, clientY);
    const tileEl = (el as HTMLElement | null)?.closest<HTMLElement>('.flow-clip');
    const derivativeId = tileEl?.dataset['derivativeId'];
    const tile = derivativeId ? this.omTiles().find((t) => t.derivativeId === derivativeId) : undefined;
    if (!tile || !tileEl) {
      return;
    }
    const rect = tileEl.getBoundingClientRect();
    const fraction = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    this.seekTo(Math.round(tile.startMs + fraction * (tile.endMs - tile.startMs)));
  }

  // ---- edit mode: the keyboard IS the editor, same as any text editor.
  // Bound directly on the flow element (not document-level) so it never
  // fires while focus is in a sidebar field like the style-name input. ----

  protected onFlowKeydown(event: KeyboardEvent): void {
    const ctx = this.caretContext();
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      if (this.handleArrowStep(event.key === 'ArrowRight' ? 1 : -1)) {
        event.preventDefault();
      }
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (this.handleArrowLineStep(event.key === 'ArrowDown' ? 1 : -1)) {
        event.preventDefault();
      }
      return;
    }
    if (event.key === 'Backspace') {
      // A sentence mark (ctx.kind==='cut') is genuinely editable text now,
      // same as a title (Phase 3bis -- level=2 is formatting/markup, a
      // literal punctuation character, not an atomic structural boundary)
      // -- treated identically here.
      if (ctx?.kind === 'title' || ctx?.kind === 'cut') {
        const sel = document.getSelection();
        if (sel?.isCollapsed && sel.anchorOffset === 0) {
          event.preventDefault();
          if (this.effectiveMode() === 'edit') {
            void this.setLevel(0);
          }
        }
        return;
      }
      // Never let the browser delete an atomic clip node directly,
      // navigate peek or not -- a clip is a real video scene, not
      // arbitrary deletable content.
      event.preventDefault();
      return;
    }
    if (event.key === 'Delete') {
      // The forward-delete mirror of Backspace above -- found live: "auf
      // der letzten Position [eines Paragraphen] ein Delete machen, dass
      // dann der Paragraphenumbruch verschwindet und es wieder ein
      // Paragraph wird". Only triggers at the very END of the current
      // title/mark's own text (not offset 0 -- Delete conventionally
      // deletes forward, it shouldn't hijack "delete this tag's first
      // character" the way Backspace legitimately owns offset 0).
      if (ctx?.kind === 'title' || ctx?.kind === 'cut') {
        const sel = document.getSelection();
        const textLength = (sel?.anchorNode?.textContent ?? '').length;
        if (sel?.isCollapsed && sel.anchorOffset >= textLength) {
          event.preventDefault();
          if (this.effectiveMode() === 'edit') {
            void this.mergeNextParagraphIfAny(ctx.tag);
          }
        }
        return;
      }
      event.preventDefault();
      return;
    }
    if (event.key === 'Enter') {
      // A title never gets a literal newline inside its own text -- it
      // stays one line, same as today; a title's text has no sub-position
      // timestamp, so splitting it into two tags mid-string isn't
      // well-defined. But Return has to do *something* while typing, same
      // as any real editor -- found live: "ich kann jetzt schon editieren
      // aber ein RETURN macht noch keine Linebreak". The well-defined
      // equivalent here: start a new paragraph right after this one, at
      // the position of its own next clip (promoting an existing fine cut
      // there to a paragraph, or creating a fresh tag if that position is
      // still bare) -- not a true mid-sentence split, but it gives the
      // expected "press Return, get a new line to type into".
      event.preventDefault();
      if (this.effectiveMode() !== 'edit') {
        return;
      }
      if (ctx?.kind === 'gap') {
        if (this.pendingGapCreation !== ctx.at && this.canCreateTagAt(ctx.at)) {
          this.pendingGapCreation = ctx.at;
          void this.createParagraphAt(ctx.at, '');
        }
      } else if (ctx?.kind === 'cut') {
        // The caret sits right on an existing fine cut (not a bare gap) --
        // found live: "das Return geht immer noch nicht, wenn der Cursor
        // zwischen zwei Clips steht" turned out to be this exact case,
        // completely unhandled before. Promote it to a paragraph, same as
        // landing on one via nextTileAfter below.
        void this.promoteToParagraph(ctx.tag);
      } else if (ctx?.kind === 'title') {
        const next = this.nextTileAfter(ctx.tag);
        const existing = next ? this.tagAt(next.startMs) : undefined;
        if (next) {
          if (existing) {
            void this.promoteToParagraph(existing);
          } else {
            void this.createParagraphAt(next.startMs, '');
          }
        }
      }
    }
  }

  /** The clip immediately following this tag's own position -- the only
   * well-defined "right after this paragraph" position, since a new
   * StructureTag can only land exactly on an existing clip's start.
   * Briefly tried walking to the paragraph's true *last* clip instead
   * (reasoning a long paragraph's "end" was more intuitive), but verified
   * live with a headless Firefox that this makes Return jump across
   * however many clips the paragraph happens to span -- confusing and
   * unpredictable for anything but a single-clip paragraph. Splitting
   * right after the title's own clip, the way a real editor splits a
   * paragraph at the cursor, is the version that actually reads as "press
   * Return, get a line break right here". */
  private nextTileAfter(tag: StructureTag): OmTile | null {
    const tiles = this.omTiles();
    const idx = tiles.findIndex((t) => t.startMs === tag.at);
    return idx >= 0 && idx + 1 < tiles.length ? tiles[idx + 1] : null;
  }

  /** Return hit right after a paragraph that already has a fine cut at its
   * very next clip: promote that cut to a full paragraph instead of trying
   * to add a second tag at the same position. */
  /** Clears any pending debounced title/mark edit (see liveTitleEdits)
   * *before* a structural mutation (level change, new tag) touches the
   * same revision -- found live: typing/arrow/backspace right before
   * Return on a mark left the side panel permanently blank afterward,
   * even though the backend always ended up correct. The two were racing:
   * syncTitleEdits's own debounced PATCH could still be in flight (or
   * about to fire) when the structural PATCH fired right after it,
   * forking the revision out from under whichever one lost the race. */
  private async flushPendingTitleSync(): Promise<void> {
    if (this.titleSyncTimer) {
      clearTimeout(this.titleSyncTimer);
      this.titleSyncTimer = null;
    }
    await this.syncTitleEdits();
  }

  private async promoteToParagraph(tag: StructureTag): Promise<void> {
    await this.flushPendingTitleSync();
    // Re-resolve by `at` now that the flush above may have forked the
    // revision (and so regenerated this tag's id) -- never trust the
    // `tag` reference passed in past this point.
    const current = this.sortedTags().find((t) => t.at === tag.at) ?? tag;
    // Already a paragraph (Return landed right next to an existing one,
    // not a fine cut) -- found live, via the full gap-type-Enter-type
    // chain: an unnecessary no-op PATCH round trip here left the caret
    // stuck nowhere typeable afterward. Just move into it directly.
    if (current.level === HEADING_LEVEL) {
      this.caretContext.set({ kind: 'title', tag: current });
      setTimeout(() => this.placeCaretAtEndOfTitle(current.id), 0);
      return;
    }
    const sequence = this.sequence();
    if (!sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, current.id, {
        level: HEADING_LEVEL,
      });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === current.at);
      if (newTag) {
        this.caretContext.set({ kind: 'title', tag: newTag });
        // A plain queueMicrotask (used everywhere else this pattern
        // appears) isn't late enough here specifically: promoting a mark
        // mid-paragraph *splits* that paragraph into two separate
        // .flow-paragraph blocks, a bigger DOM restructuring than the
        // simpler "add one item" cases elsewhere. Verified live: the
        // microtask ran before Angular had actually finished re-rendering,
        // so placeCaretAtEndOfTitle's querySelector found nothing (or a
        // stale node), and the browser silently fell back the caret to an
        // unrelated position -- a plain setTimeout(0) yields to the
        // browser's render pipeline first.
        setTimeout(() => this.placeCaretAtEndOfTitle(newTag.id), 0);
      }
    } catch {
      this.error.set('Ändern fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  /** Delete at the end of a title/mark's own text -- see onFlowKeydown's
   * 'Delete' branch. Only acts when the very next *tagged* position
   * (skipping any untagged clips still part of this same paragraph) is
   * another paragraph start -- a following mark, or no tag at all (plain
   * clips), means there's no paragraph boundary here to remove, so this
   * is a no-op (same conservative fallback as the atomic-clip protection
   * right above it). */
  private async mergeNextParagraphIfAny(currentTag: StructureTag): Promise<void> {
    await this.flushPendingTitleSync();
    const current = this.sortedTags().find((t) => t.at === currentTag.at) ?? currentTag;
    const tiles = this.omTiles();
    const idx = tiles.findIndex((t) => t.startMs === current.at);
    if (idx === -1) {
      return;
    }
    let nextTag: StructureTag | undefined;
    for (let i = idx + 1; i < tiles.length; i++) {
      const found = this.tagAt(tiles[i].startMs);
      if (found) {
        nextTag = found;
        break;
      }
    }
    if (!nextTag || nextTag.level !== HEADING_LEVEL) {
      return;
    }
    const sequence = this.sequence();
    if (!sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.deleteTag(sequence.id, sequence.current_revision_id, nextTag.id);
      this.sequence.set(updated);
      const refreshed = updated.current_revision?.tags.find((t) => t.at === current.at);
      if (refreshed) {
        this.caretContext.set(
          refreshed.level === HEADING_LEVEL ? { kind: 'title', tag: refreshed } : { kind: 'cut', tag: refreshed },
        );
        setTimeout(() => this.placeCaretAtEndOfTitle(refreshed.id), 0);
      }
    } catch {
      this.error.set('Ändern fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  /** The ms position a paragraph is currently being created at, if any --
   * createParagraphAt is async (one API round trip), and caretContext only
   * flips from 'gap' to 'title' once it resolves. Found live by actually
   * typing several characters fast into a gap: every keystroke that landed
   * before the first one's round trip completed still saw caretContext as
   * 'gap' and tried to create a *second*, competing paragraph at the exact
   * same position -- only one survived, with the wrong character. This
   * guard (plus gapTypeBuffer below) makes every keystroke after the first
   * queue up instead of racing a duplicate creation. */
  private pendingGapCreation: number | null = null;
  private gapTypeBuffer = '';

  /** Typing the very first character into a bare gap both creates the
   * paragraph tag *and* inserts that character in one motion -- "just
   * start typing" rather than requiring an explicit Enter first. */
  protected onFlowBeforeInput(event: InputEvent): void {
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    const ctx = this.caretContext();
    if (ctx?.kind === 'gap' && event.inputType === 'insertText' && event.data) {
      event.preventDefault();
      // The absolute end of the document (no tile after it at all) has
      // no valid position to anchor a new tag to -- the backend's own
      // hierarchy invariant requires every tag strictly *before* the
      // sequence end, found live the hard way: typing there created a
      // tag exactly at the sequence's own length, breaking every
      // subsequent GET of this sequence (HierarchyError, 500) until
      // fixed by hand via the API.
      if (!this.canCreateTagAt(ctx.at)) {
        return;
      }
      if (this.pendingGapCreation === ctx.at) {
        this.gapTypeBuffer += event.data;
        return;
      }
      this.pendingGapCreation = ctx.at;
      this.gapTypeBuffer = '';
      void this.createParagraphAt(ctx.at, event.data);
    }
  }

  /** See onFlowBeforeInput's guard above -- shared with setLevel's gap
   * branch (Enter on a bare gap creates a paragraph the same way). */
  private canCreateTagAt(ms: number): boolean {
    const length = this.sequence()?.current_revision?.length;
    return length === undefined || length === null || ms < length;
  }

  private async createParagraphAt(at: number, initialText: string): Promise<void> {
    const sequence = this.sequence();
    if (!sequence?.current_revision_id) {
      this.pendingGapCreation = null;
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.addTag(sequence.id, sequence.current_revision_id, at, initialText, HEADING_LEVEL);
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === at && t.level === HEADING_LEVEL);
      if (newTag) {
        const buffered = this.gapTypeBuffer;
        this.gapTypeBuffer = '';
        if (buffered) {
          this.liveTitleEdits.set(newTag.at, initialText + buffered);
          if (this.titleSyncTimer) {
            clearTimeout(this.titleSyncTimer);
          }
          this.titleSyncTimer = setTimeout(() => void this.syncTitleEdits(), 600);
        }
        this.caretContext.set({ kind: 'title', tag: newTag });
        queueMicrotask(() => this.placeCaretAtEndOfTitle(newTag.id));
      }
    } catch {
      this.error.set('Anlegen fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    } finally {
      this.pendingGapCreation = null;
    }
  }

  /** Moves the native caret to the end of a title span's text -- used
   * after creating a brand-new paragraph (via Enter or by typing directly
   * into a gap) so continued typing appends naturally. */
  private placeCaretAtEndOfTitle(tagId: string): void {
    this.placeCaretInTitle(tagId, false);
  }

  private placeCaretAtStartOfTitle(tagId: string): void {
    this.placeCaretInTitle(tagId, true);
  }

  private placeCaretInTitle(tagId: string, atStart: boolean): void {
    const root = this.flowRoot()?.nativeElement;
    const el = root?.querySelector<HTMLElement>(`[data-tag-id="${tagId}"]`);
    if (!el) {
      return;
    }
    el.focus();
    const range = document.createRange();
    // Found live: placing the boundary as (el, 0/childNodes.length) via
    // selectNodeContents+collapse -- an *element*-offset boundary -- made
    // the very next ArrowRight/ArrowLeft press a no-op (Gecko needs one
    // keypress just to resolve an element-offset boundary into a concrete
    // text position before a second press actually moves the caret; also
    // broke handleArrowStep's atEnd/atStart check, which compares
    // anchorOffset against a *character* count, but anchorOffset on an
    // element boundary is a *childNode* index, basically always 0 or 1).
    // Target the real text node directly when there is one.
    const textNode = el.firstChild && el.firstChild.nodeType === Node.TEXT_NODE ? (el.firstChild as Text) : null;
    if (textNode) {
      range.setStart(textNode, atStart ? 0 : textNode.length);
    } else {
      range.setStart(el, 0);
    }
    range.collapse(true);
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
  }

  /** Arrow-key stepping across the flow -- found live: a long run of
   * contenteditable=false clips (atomic islands so Backspace can never
   * delete one by accident) gets skipped entirely in a single keypress by
   * native browser caret movement, which treats a whole contiguous
   * non-editable run as one stop. Not "von Zwischenraum zu Zwischenraum"
   * (one gap at a time) the clip=word model calls for -- confirmed live,
   * ArrowRight jumped clean across ~230 seconds and a dozen+ clips in one
   * press. Within a title's own text this is left completely alone
   * (native letter-by-letter movement already works correctly, verified
   * live); only the edge cases where a native step would otherwise cross
   * the clip run are intercepted. Returns false (let native handle it)
   * when nothing needs overriding. */
  private handleArrowStep(direction: 1 | -1): boolean {
    const ctx = this.caretContext();
    if (!ctx) {
      return false;
    }
    // A sentence mark (ctx.kind==='cut') is genuinely editable text now,
    // same as a title (Phase 3bis) -- native character-level movement
    // within its own text is left alone the same way.
    if (ctx.kind === 'title' || ctx.kind === 'cut') {
      const sel = document.getSelection();
      if (!sel?.isCollapsed) {
        return false;
      }
      const textLength = (sel.anchorNode?.textContent ?? '').length;
      const atEnd = direction === 1 && sel.anchorOffset >= textLength;
      const atStart = direction === -1 && sel.anchorOffset === 0;
      if (!atEnd && !atStart) {
        return false;
      }
    }
    const currentMs = ctx.kind === 'gap' ? ctx.at : ctx.tag.at;
    const tiles = this.omTiles();
    const idx = tiles.findIndex((t) => t.startMs === currentMs);
    const targetIdx = idx + direction;
    if (idx === -1 || targetIdx < 0 || targetIdx >= tiles.length) {
      return false;
    }
    return this.placeCaretAtStepTarget(tiles[targetIdx].startMs, direction);
  }

  /** ArrowDown/ArrowUp while the caret sits in a bare gap -- found live:
   * "es soll möglich sein, mit dem Cursor nach unten in die untere Zeile zu
   * springen und dort zwischen zwei Clips zu sein". Native vertical caret
   * movement has no real notion of "the next row of atomic islands" here,
   * so this resolves it geometrically: every gap marker's own
   * getBoundingClientRect() already tells us exactly which visual row it's
   * on (clips can wrap at different widths/heights, so a fixed
   * line-height guess would be unreliable) -- find the nearest row
   * strictly above/below the current one, then the gap on that row whose
   * horizontal center is closest to the current one, and place the caret
   * there via the same logic a direct click on that marker already uses.
   * Left alone whenever the caret is inside a title/cut's own running
   * text (native up/down movement there is unaffected by this). */
  private handleArrowLineStep(direction: 1 | -1): boolean {
    const ctx = this.caretContext();
    if (!ctx || ctx.kind !== 'gap') {
      return false;
    }
    const root = this.flowRoot()?.nativeElement;
    const currentGap = this.gapMarkerBeforeMs(ctx.at);
    if (!root || !currentGap) {
      return false;
    }
    const currentRect = currentGap.getBoundingClientRect();
    const currentX = currentRect.left + currentRect.width / 2;
    const currentTop = Math.round(currentRect.top);
    const allGaps = Array.from(root.querySelectorAll<HTMLElement>('.flow-gap'));
    const EPS = 2;
    let targetTop: number | null = null;
    for (const gap of allGaps) {
      const top = Math.round(gap.getBoundingClientRect().top);
      if (direction === 1 && top > currentTop + EPS) {
        targetTop = targetTop === null ? top : Math.min(targetTop, top);
      } else if (direction === -1 && top < currentTop - EPS) {
        targetTop = targetTop === null ? top : Math.max(targetTop, top);
      }
    }
    if (targetTop === null) {
      return false;
    }
    let best: HTMLElement | null = null;
    let bestDist = Infinity;
    for (const gap of allGaps) {
      const rect = gap.getBoundingClientRect();
      if (Math.abs(Math.round(rect.top) - targetTop) > EPS) {
        continue;
      }
      const dist = Math.abs(rect.left + rect.width / 2 - currentX);
      if (dist < bestDist) {
        bestDist = dist;
        best = gap;
      }
    }
    if (!best) {
      return false;
    }
    this.placeCaretAtGapMarker(best);
    return true;
  }

  /** The `.flow-gap` marker immediately before the item at this ms -- the
   * same marker a direct click on it would hit. */
  private gapMarkerBeforeMs(ms: number): HTMLElement | null {
    const root = this.flowRoot()?.nativeElement;
    const itemEl = root?.querySelector<HTMLElement>(`[data-ms="${ms}"]`);
    const prev = itemEl?.previousElementSibling as HTMLElement | null;
    return prev?.classList.contains('flow-gap') ? prev : null;
  }

  private placeCaretAtStepTarget(ms: number, direction: 1 | -1): boolean {
    const root = this.flowRoot()?.nativeElement;
    const el = root?.querySelector<HTMLElement>(`[data-ms="${ms}"]`);
    const parent = el?.parentElement;
    if (!root || !el || !parent) {
      return false;
    }
    const existing = this.tagAt(ms);
    this.clipSelection.set([]);
    if (existing?.level === HEADING_LEVEL) {
      this.caretContext.set({ kind: 'title', tag: existing });
      queueMicrotask(() =>
        direction === 1 ? this.placeCaretAtStartOfTitle(existing.id) : this.placeCaretAtEndOfTitle(existing.id),
      );
      return true;
    }
    const idx = Array.prototype.indexOf.call(parent.childNodes, el);
    const range = document.createRange();
    range.setStart(parent, idx);
    range.collapse(true);
    root.focus();
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    this.caretContext.set(existing ? { kind: 'cut', tag: existing } : { kind: 'gap', at: ms });
    return true;
  }

  @HostListener('document:keydown', ['$event'])
  protected onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Meta') {
      this.metaHeld.set(true);
    }
  }

  @HostListener('document:keyup', ['$event'])
  protected onKeyup(event: KeyboardEvent): void {
    if (event.key === 'Meta') {
      this.metaHeld.set(false);
    }
  }

  // Cmd released while the window itself lost focus (alt-tab etc.) never
  // fires keyup -- without this, the temporary navigate peek could get
  // stuck on.
  @HostListener('window:blur')
  protected onWindowBlur(): void {
    this.metaHeld.set(false);
  }

  // Found live: "das Setzen des Textcursors und Selektieren von Clips
  // funktioniert nicht" turned out not to be a click-handling bug at all --
  // the OS can swallow a Cmd+<key> combo (Cmd+C to copy, Cmd+Tab, the
  // browser's own Cmd+T, ...) before the page's own keyup for "Meta" ever
  // fires, since the OS/browser chrome consumed the key entirely. metaHeld
  // then stays stuck true forever with no window blur involved either, so
  // *every* later click silently stayed in the navigate peek. Every
  // pointer move's event.metaKey carries the key's actual, current state
  // straight from the OS, so resyncing here self-heals within one mouse
  // move and can't desync the same way again.
  @HostListener('document:pointermove', ['$event'])
  protected onGlobalPointerMove(event: PointerEvent): void {
    if (event.metaKey !== this.metaHeld()) {
      this.metaHeld.set(event.metaKey);
    }
  }

  protected adjustZoom(delta: number): void {
    this.zoom.set(this.clampZoom(this.zoom() + delta));
  }

  protected zoomPercent(): number {
    return Math.round(this.zoom() * 100);
  }

  private clampZoom(value: number): number {
    return Math.round(Math.min(2, Math.max(0.5, value)) * 100) / 100;
  }

  /** The two usual document-viewer zoom presets. Both need the *natural*
   * (unzoomed) size: a CSS-zoomed element's own geometry (clientWidth,
   * scrollHeight, getBoundingClientRect) already reports the zoomed
   * pixels, not the logical ones, so a measured height has to be divided
   * back out by the current zoom first. */
  protected fitWidth(): void {
    const scrollEl = this.pageScroll()?.nativeElement;
    if (!scrollEl) {
      return;
    }
    const available = scrollEl.clientWidth - 32;
    this.zoom.set(this.clampZoom(available / PAGE_WIDTH_PX));
  }

  protected fitPage(): void {
    const scrollEl = this.pageScroll()?.nativeElement;
    if (!scrollEl) {
      return;
    }
    const widthRatio = (scrollEl.clientWidth - 32) / PAGE_WIDTH_PX;
    const heightRatio = (scrollEl.clientHeight - 32) / PAGE_HEIGHT_PX;
    this.zoom.set(this.clampZoom(Math.min(widthRatio, heightRatio)));
  }

  protected async setLevel(newLevel: number): Promise<void> {
    const ctx = this.caretContext();
    const sequence = this.sequence();
    if (!ctx || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      if (ctx.kind === 'gap') {
        if (newLevel === 0 || !this.canCreateTagAt(ctx.at)) {
          return;
        }
        // Blank and un-styled on purpose: a new paragraph starts as plain
        // "Normal Text", not a heading -- the caller types into it right
        // away and can apply a heading-looking style afterwards, same as
        // any real editor's "change paragraph style".
        const updated = await this.sequencesService.addTag(sequence.id, sequence.current_revision_id, ctx.at, '', newLevel);
        this.sequence.set(updated);
        const newTag = updated.current_revision?.tags.find((t) => t.at === ctx.at && t.level === newLevel);
        if (newTag) {
          this.caretContext.set(newLevel === HEADING_LEVEL ? { kind: 'title', tag: newTag } : { kind: 'cut', tag: newTag });
          if (newLevel === HEADING_LEVEL) {
            queueMicrotask(() => this.placeCaretAtEndOfTitle(newTag.id));
          }
        }
      } else if (newLevel === 0) {
        const updated = await this.sequencesService.deleteTag(sequence.id, sequence.current_revision_id, ctx.tag.id);
        this.sequence.set(updated);
        this.caretContext.set(null);
      } else {
        const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, ctx.tag.id, {
          level: newLevel,
        });
        this.sequence.set(updated);
        const newTag = updated.current_revision?.tags.find((t) => t.at === ctx.tag.at);
        if (newTag) {
          this.caretContext.set(newLevel === HEADING_LEVEL ? { kind: 'title', tag: newTag } : { kind: 'cut', tag: newTag });
        }
      }
    } catch {
      this.error.set('Ändern fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  // ---- formatting: a style assignment plus a local override merged on
  // top of it (see effectiveTextStyle) -- every control below writes just
  // one of the two, never replaces the whole style object. ----

  private activeTextTag(): StructureTag | null {
    const ctx = this.caretContext();
    return ctx && ctx.kind === 'title' ? ctx.tag : null;
  }

  protected activeStyleId(): string | null {
    return this.activeTextTag()?.style_id ?? null;
  }

  protected activeAttr(key: 'bold' | 'italic' | 'underline' | 'strikethrough'): boolean {
    const tag = this.activeTextTag();
    return tag ? !!this.effectiveStyle(tag)[key] : false;
  }

  protected activeSize(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).size ?? 16) : 16;
  }

  protected activeIndent(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).indent ?? 0) : 0;
  }

  protected activeLineSpacing(): number {
    return this.activeTextTag()
      ? (this.effectiveStyle(this.activeTextTag()!).lineSpacing ?? DEFAULT_LINE_SPACING_PT)
      : DEFAULT_LINE_SPACING_PT;
  }

  protected activeLetterSpacing(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).letterSpacing ?? 0) : 0;
  }

  protected activeWordSpacing(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).wordSpacing ?? 0) : 0;
  }

  protected activeColor(): string {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).color ?? this.colorPalette[0]) : this.colorPalette[0];
  }

  protected activeHighlightColor(): string {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).highlightColor ?? '') : '';
  }

  private async setLocalStyle(patch: TextStyleAttributes): Promise<void> {
    const tag = this.activeTextTag();
    const sequence = this.sequence();
    if (!tag || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, {
        style: patch,
      });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === tag.at);
      if (newTag) {
        this.caretContext.set({ kind: 'title', tag: newTag });
      }
    } catch {
      this.error.set('Formatieren fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected toggleBold(): void {
    const tag = this.activeTextTag();
    if (tag) {
      void this.setLocalStyle({ bold: !this.effectiveStyle(tag).bold });
    }
  }

  protected toggleItalic(): void {
    const tag = this.activeTextTag();
    if (tag) {
      void this.setLocalStyle({ italic: !this.effectiveStyle(tag).italic });
    }
  }

  protected toggleUnderline(): void {
    const tag = this.activeTextTag();
    if (tag) {
      void this.setLocalStyle({ underline: !this.effectiveStyle(tag).underline });
    }
  }

  protected toggleStrikethrough(): void {
    const tag = this.activeTextTag();
    if (tag) {
      void this.setLocalStyle({ strikethrough: !this.effectiveStyle(tag).strikethrough });
    }
  }

  protected onHighlightColorInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    void this.setLocalStyle({ highlightColor: value || null } as unknown as TextStyleAttributes);
  }

  protected clearHighlightColor(): void {
    void this.setLocalStyle({ highlightColor: null } as unknown as TextStyleAttributes);
  }

  protected setAlign(align: 'left' | 'center' | 'right' | 'justify'): void {
    void this.setLocalStyle({ align });
  }

  protected adjustSize(delta: number): void {
    void this.setLocalStyle({ size: Math.min(48, Math.max(10, this.activeSize() + delta)) });
  }

  protected adjustIndent(delta: number): void {
    void this.setLocalStyle({ indent: Math.min(160, Math.max(0, this.activeIndent() + delta)) });
  }

  protected adjustLineSpacing(delta: number): void {
    const next = Math.round(Math.min(40, Math.max(0, this.activeLineSpacing() + delta)));
    void this.setLocalStyle({ lineSpacing: next });
  }

  protected adjustLetterSpacing(delta: number): void {
    const next = Math.round(Math.min(10, Math.max(-2, this.activeLetterSpacing() + delta)) * 10) / 10;
    void this.setLocalStyle({ letterSpacing: next });
  }

  protected adjustWordSpacing(delta: number): void {
    const next = Math.round(Math.min(20, Math.max(-4, this.activeWordSpacing() + delta)) * 10) / 10;
    void this.setLocalStyle({ wordSpacing: next });
  }

  protected onColorInput(event: Event): void {
    void this.setLocalStyle({ color: (event.target as HTMLInputElement).value });
  }

  protected cycleFont(): void {
    const tag = this.activeTextTag();
    const current = tag ? this.effectiveStyle(tag).font ?? this.fontChoices[0] : this.fontChoices[0];
    const idx = this.fontChoices.indexOf(current);
    void this.setLocalStyle({ font: this.fontChoices[(idx + 1) % this.fontChoices.length] });
  }

  protected onStyleSelectChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    void this.setStyleId(value === '' ? null : value);
  }

  private async setStyleId(styleId: string | null): Promise<void> {
    const tag = this.activeTextTag();
    const sequence = this.sequence();
    if (!tag || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, {
        style_id: styleId,
      });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === tag.at);
      if (newTag) {
        this.caretContext.set({ kind: 'title', tag: newTag });
      }
    } catch {
      this.error.set('Style zuweisen fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  /** "Aktuelle Formatierung in den Style übernehmen": pushes this
   * paragraph's current effective (already-merged) attributes into the
   * shared style it references, then clears its own local override --
   * it now matches the style exactly, and so does every other paragraph
   * using it, from this point on. */
  protected async applyFormattingToStyle(): Promise<void> {
    const tag = this.activeTextTag();
    const sequence = this.sequence();
    if (!tag?.style_id || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      await this.sequencesService.updateStyle(sequence.id, tag.style_id, { attributes: this.effectiveStyle(tag) });
      const clearOverride = Object.fromEntries(Object.keys(tag.style).map((k) => [k, null])) as TextStyleAttributes;
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, {
        style: clearOverride,
      });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === tag.at);
      if (newTag) {
        this.caretContext.set({ kind: 'title', tag: newTag });
      }
    } catch {
      this.error.set('Style aktualisieren fehlgeschlagen.');
    }
  }

  protected onNewStyleNameInput(event: Event): void {
    this.newStyleName.set((event.target as HTMLInputElement).value);
  }

  /** The other direction: turns this paragraph's current formatting into
   * a brand-new named style, assigns it, and clears the local override
   * the same way applyFormattingToStyle does -- it's now defined by the
   * style, not by an override that happens to match it. */
  protected async saveAsNewStyle(): Promise<void> {
    const tag = this.activeTextTag();
    const sequence = this.sequence();
    const name = this.newStyleName().trim();
    if (!tag || !sequence?.current_revision_id || !name) {
      return;
    }
    this.error.set(null);
    try {
      const style = await this.sequencesService.createStyle(sequence.id, 'text', name, this.effectiveStyle(tag));
      const clearOverride = Object.fromEntries(Object.keys(tag.style).map((k) => [k, null])) as TextStyleAttributes;
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, {
        style_id: style.id,
        style: clearOverride,
      });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === tag.at);
      if (newTag) {
        this.caretContext.set({ kind: 'title', tag: newTag });
      }
      this.newStyleName.set('');
    } catch {
      this.error.set('Style speichern fehlgeschlagen.');
    }
  }

  // ---- clip formatting: the exact same model as text (a named style plus
  // a local override), just backed by a sequence-scoped Feature instead
  // of a StructureTag -- "Clips und Text sind gleichwertig". A Feature
  // isn't part of a revision, so none of this forks one or needs
  // expected_revision_id; it just reloads the sequence to pick up the
  // change (Feature/style routes return only the one row, not a full
  // sequence like the tag routes do). ----

  private async refreshSequence(): Promise<void> {
    this.sequence.set(await this.sequencesService.get(this.sequenceId));
  }

  private clipRange(): { start: number; end: number } | null {
    const tiles = this.clipSelection();
    if (tiles.length === 0) {
      return null;
    }
    const sorted = [...tiles].sort((a, b) => a.startMs - b.startMs);
    return { start: sorted[0].startMs, end: sorted[sorted.length - 1].endMs };
  }

  /** Only an exact range match counts as "this selection's own feature" --
   * v1 doesn't merge/split overlapping ranges, same simplification the
   * M4 plan called for. */
  protected activeFeature(): Feature | null {
    const range = this.clipRange();
    const sequence = this.sequence();
    if (!range || !sequence) {
      return null;
    }
    return sequence.features.find((f) => f.start === range.start && f.end === range.end) ?? null;
  }

  protected clipEffectiveStyle(): ClipStyleAttributes {
    return effectiveClipStyle(this.activeFeature() ?? undefined, this.clipStyles());
  }

  protected activeClipStyleId(): string | null {
    return this.activeFeature()?.style_id ?? null;
  }

  protected activeClipSize(): number {
    return this.clipEffectiveStyle().size ?? 42;
  }

  protected activeClipIndent(): number {
    return this.clipEffectiveStyle().indent ?? 0;
  }

  protected activeClipLineSpacing(): number {
    return this.clipEffectiveStyle().lineSpacing ?? DEFAULT_LINE_SPACING_PT;
  }

  protected activeClipStyleName(): string {
    return this.clipEffectiveStyle().clipStyle ?? this.clipStyleChoices[0];
  }

  protected activeClipSpacing(): number {
    return this.clipEffectiveStyle().clipSpacing ?? 4;
  }

  private async setLocalClipProperty(patch: ClipStyleAttributes): Promise<void> {
    const range = this.clipRange();
    const sequence = this.sequence();
    if (!range || !sequence) {
      return;
    }
    this.error.set(null);
    try {
      const existing = this.activeFeature();
      if (existing) {
        await this.sequencesService.updateFeature(sequence.id, existing.id, { properties: patch });
      } else {
        await this.sequencesService.createFeature(sequence.id, 'clip_style', range.start, range.end, patch);
      }
      await this.refreshSequence();
    } catch {
      this.error.set('Clip formatieren fehlgeschlagen.');
    }
  }

  protected adjustClipSize(delta: number): void {
    void this.setLocalClipProperty({ size: Math.round(Math.min(144, Math.max(12, this.activeClipSize() + delta))) });
  }

  protected adjustClipSpacing(delta: number): void {
    void this.setLocalClipProperty({ clipSpacing: Math.round(Math.min(40, Math.max(0, this.activeClipSpacing() + delta))) });
  }

  protected adjustClipIndent(delta: number): void {
    void this.setLocalClipProperty({ indent: Math.min(160, Math.max(0, this.activeClipIndent() + delta)) });
  }

  protected adjustClipLineSpacing(delta: number): void {
    const next = Math.round(Math.min(40, Math.max(0, this.activeClipLineSpacing() + delta)));
    void this.setLocalClipProperty({ lineSpacing: next });
  }

  protected cycleClipStyleName(): void {
    const idx = this.clipStyleChoices.indexOf(this.activeClipStyleName());
    void this.setLocalClipProperty({ clipStyle: this.clipStyleChoices[(idx + 1) % this.clipStyleChoices.length] });
  }

  protected onClipStyleSelectChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    void this.setClipStyleId(value === '' ? null : value);
  }

  private async setClipStyleId(styleId: string | null): Promise<void> {
    const range = this.clipRange();
    const sequence = this.sequence();
    if (!range || !sequence) {
      return;
    }
    this.error.set(null);
    try {
      const existing = this.activeFeature();
      if (existing) {
        await this.sequencesService.updateFeature(sequence.id, existing.id, { style_id: styleId });
      } else {
        await this.sequencesService.createFeature(sequence.id, 'clip_style', range.start, range.end, {}, styleId);
      }
      await this.refreshSequence();
    } catch {
      this.error.set('Style zuweisen fehlgeschlagen.');
    }
  }

  protected async applyClipFormattingToStyle(): Promise<void> {
    const feature = this.activeFeature();
    const sequence = this.sequence();
    if (!feature?.style_id || !sequence) {
      return;
    }
    this.error.set(null);
    try {
      await this.sequencesService.updateStyle(sequence.id, feature.style_id, { attributes: this.clipEffectiveStyle() });
      const clearOverride = Object.fromEntries(Object.keys(feature.properties).map((k) => [k, null]));
      await this.sequencesService.updateFeature(sequence.id, feature.id, { properties: clearOverride });
      await this.refreshSequence();
    } catch {
      this.error.set('Style aktualisieren fehlgeschlagen.');
    }
  }

  protected onNewClipStyleNameInput(event: Event): void {
    this.newClipStyleName.set((event.target as HTMLInputElement).value);
  }

  private featureForTile(tile: OmTile): Feature | undefined {
    const sequence = this.sequence();
    return sequence?.features.find((f) => f.start <= tile.startMs && (f.end === null || tile.startMs < f.end));
  }

  /** The clip's rendered height in px -- a direct, pt-like size (see
   * ClipStyleAttributes.size), not a multiplier of some base height, so
   * it binds straight to [style.height.px] rather than a CSS transform. */
  protected sizeForTile(tile: OmTile): number {
    return effectiveClipStyle(this.featureForTile(tile), this.clipStyles()).size ?? 42;
  }

  /** The clip-to-clip spacing, rendered as this clip's own margin-left --
   * found live to default far too wide (a fixed 14px); 4px is just enough
   * for a text cursor to visibly land in. */
  protected spacingForTile(tile: OmTile): number {
    return effectiveClipStyle(this.featureForTile(tile), this.clipStyles()).clipSpacing ?? 4;
  }

  /** Found live: "hier ist kein Zeilenabstand bei den Clips" -- wrapped
   * rows of clips had no visible gap at all, since the default line-
   * height only affects a line box when it's *larger* than the tallest
   * inline content, and a clip's own fixed px height always dominates.
   * Real vertical spacing between rows needs margin instead; half this
   * value goes above and below each clip/gap so consecutive rows get the
   * full amount between them, matching how a text line's leading splits
   * the same way. Same field, same unit (pt) as the text side's
   * lineSpacing -- "Zeilenabstand ist das gleiche für Clips und Text-
   * Paragraphen, wir geben das in Punkten an". */
  protected lineSpacingPxForTile(tile: OmTile): number {
    const pt = effectiveClipStyle(this.featureForTile(tile), this.clipStyles()).lineSpacing ?? DEFAULT_LINE_SPACING_PT;
    return (pt * PT_TO_PX) / 2;
  }

  protected async saveClipSelectionAsNewStyle(): Promise<void> {
    const range = this.clipRange();
    const sequence = this.sequence();
    const name = this.newClipStyleName().trim();
    if (!range || !sequence || !name) {
      return;
    }
    this.error.set(null);
    try {
      const style = await this.sequencesService.createStyle(sequence.id, 'clip', name, this.clipEffectiveStyle());
      const existing = this.activeFeature();
      if (existing) {
        const clearOverride = Object.fromEntries(Object.keys(existing.properties).map((k) => [k, null]));
        await this.sequencesService.updateFeature(sequence.id, existing.id, { style_id: style.id, properties: clearOverride });
      } else {
        await this.sequencesService.createFeature(sequence.id, 'clip_style', range.start, range.end, {}, style.id);
      }
      await this.refreshSequence();
      this.newClipStyleName.set('');
    } catch {
      this.error.set('Style speichern fehlgeschlagen.');
    }
  }

  // ---- Format-Editor: a standalone style manager, independent of any
  // current selection, modelled on a real document editor's Styles pane --
  // pick a style first, then see and edit *all* of its attributes (grouped
  // the way a font/paragraph dialog would: character-level vs.
  // paragraph-level), plus New and Duplicate, not just a flat list of
  // every style's name and a couple of fields at once. ----

  protected readonly editorTarget = signal<'text' | 'clip'>('text');
  protected readonly editorStyleId = signal<string | null>(null);

  protected readonly editorStyles = computed<ParagraphStyle[]>(() =>
    this.editorTarget() === 'text' ? this.textStyles() : this.clipStyles(),
  );

  protected readonly editorSelectedStyle = computed<ParagraphStyle | null>(
    () => this.editorStyles().find((s) => s.id === this.editorStyleId()) ?? null,
  );

  protected toggleFormatEditor(): void {
    const next = !this.formatEditorOpen();
    this.formatEditorOpen.set(next);
    if (next && this.editorStyleId() === null) {
      this.editorStyleId.set(this.editorStyles()[0]?.id ?? null);
    }
  }

  protected onEditorTargetChange(target: 'text' | 'clip'): void {
    this.editorTarget.set(target);
    const styles = this.editorStyles();
    this.editorStyleId.set(styles[0]?.id ?? null);
  }

  protected onEditorStyleSelect(event: Event): void {
    this.editorStyleId.set((event.target as HTMLSelectElement).value || null);
  }

  protected async createStyleInEditor(): Promise<void> {
    const sequence = this.sequence();
    const target = this.editorTarget();
    if (!sequence) {
      return;
    }
    const name = target === 'text' ? 'Neuer Textstil' : 'Neuer Clipstil';
    this.error.set(null);
    try {
      const style = await this.sequencesService.createStyle(sequence.id, target, name, {});
      await this.refreshSequence();
      this.editorStyleId.set(style.id);
    } catch {
      this.error.set('Style anlegen fehlgeschlagen.');
    }
  }

  /** "Copy format": a real editor's styles pane always offers duplicating
   * an existing style as the starting point for a new one, not just a
   * blank "New". */
  protected async duplicateStyleInEditor(): Promise<void> {
    const sequence = this.sequence();
    const style = this.editorSelectedStyle();
    if (!sequence || !style) {
      return;
    }
    this.error.set(null);
    try {
      const copy = await this.sequencesService.createStyle(
        sequence.id, style.target, `${style.name} Kopie`, style.attributes,
      );
      await this.refreshSequence();
      this.editorStyleId.set(copy.id);
    } catch {
      this.error.set('Style duplizieren fehlgeschlagen.');
    }
  }

  protected onEditorStyleRename(event: Event): void {
    const style = this.editorSelectedStyle();
    const name = (event.target as HTMLInputElement).value.trim();
    if (!style || !name || name === style.name) {
      return;
    }
    void this.renameStyleInEditor(style, name);
  }

  private async renameStyleInEditor(style: ParagraphStyle, name: string): Promise<void> {
    const sequence = this.sequence();
    if (!sequence) {
      return;
    }
    try {
      await this.sequencesService.updateStyle(sequence.id, style.id, { name });
      await this.refreshSequence();
    } catch {
      this.error.set('Style umbenennen fehlgeschlagen.');
    }
  }

  private async setEditorAttribute(key: string, value: unknown): Promise<void> {
    const sequence = this.sequence();
    const style = this.editorSelectedStyle();
    if (!sequence || !style) {
      return;
    }
    try {
      await this.sequencesService.updateStyle(sequence.id, style.id, { attributes: { [key]: value } });
      await this.refreshSequence();
    } catch {
      this.error.set('Style ändern fehlgeschlagen.');
    }
  }

  protected editorAttr(key: string): unknown {
    const attributes = this.editorSelectedStyle()?.attributes;
    return attributes ? (attributes as Record<string, unknown>)[key] : undefined;
  }

  protected onEditorBoolToggle(key: string, event: Event): void {
    void this.setEditorAttribute(key, (event.target as HTMLInputElement).checked);
  }

  protected onEditorNumberInput(key: string, event: Event): void {
    const value = Number((event.target as HTMLInputElement).value);
    void this.setEditorAttribute(key, Number.isFinite(value) ? value : null);
  }

  protected onEditorTextInput(key: string, event: Event): void {
    const value = (event.target as HTMLInputElement | HTMLSelectElement).value;
    void this.setEditorAttribute(key, value || null);
  }

  protected async deleteStyleInEditor(): Promise<void> {
    const sequence = this.sequence();
    const style = this.editorSelectedStyle();
    if (!sequence || !style) {
      return;
    }
    try {
      await this.sequencesService.deleteStyle(sequence.id, style.id);
      await this.refreshSequence();
      this.editorStyleId.set(this.editorStyles().find((s) => s.id !== style.id)?.id ?? null);
    } catch {
      this.error.set('Style löschen fehlgeschlagen.');
    }
  }
}
