import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  ElementRef,
  HostListener,
  signal,
  viewChild,
} from '@angular/core';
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

interface Paragraph {
  headingTag: StructureTag | null;
  tiles: OmTile[];
}

/** One leveled hierarchy: a paragraph-start and a fine cut are the same
 * StructureTag concept at different depth, purely structural. Level 0
 * means "nothing here yet" (never persisted); 1 starts a paragraph
 * (titled or not -- whether it *looks* like a heading is entirely a
 * matter of style, see effectiveStyle, never the level); 2 is a fine,
 * title-less cut rendered as a small divider -- never its own paragraph. */
const HEADING_LEVEL = 1;
const LEVEL_LABEL: Record<number, string> = { 0: 'Entfernen', 1: 'Absatz', 2: 'Feine Grenze' };

/** Outline rank by named text style -- lower nests OUTSIDE higher (Title is
 * the outermost section, H1 inside it, H2 inside that, ...), exactly like a
 * real document outline's H1 > H2 > H3. A custom or unassigned style has no
 * recognized rank and never acts as a section boundary -- only these
 * predefined heading styles do (see sectionRangeFor). */
const HEADING_STYLE_RANK: Record<string, number> = { Title: 0, H1: 1, H2: 2, H3: 3, H4: 4 };

/** .page's own fixed CSS width -- kept in sync with the SCSS value. Fit
 * Width/Fit Page need this exact number to compute a zoom ratio; reading
 * it back from the DOM (getBoundingClientRect) would already be *scaled*
 * by the current zoom, which is the one thing we can't divide back out
 * reliably once CSS zoom is in play. */
const PAGE_WIDTH_PX = 760;

/** What the Struktur control is currently pointed at: either an existing
 * tag (click a heading or a divider directly), or a gap that doesn't have
 * one yet (click a plain element -- "at" is where a new tag would land). */
type ActiveGap = { kind: 'tag'; tag: StructureTag } | { kind: 'none'; at: number };

/** There's no persistent mode toggle any more -- the document is always
 * in "edit" behavior (click selects a boundary/clip/text position,
 * Backspace/Enter edit structure) except while Cmd is physically held,
 * which is a momentary peek at "navigate" (the cursor becomes a draggable
 * scrubber, titles/dividers go inert) for exactly as long as it's down --
 * see metaHeld/effectiveMode. */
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
  protected readonly projectId: string;
  protected readonly sequenceId: string;
  protected readonly sequence = signal<Sequence | null>(null);
  protected readonly source = signal<SourceAsset | null>(null);
  protected readonly positionMs = signal(0);
  protected readonly active = signal<ActiveGap | null>(null);
  /** A clip (or contiguous range of clips) selected for clip formatting --
   * a separate concern from `active` (a structural boundary/gap): clicking
   * a clip's own body selects it here; clicking the gap strip just before
   * it selects a boundary in `active` instead. Only one of the two shows
   * a format section at a time (see onTileClick/onGapClick). */
  protected readonly clipSelection = signal<OmTile[]>([]);
  protected readonly editingTagId = signal<string | null>(null);
  protected readonly formatEditorOpen = signal(false);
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
  private readonly pageEl = viewChild<ElementRef<HTMLDivElement>>('pageEl');
  private dragging = false;

  protected readonly omTiles = () => (this.source() ? omTilesFromDerivatives(this.source()!.derivatives) : []);
  protected readonly videoUrl = () => (this.source() ? this.sourcesService.fileUrl(this.source()!.id) : '');
  protected readonly sortedTags = computed<StructureTag[]>(() =>
    [...(this.sequence()?.current_revision?.tags ?? [])].sort((a, b) => a.at - b.at),
  );
  /** Every level-1 tag starts a paragraph in the tile flow, titled or
   * not -- Return creates a blank, un-styled "Normal Text" paragraph you
   * type into, not automatically a heading (that's a style, applied
   * afterwards, see setStyleId/applyLocalStyle). */
  protected readonly paragraphTags = computed<StructureTag[]>(() =>
    this.sortedTags().filter((t) => t.level === HEADING_LEVEL),
  );

  protected readonly textStyles = computed<ParagraphStyle[]>(
    () => this.sequence()?.styles.filter((s) => s.target === 'text') ?? [],
  );
  protected readonly clipStyles = computed<ParagraphStyle[]>(
    () => this.sequence()?.styles.filter((s) => s.target === 'clip') ?? [],
  );

  /** Groups the flowing OM-tiles into paragraphs at every level-1 tag,
   * titled or not -- a fine cut never starts one, it's just a divider
   * inside whichever paragraph it falls in (see showGapBefore/onGapClick). */
  protected readonly paragraphs = computed<Paragraph[]>(() => {
    const headingAt = new Map(this.paragraphTags().map((h) => [h.at, h]));
    const groups: Paragraph[] = [];
    let current: Paragraph = { headingTag: null, tiles: [] };
    for (const tile of this.omTiles()) {
      const heading = headingAt.get(tile.startMs);
      if (heading) {
        if (current.tiles.length > 0) {
          groups.push(current);
          current = { headingTag: heading, tiles: [] };
        } else {
          current.headingTag = heading;
        }
      }
      current.tiles.push(tile);
    }
    if (current.tiles.length > 0) {
      groups.push(current);
    }
    return groups;
  });

  /** Formatting (style assignment, bold/size/indent/...) only makes sense
   * for a titled-or-not paragraph-start, never for a fine cut (level 2,
   * no text of its own) or an empty gap. */
  protected readonly canFormatText = computed<boolean>(() => {
    const a = this.active();
    return a?.kind === 'tag' && a.tag.level === HEADING_LEVEL;
  });

  protected readonly canFormatClip = computed<boolean>(() => this.clipSelection().length > 0);

  protected readonly newStyleName = signal('');
  protected readonly newClipStyleName = signal('');
  protected readonly colorPalette = ['#211c1a', '#0f766e', '#b45309', '#b91c1c', '#1d4ed8', '#6d28d9'];
  protected readonly fontChoices = ['Georgia, serif', '"Helvetica Neue", Arial, sans-serif', '"Courier New", monospace'];
  protected readonly clipStyleChoices = ['default', 'framed', 'muted', 'highlight'];
  protected readonly alignChoices: Array<'left' | 'center' | 'right' | 'justify'> = ['left', 'center', 'right', 'justify'];

  protected readonly currentLevel = computed<number | null>(() => {
    const a = this.active();
    if (!a) {
      return null;
    }
    return a.kind === 'tag' ? a.tag.level : 0;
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

    // Focusing a newly-editable title is a DOM concern the template can't
    // express -- this is cursor (B), the ordinary text caret, and it only
    // ever touches whichever title just became editable, never the
    // sequence's own playback position (positionMs stays untouched here).
    // The element only *becomes* contenteditable reactively, one tick
    // after the click that triggered it (onHeadingClick), so the click's
    // own position can't place the caret by itself -- plain .focus()
    // alone just drops it at a browser-default spot (found live: "das
    // Setzen des Textcursors funktioniert nicht gut"). pendingCaretPoint
    // carries that click's coordinates over to here, where the element
    // actually is editable.
    effect(() => {
      const id = this.editingTagId();
      if (!id) {
        return;
      }
      const point = this.pendingCaretPoint;
      this.pendingCaretPoint = null;
      queueMicrotask(() => {
        const el = document.querySelector(`[data-tag-id="${id}"]`) as HTMLElement | null;
        if (!el) {
          return;
        }
        el.focus();
        // A drag that already produced a real text selection (for Cut/
        // Copy) must survive focusing -- only place a fresh caret when
        // nothing is selected, i.e. this was a plain click.
        const selection = window.getSelection();
        if (point && (!selection || selection.isCollapsed)) {
          this.placeCaretAt(el, point.x, point.y);
        }
      });
    });
  }

  private pendingCaretPoint: { x: number; y: number } | null = null;

  /** Resolves a click's screen coordinates to the nearest character
   * position inside el and collapses the selection there -- the
   * character-precise "between letters" placement a plain .focus() can't
   * give you. Falls back to doing nothing (leaves whatever .focus()
   * already gave) if the browser has neither API or the point misses. */
  private placeCaretAt(el: HTMLElement, x: number, y: number): void {
    type CaretDocument = Document & {
      caretRangeFromPoint?: (x: number, y: number) => Range | null;
      caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
    };
    const doc = document as CaretDocument;
    let range: Range | null = null;
    if (doc.caretRangeFromPoint) {
      range = doc.caretRangeFromPoint(x, y);
    } else if (doc.caretPositionFromPoint) {
      const pos = doc.caretPositionFromPoint(x, y);
      if (pos) {
        range = document.createRange();
        range.setStart(pos.offsetNode, pos.offset);
        range.collapse(true);
      }
    }
    if (!range || !el.contains(range.startContainer)) {
      return;
    }
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);
  }

  private async load(): Promise<void> {
    const sequence = await this.sequencesService.get(this.sequenceId);
    this.sequence.set(sequence);
    const sourceId = sequence.current_revision?.placements[0]?.source_id;
    if (sourceId) {
      this.source.set(await this.sourcesService.get(sourceId));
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

  // ---- the usual editing tools -- Copy/Cut act on whatever's currently
  // selected inside the editable title (execCommand works directly on the
  // browser's own selection and, unlike the async Clipboard API, doesn't
  // need a secure context, which this dev stack often isn't over
  // Tailscale). Paste tries the modern API first for a real clipboard
  // read, falling back to execCommand's own (more restricted) paste. ----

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
  // boundary already selected via the gap strip first. Cut splits
  // whichever clip the playhead currently sits inside, exactly at that
  // position, into two; Join removes the boundary the playhead (or the
  // currently selected gap) sits on, merging its neighbors. ----

  protected canCut(): boolean {
    const pos = this.positionMs();
    if (this.tagAt(pos)) {
      return false;
    }
    return this.omTiles().some((t) => pos > t.startMs && pos < t.endMs);
  }

  protected canJoin(): boolean {
    const a = this.active();
    return !!this.tagAt(this.positionMs()) || a?.kind === 'tag';
  }

  protected async cutAtPlayhead(): Promise<void> {
    const sequence = this.sequence();
    const at = this.positionMs();
    if (!sequence?.current_revision_id || !this.canCut()) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.addTag(sequence.id, sequence.current_revision_id, at, '', 2);
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.at === at && t.level === 2);
      if (newTag) {
        this.active.set({ kind: 'tag', tag: newTag });
      }
    } catch {
      this.error.set('Schneiden fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected async joinAtPlayhead(): Promise<void> {
    const sequence = this.sequence();
    const a = this.active();
    const tag = this.tagAt(this.positionMs()) ?? (a?.kind === 'tag' ? a.tag : null);
    if (!sequence?.current_revision_id || !tag) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.deleteTag(sequence.id, sequence.current_revision_id, tag.id);
      this.sequence.set(updated);
      this.active.set(null);
    } catch {
      this.error.set('Verbinden fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected derivativeUrl(derivativeId: string): string {
    const sourceId = this.source()?.id;
    return sourceId ? this.sourcesService.derivativeUrl(sourceId, derivativeId) : '';
  }

  // ---- cursor (A): the position in the sequence itself, same thing the
  // video element's own playhead shows. Only a click on an actual element
  // moves it (seekWithinTile/onTimeUpdate) -- clicking a title or a
  // divider to edit structure never does. ----

  protected seekWithinTile(tile: OmTile, event: MouseEvent): void {
    const img = event.currentTarget as HTMLElement;
    const fraction = Math.min(1, Math.max(0, event.offsetX / img.clientWidth));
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

  // ---- structure: click anything, the Struktur control shows and edits
  // the level right there -- no separate insert action. ----

  /** The tag already sitting at this tile's own start, if any -- used both
   * to resolve a tile click to its gap and to decide whether a fine-cut
   * divider belongs right before a given tile. */
  protected tagAt(ms: number): StructureTag | undefined {
    return this.sortedTags().find((t) => Math.abs(t.at - ms) < 1);
  }

  /** The gap strip is rendered before every tile except a paragraph's own
   * first one -- that position is already represented by the paragraph's
   * title element itself (clicking it selects the same boundary). */
  protected showGapBefore(para: Paragraph, tile: OmTile): boolean {
    return !(para.tiles[0] === tile && para.headingTag);
  }

  protected isActiveGapAt(ms: number): boolean {
    const a = this.active();
    if (!a) {
      return false;
    }
    return Math.abs((a.kind === 'tag' ? a.tag.at : a.at) - ms) < 1;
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

  /** The named style's outline rank (Title=0 .. H4=4, see HEADING_STYLE_RANK),
   * or Infinity for a custom/unassigned style -- an unrecognized style is a
   * leaf, never a section boundary. */
  private headingRank(tag: StructureTag): number {
    const name = tag.style_id ? this.textStyles().find((s) => s.id === tag.style_id)?.name : undefined;
    return name !== undefined && name in HEADING_STYLE_RANK ? HEADING_STYLE_RANK[name] : Infinity;
  }

  /** The outline section a heading paragraph owns: itself plus every
   * following paragraph until (not including) the next heading whose style
   * ranks the same or higher -- "Hierarchie/Einklappen soll nur bei H1,
   * H2 ... bis zum nächsten Level gehen", the same idea as selecting an H1
   * in a real outline covers every nested H2/H3 under it and stops only at
   * the next H1. */
  private sectionRangeFor(tag: StructureTag): { start: number; end: number } {
    const rank = this.headingRank(tag);
    const tags = this.paragraphTags();
    const idx = tags.findIndex((t) => t.id === tag.id);
    let end = Infinity;
    for (let i = idx + 1; i < tags.length; i++) {
      if (this.headingRank(tags[i]) <= rank) {
        end = tags[i].at;
        break;
      }
    }
    return { start: tag.at, end };
  }

  protected isActiveParagraph(para: Paragraph): boolean {
    const a = this.active();
    if (!a) {
      return false;
    }
    if (a.kind === 'none') {
      return para.tiles.some((t) => t.startMs === a.at);
    }
    if (a.tag.level !== HEADING_LEVEL) {
      // A fine cut has no rank/section of its own -- only the one
      // paragraph it falls inside highlights.
      return para.headingTag?.at === a.tag.at || para.tiles.some((t) => t.startMs === a.tag.at);
    }
    const { start, end } = this.sectionRangeFor(a.tag);
    const first = para.tiles[0];
    const last = para.tiles[para.tiles.length - 1];
    return !!first && !!last && first.startMs < end && last.endMs > start;
  }

  /** Navigate: this click only seeks, nothing is "selected" and no format
   * section shows. Edit: this click selects the clip itself for clip
   * formatting (Clips und Text sind gleichwertig -- a clip gets the same
   * "click it, then assign a style" flow text paragraphs already have).
   * Selecting a structural boundary/gap is a *different* click target,
   * the always-present gap strip just before each tile -- see
   * onGapClick -- so the two concerns never collide on one click. */
  protected onTileClick(tile: OmTile, event: MouseEvent): void {
    if (this.effectiveMode() === 'navigate') {
      this.seekWithinTile(tile, event);
      return;
    }
    if (event.shiftKey && this.clipSelection().length > 0) {
      this.extendClipSelectionTo(tile);
    } else {
      this.clipSelection.set([tile]);
    }
    this.active.set(null);
  }

  protected isClipSelected(tile: OmTile): boolean {
    return this.clipSelection().some((t) => t.derivativeId === tile.derivativeId);
  }

  private extendClipSelectionTo(tile: OmTile): void {
    const all = this.omTiles();
    const anchor = this.clipSelection()[0];
    const anchorIdx = all.findIndex((t) => t.derivativeId === anchor.derivativeId);
    const targetIdx = all.findIndex((t) => t.derivativeId === tile.derivativeId);
    if (anchorIdx === -1 || targetIdx === -1) {
      this.clipSelection.set([tile]);
      return;
    }
    const [from, to] = anchorIdx <= targetIdx ? [anchorIdx, targetIdx] : [targetIdx, anchorIdx];
    this.clipSelection.set(all.slice(from, to + 1));
  }

  protected onHeadingClick(tag: StructureTag, event: MouseEvent): void {
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    this.active.set({ kind: 'tag', tag });
    this.clipSelection.set([]);
    // Only matters for the click that *makes* this title editable --
    // once editingTagId already equals tag.id, this signal write is a
    // no-op and the constructor's effect (which reads it) never re-runs,
    // so a second click while already editing goes through the browser's
    // own native contenteditable caret placement untouched.
    if (this.editingTagId() !== tag.id) {
      this.pendingCaretPoint = { x: event.clientX, y: event.clientY };
    }
    this.editingTagId.set(tag.id);
  }

  /** The gap strip rendered just before every tile (whether or not a fine
   * cut already exists there) -- the sole way to select a structural
   * boundary/empty position, decoupled from clicking the clip itself. */
  protected onGapClick(tile: OmTile): void {
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    const tag = this.tagAt(tile.startMs);
    this.active.set(tag ? { kind: 'tag', tag } : { kind: 'none', at: tile.startMs });
    this.clipSelection.set([]);
  }

  // ---- navigate mode: the cursor handle itself is a draggable scrubber.
  // Listeners live on `document`, not on the handle element itself: the
  // handle only exists inside whichever tile is currently "active"
  // (`@if (isActiveTile(tile))` in the template), so the moment a drag
  // crosses into a different tile -- i.e. the normal case of scrubbing
  // across more than one tile or line -- Angular destroys that exact DOM
  // node and creates a new one elsewhere. Pointer capture or listeners
  // bound to the old node would silently stop receiving events right
  // there, breaking the drag at every tile/line boundary; elementFromPoint
  // from document-level events has no such dependency. ----

  private readonly boundDocPointerMove = (event: PointerEvent) => this.onDocumentPointerMove(event);
  private readonly boundDocPointerUp = (event: PointerEvent) => this.onDocumentPointerUp(event);

  protected onCursorPointerDown(event: PointerEvent): void {
    if (this.effectiveMode() !== 'navigate') {
      return;
    }
    // preventDefault on pointerdown both stops the browser's native
    // text/image selection from starting -- dragging the handle was
    // highlighting every OM-tile it passed over, since an <img> is
    // selectable/draggable by default -- and, per the Pointer Events spec,
    // suppresses this gesture's compatibility mouse events (mousedown/up,
    // click), so releasing over a tile doesn't *also* fire that tile's own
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
    const tileEl = (el as HTMLElement | null)?.closest<HTMLElement>('.om-tile');
    const derivativeId = tileEl?.dataset['derivativeId'];
    const tile = derivativeId ? this.omTiles().find((t) => t.derivativeId === derivativeId) : undefined;
    if (!tile || !tileEl) {
      return;
    }
    const rect = tileEl.getBoundingClientRect();
    const fraction = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    this.seekTo(Math.round(tile.startMs + fraction * (tile.endMs - tile.startMs)));
  }

  // ---- edit mode: the keyboard IS the editor, same as any text editor --
  // Backspace on a selected boundary removes it (merge), Enter on a bare
  // gap starts a heading (new paragraph). Both just call the existing
  // setLevel -- only the trigger is new. ----
  @HostListener('document:keydown', ['$event'])
  protected onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Meta') {
      this.metaHeld.set(true);
    }
    if (this.effectiveMode() !== 'edit' || this.editingTagId() !== null) {
      return;
    }
    const a = this.active();
    if (!a) {
      return;
    }
    if (event.key === 'Backspace' && a.kind === 'tag') {
      event.preventDefault();
      void this.setLevel(0);
    } else if (event.key === 'Enter' && a.kind === 'none') {
      event.preventDefault();
      void this.setLevel(HEADING_LEVEL);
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
  // *every* later click silently stayed in the navigate peek -- titles
  // never entered edit, tiles never selected for clip formatting, exactly
  // the two symptoms reported together. Every pointer move's event.metaKey
  // carries the key's actual, current state straight from the OS, so
  // resyncing here self-heals within one mouse move and can't desync the
  // same way again.
  @HostListener('document:pointermove', ['$event'])
  protected onGlobalPointerMove(event: PointerEvent): void {
    if (event.metaKey !== this.metaHeld()) {
      this.metaHeld.set(event.metaKey);
    }
  }

  /** Outline navigation is a jump, not a structure edit -- it always
   * seeks, in either mode. It only also selects the tag for the Struktur
   * control when there's a Struktur control to show (edit mode). */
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
    const pageEl = this.pageEl()?.nativeElement;
    if (!scrollEl || !pageEl) {
      return;
    }
    const naturalHeight = pageEl.scrollHeight / this.zoom();
    const widthRatio = (scrollEl.clientWidth - 32) / PAGE_WIDTH_PX;
    const heightRatio = (scrollEl.clientHeight - 32) / naturalHeight;
    this.zoom.set(this.clampZoom(Math.min(widthRatio, heightRatio)));
  }

  protected onHeadingBlur(tag: StructureTag, event: FocusEvent): void {
    this.editingTagId.set(null);
    const el = event.target as HTMLElement;
    // Empty is a real, committed value, not "cancel" -- a paragraph can
    // stay title-less (plain mixed-in text, see paragraphTags above), so
    // blurring an emptied title must save the empty string, not revert
    // to whatever it said before.
    const newTitle = (el.textContent ?? '').trim();
    if (newTitle !== tag.title) {
      void this.commitTitle(tag, newTitle);
    }
  }

  protected async setLevel(newLevel: number): Promise<void> {
    const a = this.active();
    const sequence = this.sequence();
    if (!a || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      if (a.kind === 'none') {
        if (newLevel === 0) {
          return;
        }
        // Blank and un-styled on purpose: a new paragraph starts as plain
        // "Normal Text", not a heading -- the caller types into it right
        // away (editingTagId below) and can apply a heading-looking style
        // afterwards, same as any real editor's "change paragraph style".
        const updated = await this.sequencesService.addTag(sequence.id, sequence.current_revision_id, a.at, '', newLevel);
        this.sequence.set(updated);
        const newTag = updated.current_revision?.tags.find((t) => t.at === a.at && t.level === newLevel);
        if (newTag) {
          this.active.set({ kind: 'tag', tag: newTag });
          if (newLevel === HEADING_LEVEL) {
            this.editingTagId.set(newTag.id);
          }
        }
      } else if (newLevel === 0) {
        const updated = await this.sequencesService.deleteTag(sequence.id, sequence.current_revision_id, a.tag.id);
        this.sequence.set(updated);
        this.active.set(null);
      } else {
        const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, a.tag.id, {
          level: newLevel,
        });
        this.sequence.set(updated);
        const newTag = updated.current_revision?.tags.find((t) => t.id === a.tag.id);
        if (newTag) {
          this.active.set({ kind: 'tag', tag: newTag });
        }
      }
    } catch {
      this.error.set('Ändern fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  private async commitTitle(tag: StructureTag, title: string): Promise<void> {
    const sequence = this.sequence();
    if (!sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const updated = await this.sequencesService.updateTag(sequence.id, sequence.current_revision_id, tag.id, { title });
      this.sequence.set(updated);
      const newTag = updated.current_revision?.tags.find((t) => t.id === tag.id);
      const current = this.active();
      if (newTag && current?.kind === 'tag' && current.tag.id === tag.id) {
        this.active.set({ kind: 'tag', tag: newTag });
      }
    } catch {
      this.error.set('Umbenennen fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  // ---- formatting: a style assignment plus a local override merged on
  // top of it (see effectiveTextStyle) -- every control below writes just
  // one of the two, never replaces the whole style object. ----

  private activeTextTag(): StructureTag | null {
    const a = this.active();
    return a?.kind === 'tag' ? a.tag : null;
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

  protected activeLineHeight(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).lineHeight ?? 1.4) : 1.4;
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
      const newTag = updated.current_revision?.tags.find((t) => t.id === tag.id);
      if (newTag) {
        this.active.set({ kind: 'tag', tag: newTag });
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

  protected adjustLineHeight(delta: number): void {
    const next = Math.round(Math.min(2.4, Math.max(1, this.activeLineHeight() + delta)) * 10) / 10;
    void this.setLocalStyle({ lineHeight: next });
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
      const newTag = updated.current_revision?.tags.find((t) => t.id === tag.id);
      if (newTag) {
        this.active.set({ kind: 'tag', tag: newTag });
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
      const newTag = updated.current_revision?.tags.find((t) => t.id === tag.id);
      if (newTag) {
        this.active.set({ kind: 'tag', tag: newTag });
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
      const newTag = updated.current_revision?.tags.find((t) => t.id === tag.id);
      if (newTag) {
        this.active.set({ kind: 'tag', tag: newTag });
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
    return this.clipEffectiveStyle().lineSpacing ?? 1;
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
    const next = Math.round(Math.min(2.4, Math.max(1, this.activeClipLineSpacing() + delta)) * 10) / 10;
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

  /** The gap strip's width just before this tile -- the clip-to-clip
   * spacing, found live to default far too wide (a fixed 14px); 4px is
   * just enough for a text cursor to visibly land in. */
  protected spacingForTile(tile: OmTile): number {
    return effectiveClipStyle(this.featureForTile(tile), this.clipStyles()).clipSpacing ?? 4;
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
