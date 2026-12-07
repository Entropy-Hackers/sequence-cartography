import { HttpErrorResponse } from '@angular/common/http';
import { afterEveryRender, afterNextRender, ChangeDetectionStrategy, Component, computed, DestroyRef, effect, ElementRef, HostListener, inject, Injector, NgZone, signal, untracked, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { applyRunPatch, clearRunKeys, normalizeRuns, removeRange, runsEqual, sliceRuns, styleAt } from './text-runs';
import { OutlinePanelComponent } from './outline-panel.component';
import { UndoEntry, UndoHistory } from './undo-history';
import { formatPosition, Kind, kindOf, KindsService } from '../../core/kinds';
import { ProjectsService } from '../../core/projects.service';
import { DialogsService } from '../../shared/dialogs';
import { clipsOf } from '../../shared/clips';
import { ClipPiece, frameStep, isPending, omTilesOf, pictureBreaks, pieceAt, piecesOf, variantKey, variantPictures } from '../../shared/clips';
import { paragraphStarts, spiralPicture } from '../../shared/spiral';
import {
  AnalysisRun,
  CHARACTER_KEYS,
  charStyleIdOf,
  CLIP_CHARACTER_KEYS,
  ClipStyleAttributes,
  ClipView,
  effectiveClipStyle,
  effectiveTextStyle,
  Feature,
  HierarchySection,
  OmTile,
  PAGE_DEFAULTS,
  PAGE_FORMAT_MM,
  PageFormat,
  PageSetup,
  PARAGRAPH_KEYS,
  ParagraphStyle,
  ParagraphStyleTarget,
  pickAttributes,
  Sequence,
  SourceAsset,
  SourceDerivative,
  Stretch,
  StructureTag,
  TEXT_CHARACTER_KEYS,
  TextRun,
  TextStyleAttributes,
} from '../../core/models';
import { SequencesService } from '../../core/sequences.service';
import { SourcesService } from '../../core/sources.service';
import { AnalysisService } from '../../core/analysis.service';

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
/** Default clip height in pt-like px, and the gap between two clips at
 * 100 % word spacing. */
const CLIP_BASE_GAP_PX = 4;
/** Letter/word spacing are percentages (100 = normal); each 100 points
 * away from normal adds/removes this many em. */
const SPACING_EM_PER_100_PERCENT = 0.25;
/** Shortest clip a split may leave on either side (same as the API). */
/** Found live: "Zeilenabstand ist das gleiche für Clips und Text-
 * Paragraphen, wir geben das in Punkten an" -- one shared default, in
 * points, for both effectiveStyle(tag).lineSpacing (text) and
 * effectiveClipStyle(...).lineSpacing (clips). */
const DEFAULT_LINE_SPACING_PT = 6;
/** Space after a paragraph by default (the former fixed 20px). */
const DEFAULT_SPACE_AFTER_PT = 15;
/** 1pt = 1/72in, CSS px = 1/96in. */
const PT_TO_PX = 96 / 72;

/** The predefined styles that read as an actual heading, as opposed to
 * body text -- used only to decide first-line indent (see displayIndent),
 * not a structural concept (that's the deferred Phase 4 hierarchy work). */
const HEADING_STYLE_NAMES = new Set(['Title', 'H1', 'H2', 'H3', 'H4']);

/** One visual line of the flow, measured by the pagination pass. */
interface FlowLine {
  first: HTMLElement;
  /** Starts inside a text run that began on an earlier line. */
  continuation: boolean;
  paragraphStart: boolean;
  top: number;
  bottom: number;
  /** Top of the line before it in the same paragraph. */
  prevTop: number;
}

/** CSS px per mm (CSS defines 1in = 96px = 25.4mm). */
const MM_TO_PX = 96 / 25.4;

/** Space between two page sheets on screen, in page px (zoomed along). */
/** How much wider a line of one clip's columns may be drawn to reach
 * the right margin (Blocksatz without gaps) -- at most one column's
 * worth on a normal line, a few percent. */
const MAX_COLUMN_STRETCH = 1.15;
/** One transparent pixel: shown for a clip until its picture is drawn. */
const NO_PICTURE = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
const PAGE_GAP_PX = 24;

interface TileLook {
  size: number;
  spacing: number;
  lineSpacingPx: number;
  /** The whole picture as shown, px. */
  width: number;
  /** Where a line may divide it, as shown; none: it stays whole. */
  pieces: (ClipPiece & { x: number; width: number })[];
  /** Where the picture shown may be divided, in its own pixels. */
  breaks: number[];
  /** The picture shown: the clip's own, or the one drawn with the choices
   * of its style; null while that one is not drawn yet. */
  pictureId: string | null;
  /** Choices whose picture is still to be drawn, "a=x;b=y". */
  missingVariant: string | null;
}

/** Classes that change only how something looks, never where it is. */
const RESTYLE_ONLY_CLASSES = new Set(['selected', 'clip-selected', 'active', 'draggable', 'navigate-mode', 'mixed']);
const SPREAD_STORAGE_KEY = 'seqcarto.spreadView';
const VIEW_STORAGE_KEY = 'seqcarto.view';

type ViewMode = 'width' | 'page' | 'spread' | null;

/** The last view (Seitenbreite / Gesamte Seite / Doppelseiten, or a zoom
 * set by hand) -- found live: "er soll sich das Letzte merken". */
function readView(): { mode: ViewMode; zoom: number } {
  try {
    const saved = JSON.parse(localStorage.getItem(VIEW_STORAGE_KEY) ?? 'null');
    if (saved && typeof saved === 'object') {
      const mode = ['width', 'page', 'spread'].includes(saved.mode) ? saved.mode : null;
      const zoom = Number(saved.zoom);
      return { mode, zoom: Number.isFinite(zoom) && zoom >= 0.5 && zoom <= 3 ? zoom : 1 };
    }
  } catch {
    // nothing saved, or unreadable
  }
  try {
    return { mode: localStorage.getItem(SPREAD_STORAGE_KEY) === '1' ? 'spread' : null, zoom: 1 };
  } catch {
    return { mode: null, zoom: 1 };
  }
}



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
  // `ordinal`: where a tag created here goes in the order at `at`.
  | { kind: 'gap'; at: number; ordinal: number }
  // After a paragraph's last clip (its own .flow-end marker); `next` is
  // the following paragraph's tag, null at the document end.
  | { kind: 'end'; at: number; ordinal: number; next: StructureTag | null }
  | null;

/** "edit": click/type edit structure and text. "navigate": the cursor is
 * a draggable scrubber, the flow goes inert except the clips, which seek
 * when clicked, and the arrow keys step through it. The toolbar switches
 * the two; while editing, holding Cmd peeks at navigate for as long as
 * it's down -- see viewerMode/metaHeld/effectiveMode. */
type ViewerMode = 'navigate' | 'edit';

const VIEWER_MODE_KEY = 'seqcarto_viewer_mode';

function readViewerMode(): ViewerMode {
  try {
    return localStorage.getItem(VIEWER_MODE_KEY) === 'navigate' ? 'navigate' : 'edit';
  } catch {
    return 'edit';
  }
}

const SAFE_COLOR = /^(#[0-9a-fA-F]{3,8}|transparent)$/;

/** Text as shown, same length: spaces that would collapse in ordinary
 * line breaking -- at the start, at the end, all but the last of several
 * in a row -- become non-breaking. Found live: with white-space:
 * pre-wrap keeping them instead, Safari set no Blocksatz for text. */
function keepSpaces(text: string): string {
  const c = text.split('');
  for (let i = 0; i < c.length; i++) {
    if (c[i] !== ' ') {
      continue;
    }
    let j = i;
    while (j < c.length && c[j] === ' ') {
      j++;
    }
    const atStart = i === 0 || c[i - 1] === '\t' || c[i - 1] === '\n' || c[i - 1] === '\u00a0';
    const atEnd = j === c.length || c[j] === '\t' || c[j] === '\n';
    for (let k = i; k < j; k++) {
      if (atStart || atEnd || k < j - 1) {
        c[k] = '\u00a0';
      }
    }
    i = j - 1;
  }
  return c.join('');
}

/** Escaped text for innerHTML; a tab keeps its width in its own span, a
 * manual line break (Shift+Enter, a "\n" in the text) breaks the line the
 * same way -- one character in the text, so offsets stay plain. */
function textHtml(text: string): string {
  return escapeHtml(text)
    .replaceAll('\t', '<span class="tab" style="white-space:pre">\t</span>')
    .replaceAll('\n', '<span class="br" style="white-space:pre">\n</span>');
}

/** Clip formatting features, comparable regardless of order and ids. */
function featuresKey(features: Feature[]): string {
  return JSON.stringify(
    features.map((f) => [f.type, f.start, f.end, f.properties, f.style_id]).sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b))),
  );
}

function escapeHtml(text: string): string {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

@Component({
  selector: 'app-sequence-viewer',
  standalone: true,
  imports: [MatButtonModule, MatButtonToggleModule, MatIconModule, RouterLink, OutlinePanelComponent],
  templateUrl: './sequence-viewer.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './sequence-viewer.component.scss',
})
export class SequenceViewerComponent {
  protected readonly projectId: string;
  protected readonly sequenceId: string;
  protected readonly sequence = signal<Sequence | null>(null);
  /** Every raw sequence the document shows, by id: a document may mix
   * several, also of different kinds (docs/konzept-sequenzarten.md). */
  protected readonly sources = signal<ReadonlyMap<string, SourceAsset>>(new Map());
  /** The first one; the document's spiral is drawn from it. */
  protected readonly source = computed(() => this.sources().get(this.sequence()?.current_revision?.placements[0]?.source_id ?? '') ?? null);
  /** The clips with the ranges of the raw sequences they show. */
  private readonly clipRanges = computed(() => clipsOf(this.sequence()?.current_revision?.placements ?? []));
  /** The clip at the playhead (or the last one, at the very end). */
  private readonly clipHere = computed(() => {
    const clips = this.clipRanges();
    const at = this.positionMs();
    return clips.find((c) => at >= c.start && at < c.end) ?? clips[clips.length - 1] ?? null;
  });
  /** The raw sequence at the playhead: what is played and how positions read. */
  protected readonly playSource = computed(() => (this.clipHere() ? this.sources().get(this.clipHere()!.source) : null) ?? this.source());
  /** What the raw sequence at the playhead is: how its positions are
   * written, whether it is played as a film, as sound or not at all. */
  protected readonly kind = computed(() => kindOf(this.playSource()?.kind ?? 'movie'));
  private readonly mixed = computed(() => new Set(this.clipRanges().map((c) => c.source)).size > 1);
  /** A document position as its clip's raw sequence writes it; in a
   * document of one raw sequence, the document's own position. */
  protected readonly formatPosition = (position: number, exact = false): string => {
    if (!this.mixed()) {
      return formatPosition(this.kind(), position, exact);
    }
    const clip = this.clipRanges().find((c) => position >= c.start && position < c.end) ?? this.clipRanges()[this.clipRanges().length - 1];
    const source = clip ? this.sources().get(clip.source) : undefined;
    return clip && source ? formatPosition(kindOf(source.kind), clip.source_start + position - clip.start, exact) : '';
  };
  protected readonly exactPosition = computed(() => {
    const at = this.formatPosition(this.positionMs(), true);
    return this.mixed() && this.playSource() ? `${at} · ${this.playSource()!.original_filename}` : at;
  });
  private readonly variantPictures = computed(() => {
    const found = new Map<string, SourceDerivative>();
    for (const [id, source] of this.sources()) {
      variantPictures(source.derivatives).forEach((d, key) => found.set(`${id}:${key}`, d));
    }
    return found;
  });

  /** The kind of the raw sequence a clip shows. */
  protected tileKind(tile: OmTile): Kind {
    return kindOf(this.sources().get(tile.sourceId)?.kind ?? 'movie');
  }

  /** What a clip of its kind can be set to (a film's view is set apart). */
  protected clipAttributesOf(tile: OmTile | undefined): Kind['attributes'] {
    const kind = tile ? this.tileKind(tile) : this.kind();
    return kind.id === 'movie' ? [] : kind.attributes.filter((a) => a.options.length > 1);
  }

  /** What the selected clips can be set to: of the first one's kind. */
  protected readonly clipAttributes = computed(() => this.clipAttributesOf(this.clipSelection()[0] ?? this.omTiles().find((t) => this.positionMs() >= t.startMs && this.positionMs() < t.endMs)));

  private setSource(source: SourceAsset): void {
    this.sources.update((all) => new Map(all).set(source.id, source));
  }
  protected readonly positionMs = signal(0);
  protected readonly caretContext = signal<CaretContext>(null);
  /** A clip (or contiguous range of clips) selected for clip formatting --
   * either a plain click on one clip, or a native drag-selection spanning
   * several (see onSelectionChange/clipsInSelection). A separate concern
   * from caretContext: only one of the two shows a format section at a
   * time. */
  protected readonly clipSelection = signal<OmTile[]>([]);
  /** Keys of the texts (paragraph texts, texts between clips) a selection
   * covers at least one character of. */
  protected readonly textSelection = signal<string[]>([]);
  /** Keys of the paragraphs a selection touches (their paragraph tags). */
  protected readonly paragraphSelection = signal<string[]>([]);
  /** Where in its first text the selection starts. */
  private readonly textSelectionStart = signal<{ key: string; offset: number } | null>(null);
  protected readonly formatEditorOpen = signal(false);

  /** The side panel's sections folded away, remembered in this browser. */
  private readonly closedSections = signal<string[]>(SequenceViewerComponent.readClosedSections());

  private static readClosedSections(): string[] {
    try {
      const value = JSON.parse(localStorage.getItem('seqcarto_closed_sections') ?? '[]');
      return Array.isArray(value) ? value.filter((v) => typeof v === 'string') : [];
    } catch {
      return [];
    }
  }

  protected sectionOpen(id: string): boolean {
    return !this.closedSections().includes(id);
  }

  protected toggleSection(id: string): void {
    this.closedSections.update((closed) => (closed.includes(id) ? closed.filter((c) => c !== id) : [...closed, id]));
    try {
      localStorage.setItem('seqcarto_closed_sections', JSON.stringify(this.closedSections()));
    } catch {
      // private window: it just isn't remembered
    }
  }
  /** Word's "Formatierungszeichen anzeigen"/¶ toggle -- found live: "mach
   * im Menü auch ein Zeichen, dass die Paragraphen- und andere
   * Formatierungszeichen angezeigt bzw ausgeblendet werden, die es auch
   * [in] Word gibt". Purely visual (CSS ::before/::after content, see
   * .show-marks in the stylesheet) -- never touches real DOM text, so it
   * can't affect caret placement/click resolution. */
  protected readonly showFormattingMarks = signal(false);
  protected readonly zoom = signal(readView().zoom);
  protected readonly error = signal<string | null>(null);
  protected readonly metaHeld = signal(false);
  protected readonly playing = signal(false);

  /** The mode the toolbar switches (asked for: a button, navigating
   * without holding Cmd). Navigating, a click sets the position, the
   * arrow keys step by a frame (Shift: by a clip), Space plays. */
  protected readonly viewerMode = signal<ViewerMode>(readViewerMode());

  protected setViewerMode(mode: ViewerMode): void {
    this.viewerMode.set(mode);
    try {
      localStorage.setItem(VIEWER_MODE_KEY, mode);
    } catch {
      // private window: it just isn't remembered
    }
    if (mode === 'navigate') {
      document.getSelection()?.removeAllRanges();
      (document.activeElement as HTMLElement | null)?.blur?.();
    }
  }

  /** Holding Cmd (Meta -- not Ctrl, which macOS already overloads as a
   * right-click/secondary-button simulator) while editing is a momentary
   * peek at navigate, same idea as holding Space to pan in a design tool. */
  protected readonly effectiveMode = computed<ViewerMode>(() => (this.viewerMode() === 'navigate' || this.metaHeld() || this.readOnly() ? 'navigate' : 'edit'));

  /** Only reading rights in the project: navigating, copying, nothing to
   * change (the API refuses it anyway). */
  protected readonly readOnly = signal(false);

  /** The text can be typed into. */
  protected readonly editable = computed(() => this.viewerMode() === 'edit' && !this.readOnly());

  /** Navigating: one frame (the kind's step) or, with Shift, to the
   * neighbouring clip's start, by the arrow keys. */
  private stepPosition(direction: 1 | -1, byClip: boolean): void {
    const length = this.sequence()?.current_revision?.length ?? 0;
    const here = Math.round(this.positionMs());
    let to: number;
    if (byClip) {
      const starts = [...this.clipRanges().map((c) => c.start), length];
      to = direction > 0 ? (starts.find((s) => s > here) ?? length) : ([...starts].reverse().find((s) => s < here) ?? 0);
    } else {
      // a film measured: its own frames, counted in the raw sequence it shows here
      const clip = this.clipHere();
      const fps = this.playSource()?.frame_rate;
      to = clip && fps
        ? clip.start + frameStep(clip.source_start + here - clip.start, fps, direction) - clip.source_start
        : here + direction * Math.max(1, this.kind().step || this.kind().min_clip);
    }
    this.seekTo(Math.min(Math.max(0, to), Math.max(0, length - 1)));
  }

  private readonly video = viewChild<ElementRef<HTMLVideoElement>>('video');
  private readonly pageScroll = viewChild<ElementRef<HTMLDivElement>>('pageScroll');
  private readonly pageEl = viewChild<ElementRef<HTMLDivElement>>('pageEl');
  private readonly bookStage = viewChild<ElementRef<HTMLDivElement>>('bookStage');
  private readonly bookWindow = viewChild<ElementRef<HTMLDivElement>>('bookWindow');
  private readonly bookCloneHost = viewChild<ElementRef<HTMLDivElement>>('bookClones');

  // ---- Seitenlayout: the document's page (format, orientation, margins
  // in mm, default A4) and the page breaks the layout pass computes. ----

  protected readonly pageFormats: PageFormat[] = ['A4', 'A5', 'A3', 'Letter', 'Legal'];
  protected readonly marginControls = [
    { key: 'marginTop', label: 'Rand oben', short: '↑' },
    { key: 'marginBottom', label: 'Rand unten', short: '↓' },
    { key: 'marginLeft', label: 'Rand links', short: '←' },
    { key: 'marginRight', label: 'Rand rechts', short: '→' },
  ] as const;

  protected readonly pageSetup = computed<PageSetup>(() => ({ ...PAGE_DEFAULTS, ...(this.sequence()?.page ?? {}) }));

  /** Page geometry in CSS px. */
  protected readonly pageGeometry = computed(() => {
    const setup = this.pageSetup();
    const [w, h] = PAGE_FORMAT_MM[setup.format] ?? PAGE_FORMAT_MM.A4;
    const [width, height] = setup.orientation === 'landscape' ? [h, w] : [w, h];
    return {
      width: Math.round(width * MM_TO_PX),
      height: Math.round(height * MM_TO_PX),
      top: setup.marginTop * MM_TO_PX,
      right: setup.marginRight * MM_TO_PX,
      bottom: setup.marginBottom * MM_TO_PX,
      left: setup.marginLeft * MM_TO_PX,
    };
  });

  protected readonly pageCount = signal(1);
  protected readonly pageIndexes = computed(() => Array.from({ length: this.pageCount() }, (_, i) => i));

  /** Doppelseiten: the pages side by side in a row (scrolling sideways),
   * two of them fitting the view -- like "Seite an Seite" in a word
   * processor. The flow is then laid out in CSS columns, one per page;
   * the browser itself breaks it onto the next page. */
  protected readonly spread = signal(readView().mode === 'spread');
  /** In the book view the pages touch, like an open book. */
  protected readonly spreadGap = 0;

  /** The chosen view: Seitenbreite, Gesamte Seite or Doppelseiten --
   * three choices, not toggles (found live: a second click on
   * Doppelseiten jumped back and forth). Null after zooming by hand in
   * the single-page view. Kept fitted when the window is resized. */
  protected readonly viewMode = signal<ViewMode>(readView().mode);

  /** Book view: two pages over the whole width (found live: "erste
   * Seite allein, dann 2 Seiten über die ganze Breite, die auch
   * zusammenstoßen"). */
  protected showSpread(): void {
    this.viewMode.set('spread');
    if (!this.spread()) {
      this.setSpread(true);
      setTimeout(() => this.fitWidth(), 0);
    } else {
      this.fitWidth();
    }
  }

  private refitView(): void {
    const mode = this.viewMode();
    if (mode === 'width' || mode === 'spread') {
      this.fitWidth();
    } else if (mode === 'page') {
      this.fitPage();
    }
  }

  private setSpread(on: boolean): void {
    this.spread.set(on);
  }

  /** Seitenbreite / Gesamte Seite are views of a single page -- found
   * live: from the Doppelseiten view there was no way back to them. They
   * leave it first, then fit once it is laid out. */
  protected showPageWidth(): void {
    this.viewMode.set('width');
    this.leaveSpreadThen(() => this.fitWidth());
  }

  protected showWholePage(): void {
    this.viewMode.set('page');
    this.leaveSpreadThen(() => this.fitPage());
  }

  private leaveSpreadThen(fit: () => void): void {
    if (this.spread()) {
      this.setSpread(false);
      setTimeout(fit, 0);
    } else {
      fit();
    }
  }

  protected pageSheetTop(index: number): number {
    return this.spread() ? 0 : index * (this.pageGeometry().height + PAGE_GAP_PX);
  }

  /** Doppelseiten like a book: the first page alone on the right, then
   * always two side by side -- one empty page slot before page 1. */
  protected pageSheetLeft(index: number): number | null {
    return this.spread() ? (index + 1) * (this.pageGeometry().width + this.spreadGap) : null;
  }

  /** Left or right page of its spread (page 1 is a right page). */
  protected isLeftPage(index: number): boolean {
    return (index + 1) % 2 === 0;
  }

  /** The page in the book view: an empty slot before page 1, the pages,
   * and an empty slot after the last one when it is a left page -- so
   * the last spread can be shown on its own like every other. The flow
   * gets exactly one column per page (column-count, not just a minimum
   * width -- found live: with rounding the browser sometimes made one
   * column fewer and wider, and lines ran over the pages). */
  protected spreadWidth(): number {
    const geo = this.pageGeometry();
    return this.spreadSlots() * (geo.width + this.spreadGap) - this.spreadGap;
  }

  /** Columns of the flow in the book view: one per page plus a spare one.
   * Found in WebKit (Safari): with column-count 1 it doesn't lay out
   * columns at all -- the text ran down out of the single page and the
   * page count never grew past 1. The spare column is never drawn; once
   * the text reaches it, the next pass counts one page more. */
  protected spreadColumns(): number {
    return this.pageCount() + 1;
  }

  /** Page slots: the empty one before page 1, the columns, and one more
   * to make the count even (the last row of the book is complete). */
  private spreadSlots(): number {
    const slots = this.spreadColumns() + 1;
    return slots + (slots % 2);
  }

  /** Right padding in the book view: page's right margin plus the slots
   * after the last column. */
  protected spreadPaddingRight(): number {
    const geo = this.pageGeometry();
    return geo.right + (this.spreadSlots() - 1 - this.spreadColumns()) * (geo.width + this.spreadGap);
  }

  /** Safari (WebKit) reports the boxes inside the CSS-zoomed page divided
   * by the zoom -- unlike the coordinates of mouse events and of
   * everything outside the page (found with WebKit: the caret on a later
   * page seemed far below the view, and the book scrolled away while
   * typing). Multiplying a box inside the page by this factor gives
   * client coordinates; 1 in Firefox and Chrome. */
  private pageRectFactor(): number {
    const sheet = this.pageEl()?.nativeElement.querySelector<HTMLElement>('.page-sheet');
    if (!sheet || sheet.offsetWidth <= 0) {
      return 1;
    }
    const reported = sheet.getBoundingClientRect().width / sheet.offsetWidth;
    return reported > 0 ? this.zoom() / reported : 1;
  }

  /** Left padding of the page in the Doppelseiten view: the empty slot
   * before page 1 plus page 1's own left margin. */
  protected spreadPaddingLeft(): number {
    const geo = this.pageGeometry();
    return geo.width + this.spreadGap + geo.left;
  }

  protected pagesHeight(): number {
    return this.pageCount() * (this.pageGeometry().height + PAGE_GAP_PX) - PAGE_GAP_PX;
  }

  protected async updatePage(changes: Partial<PageSetup>): Promise<void> {
    return this.undoable('Seite einrichten', () => this.updatePageImpl(changes));
  }

  private async updatePageImpl(changes: Partial<PageSetup>): Promise<void> {
    const sequence = this.sequence();
    if (!sequence) {
      return;
    }
    // optimistic, so the layout follows immediately
    this.sequence.set({ ...sequence, page: { ...sequence.page, ...changes } });
    try {
      const updated = await this.sequencesService.updateSequence(sequence.id, { page: changes });
      this.sequence.update((current) => (current ? { ...current, page: updated.page } : current));
    } catch {
      this.sequence.update((current) => (current ? { ...current, page: sequence.page } : current));
      this.error.set('Seiteneinstellung konnte nicht gespeichert werden.');
    }
  }

  protected onPageFormatChange(event: Event): void {
    void this.updatePage({ format: (event.target as HTMLSelectElement).value as PageFormat });
  }

  protected adjustMargin(key: 'marginTop' | 'marginRight' | 'marginBottom' | 'marginLeft', delta: number): void {
    const value = Math.min(100, Math.max(0, this.pageSetup()[key] + delta));
    if (value !== this.pageSetup()[key]) {
      void this.updatePage({ [key]: value });
    }
  }

  private readonly flowRoot = viewChild<ElementRef<HTMLDivElement>>('flowRoot');
  private readonly injector = inject(Injector);
  private dragging = false;

  /** The document's clips, with the pictures drawn for them. */
  protected readonly omTiles = computed<OmTile[]>(() =>
    this.sources().size ? omTilesOf(this.sequence()?.current_revision?.placements ?? [], new Map([...this.sources()].map(([id, s]) => [id, s.derivatives]))) : [],
  );
  protected readonly videoUrl = () => (this.playSource() && this.kind().playback !== 'none' ? this.sourcesService.fileUrl(this.playSource()!.id) : '');
  protected readonly sortedTags = computed<StructureTag[]>(() =>
    [...(this.sequence()?.current_revision?.tags ?? [])].sort(
      (a, b) => a.at - b.at || a.ordinal - b.ordinal || a.level - b.level,
    ),
  );

  protected readonly allStyles = computed<ParagraphStyle[]>(() => this.sequence()?.styles ?? []);

  /** The paragraph (its tag) each clip sits in -- a clip row's line
   * spacing is the paragraph's. */
  protected readonly tileParagraphTag = computed(() => {
    const map = new Map<string, StructureTag>();
    for (const para of this.flowParagraphs()) {
      for (const item of para.items) {
        if (item.kind === 'clip' && para.headingTag) {
          map.set(item.tile.key, para.headingTag);
        }
      }
    }
    return map;
  });
  /** Absatz-Styles: alignment, indent, line spacing, space before/after. */
  protected readonly paragraphStyles = computed<ParagraphStyle[]>(() =>
    this.allStyles().filter((s) => s.target === 'paragraph'),
  );
  /** Zeichen-Styles: how text and clips (the words) look. */
  protected readonly characterStyles = computed<ParagraphStyle[]>(() =>
    this.allStyles().filter((s) => s.target === 'character'),
  );

  /** The flow grouped into paragraph blocks, read in sequence order: at
   * each position first its tags (by ordinal), then the clip starting
   * there. A level-1 tag starts a new block, a level-2 tag is text inside
   * the current one. Several level-1 tags at one position give empty or
   * text-only paragraphs in a row ("3x Return = 3 leere Absätze"); tags
   * at the sequence end come after the last clip. */
  protected readonly flowParagraphs = computed<FlowParagraph[]>(() => {
    const tiles = this.omTiles();
    const groups: FlowParagraph[] = [];
    let current: FlowParagraph | null = null;
    const block = (): FlowParagraph => (current ??= { headingTag: null, items: [] });
    let ti = 0;
    for (const tag of this.sortedTags()) {
      while (ti < tiles.length && tiles[ti].startMs < tag.at) {
        block().items.push({ kind: 'clip', tile: tiles[ti++] });
      }
      if (tag.level === HEADING_LEVEL) {
        if (current) {
          groups.push(current);
        }
        current = { headingTag: tag, items: [] };
      } else {
        block().items.push({ kind: 'cut', tag });
      }
    }
    while (ti < tiles.length) {
      block().items.push({ kind: 'clip', tile: tiles[ti++] });
    }
    if (current) {
      groups.push(current);
    }
    return groups;
  });

  // Tracked by position, never tag id -- every structural edit (a title
  // sync included) forks the revision and regenerates every tag's id.
  // Found live: tracking by id made each title save rebuild the whole
  // paragraph's DOM mid-typing, throwing the caret back to the title's
  // start ("Hallo" got saved as "ollHa").
  protected trackParagraph(para: FlowParagraph): string {
    return para.headingTag ? `p:${this.tagKey(para.headingTag)}` : 'leading';
  }

  protected trackFlowItem(item: FlowItem): string {
    return item.kind === 'clip' ? `clip:${item.tile.key}` : `cut:${this.tagKey(item.tag)}`;
  }

  /** Identifies a tag across revision forks (ids are regenerated on every
   * fork; position + ordinal + level is unique and survives). */
  protected tagKey(tag: StructureTag): string {
    return `${tag.at}:${tag.ordinal}:${tag.level}`;
  }

  private tagByKey(key: string): StructureTag | undefined {
    return this.sortedTags().find((t) => this.tagKey(t) === key);
  }

  /** Formatting (style assignment, bold/size/indent/...) only makes sense
   * while the caret actually sits inside a title's text, never on a fine
   * cut (no text of its own) or a bare gap. */
  protected readonly canFormatText = computed<boolean>(() => this.caretContext()?.kind === 'title');

  /** The paragraph the caret is in (wherever in it), or the one holding
   * the first selected clip: the last paragraph start before that point
   * in sequence order. */
  protected readonly paragraphTag = computed<StructureTag | null>(() => {
    const ctx = this.caretContext();
    if (ctx?.kind === 'title') {
      return ctx.tag;
    }
    let at: number;
    let ordinal: number;
    if (ctx?.kind === 'cut') {
      ({ at, ordinal } = ctx.tag);
    } else if (ctx?.kind === 'gap' || ctx?.kind === 'end') {
      ({ at, ordinal } = ctx);
    } else {
      const tile = this.clipSelection()[0];
      if (!tile) {
        // a selection without clips: the first paragraph it touches --
        // found live: with text selected, Blocksatz couldn't be set
        const key = this.paragraphSelection()[0];
        return key ? (this.tagByKey(key) ?? null) : null;
      }
      at = tile.startMs;
      ordinal = Number.POSITIVE_INFINITY;
    }
    let found: StructureTag | null = null;
    for (const t of this.sortedTags()) {
      if (t.at > at || (t.at === at && t.ordinal >= ordinal)) {
        break;
      }
      if (t.level === HEADING_LEVEL) {
        found = t;
      }
    }
    return found;
  });

  protected readonly canFormatClip = computed<boolean>(() => this.clipSelection().length > 0);

  protected readonly colorPalette = ['#211c1a', '#0f766e', '#b45309', '#b91c1c', '#1d4ed8', '#6d28d9'];
  protected readonly fontChoices = ['Georgia, serif', '"Helvetica Neue", Arial, sans-serif', '"Courier New", monospace'];
  protected readonly clipViews: { id: ClipView; label: string; available: boolean }[] = [
    { id: 'om', label: 'OM-Image', available: true },
    { id: 'motion', label: 'Motion', available: false },
    { id: 'sonogram', label: 'Sonogramm', available: false },
  ];
  protected readonly fontLabels: Record<string, string> = {
    'Georgia, serif': 'Georgia',
    '"Helvetica Neue", Arial, sans-serif': 'Helvetica',
    '"Courier New", monospace': 'Courier',
  };
  protected readonly alignChoices: Array<'left' | 'center' | 'right' | 'justify'> = ['left', 'center', 'right', 'justify'];
  protected readonly alignLabel: Record<'left' | 'center' | 'right' | 'justify', string> = {
    left: 'Linksbündig',
    center: 'Zentriert',
    right: 'Rechtsbündig',
    justify: 'Blocksatz',
  };


  constructor(
    route: ActivatedRoute,
    private readonly sequencesService: SequencesService,
    private readonly sourcesService: SourcesService,
    private readonly analysisService: AnalysisService,
    private readonly sanitizer: DomSanitizer,
    private readonly projectsService: ProjectsService,
    private readonly dialogs: DialogsService,
  ) {
    this.projectId = route.snapshot.paramMap.get('id')!;
    this.sequenceId = route.snapshot.paramMap.get('sequenceId')!;
    void inject(KindsService).load();
    void this.load();
    afterEveryRender(() => this.layoutIfNeeded());
    // remember the view
    effect(() => {
      const view = { mode: this.viewMode(), zoom: this.zoom() };
      try {
        localStorage.setItem(VIEW_STORAGE_KEY, JSON.stringify(view));
      } catch {
        // private window etc.: just not remembered
      }
    });
    // Mouse moves and scrolling run outside Angular -- found live: every
    // single one re-rendered the page and re-ran the whole layout, so a
    // trackpad's scroll events arrived far apart on a larger document.
    const zone = inject(NgZone);
    const onMove = (event: PointerEvent) => {
      this.onGlobalPointerMove(event, zone);
      this.bookRowUnderPointer(event);
    };
    const onDown = () => (this.pointerHeld = true);
    const onUp = () => (this.pointerHeld = false);
    zone.runOutsideAngular(() => {
      document.addEventListener('pointermove', onMove);
      document.addEventListener('pointerdown', onDown, true);
      document.addEventListener('pointerup', onUp, true);
      document.addEventListener('pointercancel', onUp, true);
      document.addEventListener('scroll', this.onBookScrollListener, true);
    });
    // raw sequences the document comes to show (put in, or back by undo)
    effect(() => {
      const known = this.sources();
      const wanted = [...new Set((this.sequence()?.current_revision?.placements ?? []).map((p) => p.source_id))].filter((id) => !known.has(id));
      if (known.size && wanted.length) {
        untracked(() => wanted.forEach((id) => void this.sourcesService.get(id).then((s) => this.setSource(s), () => undefined)));
      }
    });
    effect(() => {
      if (this.omTiles().some(isPending) || [...this.tileLooks().values()].some((l) => l.missingVariant)) {
        untracked(() => void this.drawMissingClips());
      }
    });
    inject(DestroyRef).onDestroy(() => {
      document.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerdown', onDown, true);
      document.removeEventListener('pointerup', onUp, true);
      document.removeEventListener('pointercancel', onUp, true);
      document.removeEventListener('scroll', this.onBookScrollListener, true);
      if (this.bookCloneTimer) {
        clearTimeout(this.bookCloneTimer);
      }
      this.layoutObserver?.disconnect();
      // found live: the browser kept fetching the film after leaving the
      // sequence, holding connections the next page's requests waited for
      const video = this.video()?.nativeElement;
      if (video) {
        video.pause();
        video.removeAttribute('src');
        video.load();
      }
    });
  }

  // ---- layout only when the document changed. It used to run after every
  // render -- every mouse move, caret move, playback tick -- measuring the
  // whole flow each time. Now a MutationObserver on the page says when
  // something that can move text or clips changed (text, structure,
  // styles, a loaded image); the layout's own changes are dropped. ----

  private layoutObserver: MutationObserver | null = null;
  private layoutDirty = true;
  private layoutScheduled = false;

  private layoutIfNeeded(): void {
    const page = this.pageEl()?.nativeElement;
    if (!page) {
      return;
    }
    if (!this.layoutObserver) {
      this.layoutObserver = new MutationObserver((records) => {
        if (records.some((r) => this.affectsLayout(r))) {
          this.requestLayout();
        } else if (records.some((r) => !(r.target as Element).closest?.('.cursor-line'))) {
          // a selection highlight etc.: the copies of the other rows too
          this.scheduleBookClones();
        }
      });
      this.layoutObserver.observe(page, { subtree: true, childList: true, characterData: true, attributes: true, attributeOldValue: true });
      // an image's size is only known once it has loaded
      page.addEventListener('load', () => this.requestLayout(), true);
      document.fonts?.addEventListener?.('loadingdone', () => this.requestLayout());
      this.layoutDirty = true;
    }
    if (this.layoutObserver.takeRecords().some((r) => this.affectsLayout(r))) {
      this.layoutDirty = true;
    }
    if (!this.layoutDirty) {
      return;
    }
    this.layoutDirty = false;
    this.layoutPass();
    // the layout's own spacers, paddings and classes
    this.layoutObserver.takeRecords();
  }

  /** Lays out again soon (once per frame, however many changes). */
  private requestLayout(): void {
    this.layoutDirty = true;
    if (this.layoutScheduled) {
      return;
    }
    this.layoutScheduled = true;
    requestAnimationFrame(() => {
      this.layoutScheduled = false;
      this.layoutIfNeeded();
    });
  }

  /** Changes that only restyle (selection highlights, the playback
   * cursor, buttons) can't move anything on the page. */
  private affectsLayout(record: MutationRecord): boolean {
    if (record.type !== 'attributes') {
      return true;
    }
    const target = record.target as Element;
    if (target.closest?.('.cursor-line')) {
      return false;
    }
    const name = record.attributeName ?? '';
    if (name.startsWith('data-') || name === 'aria-hidden' || name === 'title' || name === 'contenteditable') {
      return false;
    }
    if (name === 'class') {
      const before = new Set((record.oldValue ?? '').split(/\s+/).filter(Boolean));
      const after = new Set(Array.from(target.classList));
      const changed = [...before].filter((c) => !after.has(c)).concat([...after].filter((c) => !before.has(c)));
      return changed.some((c) => !RESTYLE_ONLY_CLASSES.has(c));
    }
    return true;
  }

  // ---- Buchansicht: the spreads one below the other, scrolled down like
  // any document (found live: "das Scrollen in der Doppelseite soll auch
  // nach unten gehen") -- page 1 alone on the right, below it 2/3, then
  // 4/5. The flow itself stays one row of CSS columns (one per page, the
  // browser breaks it onto the pages); a row of the book is a window onto
  // two of those columns. Only one window holds the real, editable page --
  // the row under the mouse, else the row with the caret; the other rows
  // show non-interactive copies of it, refreshed after changes. (Wrapping
  // columns into rows natively -- column-wrap/column-height -- exists in
  // Chrome only, not in Safari.) ----

  private bookRow = 0;
  private readonly onBookScrollListener = (event: Event) => {
    if (event.target === this.pageScroll()?.nativeElement) {
      this.onBookScroll();
    }
  };
  private bookKey = '';
  private bookCloneVersion = 0;
  private readonly bookClones = new Map<number, { el: HTMLElement; version: number }>();
  private bookCloneTimer: ReturnType<typeof setTimeout> | null = null;
  private bookScrollScheduled = false;
  private pointerHeld = false;
  private lastPointer = { x: -1, y: -1 };

  /** Rows of the book: page 1 alone, then two pages each. */
  protected bookRows(): number {
    return Math.ceil((this.pageCount() + 1) / 2);
  }

  protected bookRowStride(): number {
    return (this.pageGeometry().height + PAGE_GAP_PX) * this.zoom();
  }

  protected bookHeight(): number {
    return this.bookRows() * this.bookRowStride() - PAGE_GAP_PX * this.zoom();
  }

  protected bookWidth(): number {
    return 2 * (this.pageGeometry().width + this.spreadGap) * this.zoom() - this.spreadGap * this.zoom();
  }

  /** Puts the real page into its row and shows copies in the other rows
   * that are in view (plus one row either side). */
  private syncBook(): void {
    const win = this.bookWindow()?.nativeElement;
    const host = this.bookCloneHost()?.nativeElement;
    const scroller = this.pageScroll()?.nativeElement;
    if (!win || !host || !scroller) {
      return;
    }
    if (!this.spread()) {
      if (this.bookKey) {
        win.style.left = '';
        win.style.top = '';
        host.replaceChildren();
        this.bookClones.clear();
        this.bookKey = '';
        this.bookRow = 0;
      }
      return;
    }
    const rows = this.bookRows();
    this.bookRow = Math.max(0, Math.min(rows - 1, this.bookRow));
    const geo = this.pageGeometry();
    const zoom = this.zoom();
    const key = `${zoom}|${rows}|${geo.width}|${geo.height}`;
    if (key !== this.bookKey) {
      host.replaceChildren();
      this.bookClones.clear();
      this.bookKey = key;
    }
    this.placeBookWindow(win, this.bookRow);
    const stride = this.bookRowStride();
    const stageTop = (this.bookStage()?.nativeElement.offsetTop ?? 0);
    const first = Math.max(0, Math.floor((scroller.scrollTop - stageTop) / stride) - 1);
    const last = Math.min(rows - 1, Math.floor((scroller.scrollTop + scroller.clientHeight - stageTop) / stride) + 1);
    for (const [row, clone] of this.bookClones) {
      if (row < first || row > last) {
        clone.el.remove();
        this.bookClones.delete(row);
      }
    }
    for (let row = first; row <= last; row++) {
      const existing = this.bookClones.get(row);
      if (row === this.bookRow) {
        if (existing) {
          existing.el.hidden = true;
        }
        continue;
      }
      if (existing && existing.version === this.bookCloneVersion) {
        existing.el.hidden = false;
        continue;
      }
      const own = this.bookRowClone(win, row);
      const clone = own?.el ?? this.inertClone(win, true);
      if (own) {
        this.placeBookWindow(clone, row, own.column);
      } else {
        this.placeBookWindow(clone, row);
      }
      if (existing) {
        existing.el.replaceWith(clone);
      } else {
        host.append(clone);
      }
      if (own && !own.settle()) {
        // laid out differently on its own: the whole document after all
        const whole = this.inertClone(win, true);
        this.placeBookWindow(whole, row);
        clone.replaceWith(whole);
        this.bookClones.set(row, { el: whole, version: this.bookCloneVersion });
        continue;
      }
      this.bookClones.set(row, { el: clone, version: this.bookCloneVersion });
    }
  }

  private inertClone(win: HTMLElement, deep: boolean): HTMLElement {
    const clone = win.cloneNode(deep) as HTMLElement;
    clone.removeAttribute('id');
    clone.classList.add('book-clone');
    clone.setAttribute('inert', '');
    clone.setAttribute('aria-hidden', 'true');
    for (const el of Array.from(clone.querySelectorAll('[contenteditable]'))) {
      el.setAttribute('contenteditable', 'false');
    }
    return clone;
  }

  /** A copy of the page with only what one row shows: its two pages and
   * the lines on them -- copying, laying out and repainting the whole
   * document once per row added up for a long film. The kept lines are
   * laid out from the top of the column the first of them is in (`column`,
   * the first one of the copy); lines break as in the original since
   * Blocksatz is already written into them. `settle`, once the copy is in
   * the document, moves them to exactly where they are in the original --
   * and is false if they are not where they should be, down to the last. */
  private bookRowClone(win: HTMLElement, row: number): { el: HTMLElement; column: number; settle: () => boolean } | null {
    const page = this.pageEl()?.nativeElement;
    const root = this.flowRoot()?.nativeElement;
    const frame = this.pageFrame();
    if (!page || !root || !frame || page.parentElement !== win) {
      return null;
    }
    const firstColumn = 2 * row - 1;
    const lastColumn = 2 * row;
    // (the page's right edge belongs to it: half a pixel inside)
    const columnAt = (x: number) => Math.floor((x - frame.left) / frame.stride);
    const span = (rects: DOMRect[]) => ({
      from: Math.min(...rects.map((r) => columnAt(r.left + 0.5))),
      to: Math.max(...rects.map((r) => columnAt(Math.max(r.left + 0.5, r.right - 0.5)))),
    });
    const shows = (s: { from: number; to: number }) => s.to >= firstColumn && s.from <= lastColumn;

    /** What is copied, original and copy side by side, in reading order. */
    const pairs: { original: HTMLElement; copy: HTMLElement }[] = [];
    const copyWhole = (original: HTMLElement): HTMLElement => {
      const copy = original.cloneNode(true) as HTMLElement;
      pairs.push({ original, copy });
      return copy;
    };
    const flow = root.cloneNode(false) as HTMLElement;
    let column: number | null = null;
    for (const para of Array.from(root.children) as HTMLElement[]) {
      const paraSpan = span([para.getBoundingClientRect()]);
      if (!shows(paraSpan)) {
        if (paraSpan.from > lastColumn) {
          break;
        }
        continue;
      }
      if (paraSpan.from >= firstColumn && paraSpan.to <= lastColumn) {
        column ??= paraSpan.from;
        flow.append(copyWhole(para));
        continue;
      }
      // a paragraph running on from the row before or into the next
      const children = Array.from(para.children) as HTMLElement[];
      const pieces = children.flatMap((child) =>
        child.classList.contains('splittable')
          ? (Array.from(child.querySelectorAll('.clip-part')) as HTMLElement[]).map((el) => ({ el, child }))
          : [{ el: child, child }],
      );
      const measured = pieces.map((piece) => {
        const rects = Array.from(piece.el.getClientRects());
        return { ...piece, rects, span: rects.length ? span(rects) : null };
      });
      let start = measured.findIndex((m) => m.span && shows(m.span));
      if (start < 0) {
        continue;
      }
      // a text begun further up: from the start of the line it begins in
      const line = measured[start].rects[0];
      while (start > 0) {
        const before = measured[start - 1];
        const rect = before.rects[before.rects.length - 1];
        const sameLine = rect && before.span?.to === measured[start].span?.from && rect.left <= line.left && rect.bottom > line.top && rect.top < line.bottom;
        if (!sameLine && before.rects.length) {
          break;
        }
        start--;
      }
      const shell = para.cloneNode(false) as HTMLElement;
      if (start > 0) {
        shell.style.marginTop = '0';
        shell.style.paddingTop = '0';
        shell.style.breakBefore = '';
        shell.classList.remove('page-break-before');
      }
      column ??= measured[start].span?.from ?? paraSpan.from;
      const clips = new Map<HTMLElement, HTMLElement>();
      for (const m of measured.slice(start)) {
        if (m.span && m.span.from > lastColumn) {
          break;
        }
        if (m.el === m.child) {
          shell.append(copyWhole(m.el));
          continue;
        }
        let clip = clips.get(m.child);
        if (!clip) {
          clip = m.child.cloneNode(false) as HTMLElement;
          clips.set(m.child, clip);
          shell.append(clip);
        }
        clip.append(copyWhole(m.el));
      }
      flow.append(shell);
    }

    const first = column ?? Math.max(0, firstColumn);
    const pageWidth = this.pageGeometry().width + this.spreadGap;
    const pageCopy = page.cloneNode(false) as HTMLElement;
    let sheetCopy: { el: HTMLElement; index: number } | null = null;
    let index = -1;
    for (const child of Array.from(page.children) as HTMLElement[]) {
      if (child === root) {
        pageCopy.append(flow);
      } else if (child.classList.contains('page-sheet')) {
        index++;
        if (index === firstColumn || index === lastColumn) {
          const el = child.cloneNode(true) as HTMLElement;
          el.style.left = `${(index + 1 - first) * pageWidth}px`;
          pageCopy.append(el);
          sheetCopy ??= { el, index };
        }
      } else {
        pageCopy.append(child.cloneNode(true));
      }
    }
    const sheet = sheetCopy;
    if (!sheet) {
      return null;
    }
    // only as many columns as it needs (WebKit lays out none with one)
    const columns = lastColumn - first + 2;
    pageCopy.style.columnCount = String(columns);
    pageCopy.style.width = `${(columns + 1) * pageWidth - this.spreadGap}px`;
    pageCopy.style.paddingRight = `${this.pageGeometry().right}px`;
    const el = this.inertClone(win, false);
    el.append(pageCopy);
    flow.setAttribute('contenteditable', 'false');
    for (const editable of Array.from(flow.querySelectorAll('[contenteditable]'))) {
      editable.setAttribute('contenteditable', 'false');
    }

    const settle = (): boolean => {
      const visible = pairs.filter((pair) => pair.original.getClientRects().length > 0);
      if (!visible.length) {
        return true;
      }
      const sheetBox = sheet.el.getBoundingClientRect();
      const left = sheetBox.left - (sheet.index - first) * frame.stride;
      /** How far a copy is from its place, at its start or end. */
      const off = (pair: { original: HTMLElement; copy: HTMLElement }, end: boolean) => {
        const corner = (e: HTMLElement) => {
          const rects = e.getClientRects();
          return rects.length ? rects[end ? rects.length - 1 : 0] : e.getBoundingClientRect();
        };
        const was = corner(pair.original);
        const is = corner(pair.copy);
        return {
          x: is.left - left - (was.left - frame.left - first * frame.stride),
          y: end ? is.bottom - sheetBox.top - (was.bottom - frame.top) : is.top - sheetBox.top - (was.top - frame.top),
        };
      };
      flow.style.marginTop = `${-off(visible[0], false).y / frame.scale}px`;
      const start = off(visible[0], false);
      const last = visible[visible.length - 1];
      const end = off(last, true);
      // what runs on into the next row ends elsewhere in the original
      const endsHere = span(Array.from(last.original.getClientRects())).to <= lastColumn;
      return Math.hypot(start.x, start.y) < 1.5 && (!endsHere || Math.hypot(end.x, end.y) < 1.5);
    };
    return { el, column: first, settle };
  }

  /** A row's window: moved down to its row and left by two pages a row,
   * so pages 2r and 2r+1 (slot 0 is the empty one before page 1) show.
   * `column`: the column a copy of a single row starts with. */
  private placeBookWindow(el: HTMLElement, row: number, column = 0): void {
    const zoom = this.zoom();
    el.style.left = `${(column - row * 2) * (this.pageGeometry().width + this.spreadGap) * zoom}px`;
    el.style.top = `${row * this.bookRowStride()}px`;
  }

  /** The copies show the page as it was; after a change they're renewed
   * once typing pauses, not on every keystroke. */
  private scheduleBookClones(): void {
    if (!this.spread()) {
      return;
    }
    this.bookCloneVersion++;
    if (this.bookCloneTimer) {
      clearTimeout(this.bookCloneTimer);
    }
    this.bookCloneTimer = setTimeout(() => {
      this.bookCloneTimer = null;
      this.syncBook();
    }, 150);
  }

  private setBookRow(row: number): void {
    if (row === this.bookRow) {
      return;
    }
    // the row being left keeps showing what it shows now
    const old = this.bookClones.get(this.bookRow);
    if (old) {
      old.el.remove();
      this.bookClones.delete(this.bookRow);
    }
    this.bookRow = row;
    this.syncBook();
  }

  private onBookScroll(): void {
    if (!this.spread() || this.bookScrollScheduled) {
      return;
    }
    this.bookScrollScheduled = true;
    requestAnimationFrame(() => {
      this.bookScrollScheduled = false;
      this.syncBook();
    });
  }

  /** The row under the mouse gets the real page, so whatever is clicked
   * is the real thing -- not while a button is held (a selection being
   * dragged stays where it started). */
  private bookRowUnderPointer(event: PointerEvent): void {
    const stage = this.bookStage()?.nativeElement;
    const moved = event.clientX !== this.lastPointer.x || event.clientY !== this.lastPointer.y;
    this.lastPointer = { x: event.clientX, y: event.clientY };
    // only a real move: Safari also sends one when the page scrolls under
    // a resting mouse, which pulled the real page away from the caret
    if (!this.spread() || !stage || event.buttons !== 0 || !moved) {
      return;
    }
    const rect = stage.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) {
      return;
    }
    const row = Math.floor((event.clientY - rect.top) / this.bookRowStride());
    if (row >= 0 && row < this.bookRows()) {
      this.setBookRow(row);
    }
  }

  /** Where a caret is: its own box, else the character or element right
   * next to it -- never a whole paragraph's box, which can run over
   * several pages and would put the caret on the wrong one. */
  private caretBox(range: Range, node: Node, offset: number): DOMRect | null {
    const own = range.getClientRects()[0];
    if (own && own.height > 0) {
      return own;
    }
    if (node.nodeType === Node.TEXT_NODE) {
      const len = (node as Text).length;
      if (len > 0) {
        const around = document.createRange();
        around.setStart(node, Math.max(0, Math.min(offset, len - 1)));
        around.setEnd(node, Math.min(len, Math.max(offset, 1)));
        const rects = around.getClientRects();
        const r = rects[rects.length - 1];
        if (r && r.height > 0) {
          return r;
        }
      }
      return null;
    }
    const after = node.childNodes[offset];
    const before = node.childNodes[offset - 1];
    for (const [child, last] of [[after, false], [before, true]] as const) {
      if (child instanceof Element) {
        const rects = child.getClientRects();
        const r = last ? rects[rects.length - 1] : rects[0];
        if (r && r.height > 0) {
          return r;
        }
      }
    }
    return null;
  }

  /** The caret moved onto a page of another row (typing, arrow keys):
   * that row gets the real page, scrolled into view. */
  private followCaretInBook(sel: Selection): void {
    const scroller = this.pageScroll()?.nativeElement;
    if (!this.spread() || this.pointerHeld || !scroller || !sel.focusNode) {
      return;
    }
    const range = document.createRange();
    range.setStart(sel.focusNode, sel.focusOffset);
    const rect = this.caretBox(range, sel.focusNode, sel.focusOffset);
    const frame = this.pageFrame();
    if (!rect || !frame) {
      return;
    }
    const row = Math.floor((this.columnOf(rect, frame) + 1) / 2);
    if (row < 0 || row >= this.bookRows()) {
      return;
    }
    this.setBookRow(row);
    const moved = range.getClientRects()[0] ?? rect;
    const factor = this.pageRectFactor();
    const top = moved.top * factor;
    const bottom = moved.bottom * factor;
    const view = scroller.getBoundingClientRect();
    if (top < view.top) {
      scroller.scrollTop -= view.top - top + 24;
    } else if (bottom > view.bottom) {
      scroller.scrollTop += bottom - view.bottom + 24;
    }
  }

  @HostListener('window:resize')
  protected onWindowResize(): void {
    this.refitView();
    this.requestLayout();
  }

  private layoutPass(): void {
    this.resetPageBreaks();
    this.justifyParagraphs();
    this.markClipBreaks();
    if (this.spread()) {
      this.removePageSpacers();
      this.forceColumnBreaks();
      this.countSpreadPages();
    } else {
      this.paginate();
    }
    this.syncBook();
    this.scheduleBookClones();
  }

  private removePageSpacers(): void {
    const root = this.flowRoot()?.nativeElement;
    for (const spacer of Array.from(root?.querySelectorAll<HTMLElement>('.page-spacer') ?? [])) {
      const parent = spacer.parentElement;
      spacer.remove();
      parent?.closest('.flow-title')?.normalize();
    }
  }

  /** Where the pages are, measured on the page sheets -- elements inside
   * the zoomed page, like everything the layout measures. Found live in
   * Safari: the zoomed page element itself reports its box differently
   * from its content under CSS zoom, so measuring against it put
   * Blocksatz and page counts off (gaps far too wide, pages missing). */
  private pageFrame(): { left: number; top: number; scale: number; sheets: DOMRect[]; stride: number } | null {
    const sheets = Array.from(this.pageEl()?.nativeElement.querySelectorAll<HTMLElement>('.page-sheet') ?? []);
    const first = sheets[0];
    if (!first || first.offsetWidth <= 0) {
      return null;
    }
    const rects = sheets.map((sh) => sh.getBoundingClientRect());
    const scale = rects[0].width / first.offsetWidth;
    const stride = rects.length > 1 && this.spread()
      ? rects[1].left - rects[0].left
      : (this.pageGeometry().width + (this.spread() ? this.spreadGap : PAGE_GAP_PX)) * scale;
    return { left: rects[0].left, top: rects[0].top, scale, sheets: rects, stride };
  }

  /** Seitenumbruch in the Doppelseiten view: a paragraph that starts a
   * new page is pushed to the top of the next column by its own top
   * padding (filling the rest of the current one). Found: Firefox knows
   * no forced column breaks at all (break-before: column isn't even
   * parsed); where the browser already broke there, it sits at a column
   * top and nothing happens. One after another -- each push moves the
   * paragraphs after it. */
  private forceColumnBreaks(): void {
    const root = this.flowRoot()?.nativeElement;
    const frame = this.pageFrame();
    if (!root || !frame) {
      return;
    }
    const geo = this.pageGeometry();
    const columnBottom = geo.height - geo.bottom;
    for (const para of Array.from(root.querySelectorAll<HTMLElement>('.flow-paragraph.page-break-before'))) {
      const y = (para.getBoundingClientRect().top - frame.top) / frame.scale;
      if (y <= geo.top + 0.5) {
        continue;
      }
      para.classList.add('page-pushed');
      para.style.paddingTop = `${Math.max(0, columnBottom - y + 1)}px`;
    }
  }

  /** Doppelseiten: as many pages as columns the flow fills -- up to the
   * page of its very last element. */
  private countSpreadPages(): void {
    const root = this.flowRoot()?.nativeElement;
    const frame = this.pageFrame();
    if (!root || !frame) {
      return;
    }
    let last: Element | null = root.lastElementChild;
    while (last && last.lastElementChild && !last.classList.contains('flow-gap')) {
      last = last.lastElementChild;
    }
    let count = 1;
    if (last) {
      const rect = last.getBoundingClientRect();
      count = Math.max(1, Math.floor((rect.left + rect.width / 2 - frame.left) / frame.stride) + 1);
    }
    if (this.pageCount() !== count) {
      this.pageCount.set(count);
    }
  }

  /** Which page (column) a box lies on in the Doppelseiten view; 0 in
   * the single-page view (one column). */
  private columnOf(rect: DOMRect, frame: { left: number; stride: number } | null): number {
    if (!this.spread() || !frame) {
      return 0;
    }
    return Math.floor((rect.left + rect.width / 2 - frame.left) / frame.stride);
  }

  /** Page-break spacers stay in the DOM between passes (only their height
   * is reset), so a pass that ends up with the same breaks doesn't move a
   * single node -- no churn under the caret. A zero-height spacer doesn't
   * affect layout. */
  private resetPageBreaks(): void {
    const root = this.flowRoot()?.nativeElement;
    for (const spacer of Array.from(root?.querySelectorAll<HTMLElement>('.page-spacer') ?? [])) {
      spacer.style.height = '0px';
    }
    for (const para of Array.from(root?.querySelectorAll<HTMLElement>('.flow-paragraph.page-pushed') ?? [])) {
      para.style.paddingTop = '';
      para.classList.remove('page-pushed');
    }
  }

  /** Seitenumbruch. Walks the flow's lines top to bottom; a line that would
   * cross the current page's bottom margin moves to the next page's top
   * margin. Mechanism: a zero-width spacer (vertical-align: top) inserted
   * right before the line's first item wraps onto the end of the previous
   * line and stretches that line down to the page bottom -- the same
   * thing for clips, text between clips, and a long clip divided across
   * lines. A paragraph's first line moves via the paragraph's own top
   * padding instead; a text run that wraps over several lines breaks
   * inside its own text (pushTextLine). A line taller than a whole page
   * just stays where it is. */
  private paginate(): void {
    const page = this.pageEl()?.nativeElement;
    const root = this.flowRoot()?.nativeElement;
    if (!page || !root) {
      return;
    }
    const geo = this.pageGeometry();
    const stride = geo.height + PAGE_GAP_PX;
    const contentTop = (k: number) => k * stride + geo.top;
    const contentBottom = (k: number) => k * stride + geo.height - geo.bottom;
    const used = new Set<HTMLElement>();
    let k = 0;
    let from = 0;
    for (let guard = 0; guard < 500; guard++) {
      const lines = this.measureLines(page, root);
      let i = from;
      const forcedBreak = (line: FlowLine) =>
        line.paragraphStart && !!line.first.closest('.flow-paragraph')?.classList.contains('page-break-before');
      while (
        i < lines.length &&
        lines[i].bottom <= contentBottom(k) + 0.5 &&
        // not the first line looked at on this page: that one already starts it
        !(i > from && forcedBreak(lines[i]) && lines[i].top > contentTop(k) + 0.5)
      ) {
        i++;
      }
      if (i >= lines.length) {
        const last = lines[lines.length - 1];
        const lastPage = last ? Math.max(0, Math.floor(last.bottom / stride)) : 0;
        if (this.pageCount() !== lastPage + 1) {
          this.pageCount.set(lastPage + 1);
        }
        break;
      }
      const line = lines[i];
      // The line already starts on a later page (below this one's area):
      // move on to that page.
      if (line.top >= contentTop(k + 1) - 0.5) {
        k++;
        from = i;
        continue;
      }
      // A text run breaks inside its own text; any other item that wraps
      // over several lines moves as a whole, from its first line.
      let target = i;
      const inText = lines[i].continuation && lines[i].first.classList.contains('flow-title');
      if (!inText) {
        while (target > 0 && lines[target].continuation) {
          target--;
        }
      }
      // Already the first line on this page: moving it gains nothing.
      const startsPage = lines[target].top <= contentTop(k) + 0.5 || (target > 0 && lines[target - 1].bottom <= contentTop(k) + 0.5);
      if (lines[target].top < contentTop(k) - 0.5 || startsPage) {
        // nothing sensible to move (taller than a page): let it overflow
        k++;
        from = i + 1;
        continue;
      }
      if (!(inText && this.pushTextLine(page, lines[target], contentTop(k + 1), used))) {
        while (target > 0 && lines[target].continuation) {
          target--;
        }
        this.pushLine(page, root, lines[target], contentTop(k + 1), used);
      }
      k++;
      from = target;
    }
    for (const spacer of Array.from(root.querySelectorAll<HTMLElement>('.page-spacer'))) {
      if (!used.has(spacer)) {
        const parent = spacer.parentElement;
        spacer.remove();
        // a spacer inside a text run split its text node: join it again
        parent?.closest('.flow-title')?.normalize();
      }
    }
  }

  private createPageSpacer(): HTMLElement {
    const spacer = document.createElement('span');
    spacer.className = 'page-spacer';
    spacer.contentEditable = 'false';
    // created here, so the component's (encapsulated) styles don't reach
    // it -- styled inline
    spacer.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:top;pointer-events:none';
    return spacer;
  }

  /** Breaks a text run at a page break, between two of its own lines: the
   * spacer goes into the text right after the previous line's last word
   * (before the space the browser breaks at), so it stays on that line and
   * stretches it down to the page bottom, as pushLine does between items.
   * False when no break position can be found. */
  private pushTextLine(page: HTMLElement, line: FlowLine, target: number, used: Set<HTMLElement>): boolean {
    const el = line.first;
    const text = el.textContent ?? '';
    const frame = this.pageFrame();
    const pageBox = () => frame ?? page.getBoundingClientRect();
    const scale = frame ? frame.scale : 1;
    const range = document.createRange();
    const charTop = (index: number): number | null => {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let rest = index;
      for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
        if (rest < n.length) {
          range.setStart(n, rest);
          range.setEnd(n, rest + 1);
          const rect = range.getClientRects()[0];
          return rect ? (rect.top - pageBox().top) / scale : null;
        }
        rest -= n.length;
      }
      return null;
    };
    // the line's first character: the first one below the previous line
    const mid = (line.prevTop + line.top) / 2;
    let lo = 0;
    let hi = text.length;
    while (lo < hi) {
      const m = (lo + hi) >> 1;
      const top = charTop(m);
      if (top !== null && top >= mid) {
        hi = m;
      } else {
        lo = m + 1;
      }
    }
    const start = lo;
    let at = start;
    while (at > 0 && (text[at - 1] === ' ' || text[at - 1] === '\u00a0')) {
      at--;
    }
    const point = this.textPoint(el, at);
    if (start >= text.length || at === 0 || !point) {
      return false;
    }
    let spacer: HTMLElement;
    const after = point.node.nextSibling;
    const before = point.node.previousSibling;
    if (point.offset === point.node.length && after instanceof HTMLElement && after.classList.contains('page-spacer')) {
      spacer = after;
    } else if (point.offset === 0 && before instanceof HTMLElement && before.classList.contains('page-spacer')) {
      spacer = before;
    } else {
      spacer = this.createPageSpacer();
      const rest = point.offset < point.node.length ? point.node.splitText(point.offset) : point.node.nextSibling;
      // the text node may sit in a formatted part (run span) of the title
      point.node.parentNode!.insertBefore(spacer, rest);
    }
    used.add(spacer);
    const measure = () => charTop(start) ?? target;
    let height = Math.max(0, line.top - line.prevTop);
    const apply = (extra: number) => {
      height = Math.max(0, height + extra);
      spacer.style.height = `${height}px`;
    };
    apply(target - measure());
    for (let n = 0; n < 4; n++) {
      const diff = target - measure();
      if (Math.abs(diff) < 0.5) {
        break;
      }
      apply(diff);
    }
    // Found live: when the line didn't move (the spacer not on the line
    // before it), the loop above only kept growing the spacer, pushing
    // everything after it down by a page. Give up on it instead -- the
    // caller then moves the whole run.
    if (Math.abs(target - measure()) > 1) {
      spacer.style.height = '0px';
      used.delete(spacer);
      return false;
    }
    return true;
  }

  private pushLine(page: HTMLElement, root: HTMLElement, line: FlowLine, target: number, used: Set<HTMLElement>): void {
    const first = line.first;
    const para = first.closest<HTMLElement>('.flow-paragraph');
    const measure = () => this.measureLines(page, root).find((l) => l.first === first && !l.continuation)?.top ?? target;
    let apply: (extra: number) => void;
    if (line.paragraphStart && para) {
      let padding = 0;
      para.classList.add('page-pushed');
      apply = (extra) => {
        padding = Math.max(0, padding + extra);
        para.style.paddingTop = `${padding}px`;
      };
    } else {
      let spacer = first.previousSibling as HTMLElement | null;
      if (!(spacer instanceof HTMLElement && spacer.classList.contains('page-spacer'))) {
        spacer = this.createPageSpacer();
        first.parentNode!.insertBefore(spacer, first);
      }
      used.add(spacer);
      const el = spacer;
      // starts as tall as the previous line, then grows by what's missing
      let height = Math.max(0, line.top - line.prevTop);
      apply = (extra) => {
        height = Math.max(0, height + extra);
        el.style.height = `${height}px`;
      };
    }
    apply(target - line.top);
    for (let n = 0; n < 4; n++) {
      const diff = target - measure();
      if (Math.abs(diff) < 0.5) {
        break;
      }
      apply(diff);
    }
    // the line didn't follow: don't leave a runaway gap behind
    if (Math.abs(target - measure()) > 1) {
      apply(-Number.MAX_SAFE_INTEGER);
    }
  }

  /** The flow's visual lines in page px (unzoomed, relative to the page
   * top), each with the element it starts with. */
  private measureLines(page: HTMLElement, root: HTMLElement): FlowLine[] {
    const frame = this.pageFrame();
    const pageBox = frame ?? page.getBoundingClientRect();
    const scale = frame ? frame.scale : 1;
    const lines: FlowLine[] = [];
    for (const para of Array.from(root.querySelectorAll<HTMLElement>('.flow-paragraph'))) {
      const leaves: { el: HTMLElement; rect: DOMRect; continuation: boolean }[] = [];
      for (const child of Array.from(para.children) as HTMLElement[]) {
        if (child.classList.contains('page-spacer')) {
          continue;
        }
        if (child.classList.contains('splittable')) {
          for (const part of Array.from(child.querySelectorAll<HTMLElement>('.clip-part'))) {
            leaves.push({ el: part, rect: part.getBoundingClientRect(), continuation: false });
          }
          continue;
        }
        const rects = Array.from(child.getClientRects()).filter((r) => r.height > 0 || r.width > 0);
        if (!rects.length) {
          continue;
        }
        rects.forEach((rect, n) => leaves.push({ el: child, rect, continuation: n > 0 }));
      }
      let prevLeft = Number.POSITIVE_INFINITY;
      let current: FlowLine | null = null;
      for (const leaf of leaves) {
        const top = (leaf.rect.top - pageBox.top) / scale;
        const bottom = (leaf.rect.bottom - pageBox.top) / scale;
        // a further fragment of a wrapped text run is always a new line --
        // found live: its lines all start at the same left edge, so the
        // left-edge test alone merged a whole paragraph into one "line"
        if (!current || leaf.continuation || leaf.rect.left < prevLeft - 0.5) {
          const prev: FlowLine | undefined = lines[lines.length - 1];
          current = {
            first: leaf.el,
            continuation: leaf.continuation,
            paragraphStart: !current,
            top,
            bottom,
            prevTop: prev && !!current ? prev.top : top,
          };
          lines.push(current);
        } else {
          current.top = Math.min(current.top, top);
          current.bottom = Math.max(current.bottom, bottom);
        }
        prevLeft = leaf.rect.left;
      }
    }
    return lines;
  }

  /** A paragraph's items (title, gaps, marks, clip pieces) grouped into
   * visual lines. */
  private itemLines(para: HTMLElement): { el: HTMLElement; rect: DOMRect }[][] {
    const items: HTMLElement[] = [];
    for (const child of Array.from(para.children) as HTMLElement[]) {
      if (child.classList.contains('page-spacer')) {
        continue;
      }
      if (child.classList.contains('splittable')) {
        items.push(...Array.from(child.querySelectorAll<HTMLElement>('.clip-part')));
      } else {
        items.push(child);
      }
    }
    const lines: { el: HTMLElement; rect: DOMRect }[][] = [];
    const frame = this.pageFrame();
    let prevLeft = Number.NEGATIVE_INFINITY;
    let prevColumn = -1;
    for (const el of items) {
      const rect = el.getBoundingClientRect();
      // a further page (column) in the Doppelseiten view starts a new line too
      const column = this.columnOf(rect, frame);
      if (!lines.length || rect.left < prevLeft - 0.5 || column !== prevColumn) {
        lines.push([]);
      }
      lines[lines.length - 1].push({ el, rect });
      prevLeft = rect.left;
      prevColumn = column;
    }
    return lines;
  }

  /** Line edges and Blocksatz. A gap between two clips is the clips' word
   * space; where a line breaks at one, it takes no room -- found live: a
   * line starting with a gap was indented by it, and a line ending with
   * one stopped short of the right edge, so neither edge was straight.
   * Then, in a justified paragraph, every full line (all but its last, as
   * in typesetting) gets its leftover width spread over the gaps inside
   * it -- as padding, so a selected gap's highlight covers the whole
   * space. Runs after every render, from scratch each time. */
  private justifyParagraphs(): void {
    const root = this.flowRoot()?.nativeElement;
    if (!root) {
      return;
    }
    for (const gap of Array.from(root.querySelectorAll<HTMLElement>('.flow-gap.justified, .flow-gap.line-edge'))) {
      gap.style.marginLeft = '';
      gap.style.marginRight = '';
      gap.style.paddingRight = '';
      gap.classList.remove('justified', 'line-edge');
    }
    for (const part of Array.from(root.querySelectorAll<HTMLElement>('.clip-part.stretched'))) {
      this.unstretch(part);
    }
    // Reads and writes in separate rounds over all paragraphs -- found
    // live: measuring right after each line's change made the browser lay
    // out the whole document once per line (most of a 400 ms pass).
    const isGap = (el: HTMLElement) => el.classList.contains('flow-gap');
    const paras = Array.from(root.querySelectorAll<HTMLElement>('.flow-paragraph'));

    // 1. Read: every line as the browser breaks it with every gap at its
    // own width. A gap at a line edge will take no room; in a justified
    // paragraph the room it gives back goes into the line's Blocksatz
    // along with the rest. Edges and fill are written together, in one
    // go -- found live: taking an edge gap's room first and measuring
    // again let the next clip fit onto the line, which put the gap inside
    // the line, which gave its room back, which pushed the clip down
    // again: lines flipped back and forth and gaps kept starting lines
    // (indented by 4-8 px). A full justified line has no room left
    // over, so nothing can move up into it.
    const frame = this.pageFrame();
    const geo = this.pageGeometry();
    type Edge = { el: HTMLElement; side: 'left' | 'right'; width: number };
    type Fill = { gaps: HTMLElement[]; padding: number; lastWord: HTMLElement; top: number; lineRight: number };
    type Stretch = { parts: { el: HTMLElement; width: number }[]; factor: number; lastWord: HTMLElement; top: number; lineRight: number };
    const stretches: Stretch[] = [];
    const edges: Edge[] = [];
    const fills: Fill[] = [];
    for (const para of paras) {
      const box = para.getBoundingClientRect();
      // the zoom, from the page sheets -- found in WebKit: a paragraph
      // running over several pages of the Doppelseiten view reports a box
      // as wide as all its columns together, which made its zoom come
      // out at 1.61 instead of 0.72 and its Blocksatz less than half done
      const scale = frame?.scale ?? (para.offsetWidth > 0 ? box.width / para.offsetWidth : 1);
      const lines = this.itemLines(para);
      const justify = para.style.textAlign === 'justify';
      lines.forEach((line, n) => {
        const first = line[0];
        const last = line[line.length - 1];
        let shift = 0;
        if (n > 0 && isGap(first.el) && !first.el.classList.contains('lead') && first.rect.width > 0) {
          edges.push({ el: first.el, side: 'left', width: first.rect.width / scale });
          shift = first.rect.width;
        }
        if (n < lines.length - 1 && line.length > 1 && isGap(last.el) && !last.el.classList.contains('flow-end') && last.rect.width > 0) {
          edges.push({ el: last.el, side: 'right', width: last.rect.width / scale });
        }
        // 2. Blocksatz: every full line (all but the paragraph's last, as
        // in typesetting) gets its leftover width spread over its inner gaps
        if (!justify || n === lines.length - 1) {
          return;
        }
        const words = line.filter((i) => !isGap(i.el));
        if (!words.length) {
          return;
        }
        // in the Doppelseiten view a paragraph's box spans its pages: the
        // line ends at its own page's right margin
        let lineRight = box.right;
        if (this.spread() && frame) {
          const column = this.columnOf(words[0].rect, frame);
          const sheet = frame.sheets[column];
          lineRight = (sheet ? sheet.left : frame.left + column * frame.stride) + (geo.width - geo.right) * frame.scale;
        }
        // the words move left by the leading gap's room
        const free = lineRight - (Math.max(...words.map((i) => i.rect.right)) - shift) - 1;
        const gaps = line
          .slice(1, -1)
          .map((i) => i.el)
          .filter((el) => isGap(el) && !el.classList.contains('lead') && !el.classList.contains('flow-end'));
        // a line of nothing but one long clip's columns (a scene wider than
        // the line, broken at its keyframes like a word at its syllables),
        // at most with text beside it, has no gap between clips to take
        // the room: its columns are drawn a few percent wider instead
        // (agreed 2026-11-22: stretch rather than leave the line short or
        // open seams inside the clip; with text beside it, the one gap
        // before a lone "." took all of it and the clip ended 30 px short)
        const parts = words.filter((i) => i.el.classList.contains('clip-part'));
        const oneClip =
          parts.length > 0 &&
          new Set(parts.map((i) => i.el.parentElement)).size === 1 &&
          words.every((i) => i.el.classList.contains('clip-part') || i.el.classList.contains('flow-cut'));
        const lastWord = words[words.length - 1];
        const width = parts.reduce((sum, i) => sum + i.rect.width, 0);
        const factor = width > 0 ? (width + free) / width : Number.POSITIVE_INFINITY;
        if (free > 0.5 && oneClip && factor <= MAX_COLUMN_STRETCH) {
          stretches.push({
            parts: parts.map((i) => ({ el: i.el, width: i.rect.width / scale })),
            factor,
            lastWord: lastWord.el,
            top: lastWord.rect.top,
            lineRight,
          });
        } else if (free > 0.5 && gaps.length) {
          fills.push({ gaps, padding: free / gaps.length / scale, lastWord: lastWord.el, top: lastWord.rect.top, lineRight });
        }
      });
    }
    // Write.
    for (const edge of edges) {
      edge.el.style[edge.side === 'left' ? 'marginLeft' : 'marginRight'] = `${-edge.width}px`;
      edge.el.classList.add('line-edge');
    }
    for (const fill of fills) {
      for (const gap of fill.gaps) {
        gap.style.paddingRight = `${fill.padding}px`;
        gap.classList.add('justified');
      }
    }
    for (const stretch of stretches) {
      for (const part of stretch.parts) {
        this.stretchPart(part.el, part.width, stretch.factor);
      }
    }

    // 3. never let justification push a word onto the next line: if it
    // did (a measurement off in some browser), that line stays as it was
    const pushed = fills.filter((fill) => {
      const after = fill.lastWord.getBoundingClientRect();
      return Math.abs(after.top - fill.top) > 1 || after.right > fill.lineRight + 2;
    });
    for (const fill of pushed) {
      for (const gap of fill.gaps) {
        gap.style.paddingRight = '';
        gap.classList.remove('justified');
      }
    }
    for (const stretch of stretches) {
      const after = stretch.lastWord.getBoundingClientRect();
      if (Math.abs(after.top - stretch.top) > 1 || after.right > stretch.lineRight + 2) {
        for (const part of stretch.parts) {
          this.unstretch(part.el);
        }
      }
    }
  }

  /** Draws one column of a clip `factor` wider: the column box grows
   * (min-width -- its width is Angular's binding) and the image is
   * scaled about the column's own left edge, so the column stays the
   * same picture, just wider. */
  private stretchPart(part: HTMLElement, width: number, factor: number): void {
    const img = part.querySelector<HTMLElement>('img');
    const column = Number(part.dataset['part'] ?? 0);
    part.style.minWidth = `${width * factor}px`;
    part.classList.add('stretched');
    if (img) {
      img.style.transformOrigin = `${column * width}px 0`;
      img.style.transform = `scaleX(${factor})`;
    }
  }

  private unstretch(part: HTMLElement): void {
    part.style.minWidth = '';
    part.classList.remove('stretched');
    const img = part.querySelector<HTMLElement>('img');
    if (img) {
      img.style.transform = '';
      img.style.transformOrigin = '';
    }
  }

  private async load(): Promise<void> {
    this.projectsService.get(this.projectId).then(
      (project) => this.readOnly.set(project.role === 'reader'),
      () => undefined, // the document's own loading says what went wrong
    );
    const sequence = await this.sequencesService.get(this.sequenceId);
    this.sequence.set(sequence);
    const ids = [...new Set((sequence.current_revision?.placements ?? []).map((p) => p.source_id))];
    const loaded = await Promise.all(ids.map((id) => this.sourcesService.get(id)));
    this.sources.set(new Map(loaded.map((s) => [s.id, s])));
    // Found live: "beim Neuladen soll er auf der ersten Position sein" --
    // setTimeout(0) to let Angular actually render the flow (the DOM
    // elements this queries don't exist yet in the same tick the source
    // signal is set), same pattern as every other post-render caret
    // placement in this file.
    setTimeout(() => {
      this.placeCaretAtDocumentStart();
      // the remembered view, fitted to this window
      this.refitView();
    }, 0);
  }

  private placeCaretAtDocumentStart(): void {
    const root = this.flowRoot()?.nativeElement;
    const first = root ? this.caretStops(root)[0] : undefined;
    if (first) {
      this.placeCaretAtStop(first, 1);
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

  /** What was last copied or cut in the flow. Found live: over plain
   * http (this dev stack via Tailscale) the browser never lets a page
   * read the system clipboard, so the toolbar's Einfügen always failed;
   * it falls back to this. Keyboard paste reads the real clipboard. */
  private internalClipboard = '';

  private selectedFlowText(): string {
    return (document.getSelection()?.toString() ?? '').replaceAll('\u200b', '');
  }

  /** The one text element (title or mark) a selection lies entirely in. */
  private selectionTextElement(): HTMLElement | null {
    const sel = document.getSelection();
    const host = (n: Node | null | undefined) => (n instanceof Element ? n : n?.parentElement)?.closest<HTMLElement>('[data-tag-id]') ?? null;
    const a = host(sel?.anchorNode);
    return a && a === host(sel?.focusNode) && a.isContentEditable ? a : null;
  }

  /** The stretch last copied or cut here, for the toolbar's Einfügen
   * where the browser won't read the clipboard (see internalClipboard). */
  private internalStretch: Stretch | null = null;

  /** The selection as a stretch of the document: from the first clip it
   * touches to the end of the last, with the texts it touches there. Null
   * when it holds no clip -- then it's text, as before. */
  private selectedStretch(): Stretch | null {
    const root = this.flowRoot()?.nativeElement;
    const range = this.flowSelectionRange();
    const sequence = this.sequence();
    if (!root || !range || !sequence?.current_revision_id) {
      return null;
    }
    const clips = Array.from(root.querySelectorAll<HTMLElement>('.flow-clip')).filter((el) => range.intersectsNode(el));
    const tiles = clips
      .map((el) => this.omTiles().find((t) => t.key === el.dataset['clipKey']))
      .filter((t): t is OmTile => !!t);
    if (!tiles.length) {
      return null;
    }
    const start = Math.min(...tiles.map((t) => t.startMs));
    const end = Math.max(...tiles.map((t) => t.endMs));
    const tags = Array.from(root.querySelectorAll<HTMLElement>('.flow-title[data-key], .flow-cut[data-key]'))
      .filter((el) => range.intersectsNode(el))
      .map((el) => this.tagByKey(el.dataset['key']!))
      .filter((t): t is StructureTag => !!t && t.at >= start && t.at <= end)
      .map((t) => t.id);
    const features = sequence.features
      .filter((f) => f.start < end && (f.end ?? f.start + 1) > start)
      .map(({ type, start, end, properties, style_id }) => ({ type, start, end, properties, style_id }));
    return { projectId: this.projectId, sequenceId: sequence.id, revisionId: sequence.current_revision_id, start, end, tags, features };
  }

  private static readonly STRETCH_TYPE = 'application/x-seqcarto-stretch';

  /** The stretch goes into the clipboard as its address: in a type of its
   * own, and -- since not every browser passes such types on -- hidden in
   * the HTML part; the text as text, for anywhere else. */
  private putStretch(event: ClipboardEvent, stretch: Stretch, text: string): void {
    this.internalStretch = stretch;
    this.internalClipboard = text;
    const data = event.clipboardData;
    if (!data) {
      return;
    }
    event.preventDefault();
    const json = JSON.stringify(stretch);
    const escape = (v: string) => v.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
    data.setData('text/plain', text);
    data.setData(SequenceViewerComponent.STRETCH_TYPE, json);
    data.setData('text/html', `<span data-seqcarto-stretch="${escape(json)}">${escape(text)}</span>`);
  }

  private stretchFrom(data: DataTransfer | null): Stretch | null {
    if (!data) {
      return null;
    }
    let json = data.getData(SequenceViewerComponent.STRETCH_TYPE);
    if (!json) {
      const html = data.getData('text/html');
      const span = html ? new DOMParser().parseFromString(html, 'text/html').querySelector('[data-seqcarto-stretch]') : null;
      json = span?.getAttribute('data-seqcarto-stretch') ?? '';
    }
    try {
      const value = json ? JSON.parse(json) : null;
      return value && typeof value.sequenceId === 'string' && typeof value.start === 'number' && typeof value.end === 'number' ? value : null;
    } catch {
      return null;
    }
  }

  protected onFlowCopy(event: ClipboardEvent): void {
    const text = this.selectedFlowText();
    this.internalClipboard = text;
    this.internalStretch = null;
    const stretch = this.selectedStretch();
    if (stretch) {
      this.putStretch(event, stretch, text);
    }
  }

  /** Cut inside one text is the browser's own (the input event saves
   * it). A selection holding clips is cut as a stretch: into the
   * clipboard, out of the document. Across texts alone it deletes like
   * Backspace does there (deleteAcrossSelection). */
  protected onFlowCut(event: ClipboardEvent): void {
    const text = this.selectedFlowText();
    this.internalClipboard = text;
    this.internalStretch = null;
    if (this.effectiveMode() === 'edit' && this.selectionTextElement()) {
      return;
    }
    event.preventDefault();
    const stretch = this.selectedStretch();
    if (stretch) {
      this.putStretch(event, stretch, text);
      if (this.effectiveMode() === 'edit') {
        void this.deleteStretch(stretch);
      }
      return;
    }
    event.clipboardData?.setData('text/plain', text);
    if (this.effectiveMode() === 'edit') {
      void this.deleteAcrossSelection();
    }
  }

  private async deleteStretch(stretch: Stretch): Promise<void> {
    if ((this.sequence()?.current_revision?.length ?? 0) <= stretch.end - stretch.start) {
      this.error.set('Ein Dokument behält mindestens einen Clip.');
      return;
    }
    document.getSelection()?.collapseToStart();
    await this.editClips('Ausschneiden', (id, rev) => this.sequencesService.deleteStretch(id, rev, stretch.start, stretch.end, stretch.tags), stretch.start);
  }

  /** A stretch goes in where the caret is: between clips, after a text. */
  private async pasteStretch(stretch: Stretch): Promise<void> {
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    if (stretch.projectId !== this.projectId) {
      const ok = await this.dialogs.confirm({
        title: 'Aus einem anderen Projekt einfügen',
        message: 'Die Rohsequenzen des Ausschnitts werden damit in diesem Projekt sichtbar, ganz, nicht nur der Ausschnitt -- für alle seine Mitglieder.',
        action: 'Einfügen',
      });
      if (!ok) {
        return;
      }
    }
    const [at, ordinal] = this.insertionPlace();
    await this.editClips('Einfügen', (id, rev) => this.sequencesService.pasteStretch(id, rev, at, ordinal, stretch), at);
  }

  protected copySelection(): void {
    this.internalClipboard = this.selectedFlowText();
    this.internalStretch = this.selectedStretch();
    document.execCommand('copy');
  }

  protected cutSelection(): void {
    if (this.readOnly()) {
      return;
    }
    this.internalClipboard = this.selectedFlowText();
    document.execCommand('cut');
  }

  protected async pasteAtCaret(): Promise<void> {
    if (this.readOnly()) {
      return;
    }
    let text = '';
    if (window.isSecureContext && navigator.clipboard?.readText) {
      try {
        text = await navigator.clipboard.readText();
      } catch {
        text = '';
      }
    }
    // the stretch copied here last, unless something else was copied since
    if (this.internalStretch && (!text || text === this.internalClipboard)) {
      await this.pasteStretch(this.internalStretch);
      return;
    }
    text ||= this.internalClipboard;
    if (!text) {
      this.error.set('Nichts zum Einfügen -- Text aus anderen Programmen bitte mit Strg/Cmd+V einfügen.');
      return;
    }
    this.insertPlainText(text);
  }

  // ---- Clip teilen / Clips verbinden: own menu commands, never a side
  // effect of deleting the space between two clips. Splitting cuts the
  // clip under the playhead exactly there (frame-snapped by the worker,
  // which re-renders both halves' OM images); joining merges the two
  // clips meeting at the caret's gap. Both run as an AnalysisRun on the
  // video worker -- poll it, then reload the source's clips. ----

  protected readonly clipEditBusy = signal<string | null>(null);

  /** The clip the playhead sits strictly inside, with room on both sides
   * for a sensible split (same margin the API enforces). */
  protected readonly splitTarget = computed(() => {
    const pos = this.positionMs();
    return this.omTiles().find((t) => pos >= t.startMs + this.tileKind(t).min_clip && pos <= t.endMs - this.tileKind(t).min_clip) ?? null;
  });

  /** The clip boundary at the caret's gap, if it really is one between two
   * clips and no paragraph/mark sits there (a paragraph boundary is
   * structure, not a clip-internal space -- remove it first). */
  protected readonly joinBoundary = computed<number | null>(() => {
    const ctx = this.caretContext();
    if (ctx?.kind !== 'gap') {
      return null;
    }
    const at = ctx.at;
    const tiles = this.omTiles();
    const meets = tiles.some((t) => t.endMs === at) && tiles.some((t) => t.startMs === at);
    const tagged = this.sequence()?.current_revision?.tags.some((t) => t.at === at) ?? false;
    return meets && !tagged ? at : null;
  });

  protected canSplitClip(): boolean {
    return !this.clipEditBusy() && !!this.source() && !!this.splitTarget();
  }

  protected canJoinClips(): boolean {
    return !this.clipEditBusy() && !!this.source() && this.joinBoundary() !== null;
  }

  protected async splitClipAtPlayhead(): Promise<void> {
    if (this.readOnly()) {
      return;
    }
    const at = Math.round(this.positionMs());
    if (this.canSplitClip()) {
      await this.editClips('Clip teilen', (id, rev) => this.sequencesService.splitClip(id, rev, at), at);
    }
  }

  /** Where a raw sequence put into the document goes: after the paragraph
   * or at the clip boundary the caret is at, else after the clip at the
   * playhead. */
  private insertionPoint(): number {
    const ctx = this.caretContext();
    if (ctx && (ctx.kind === 'end' || ctx.kind === 'gap')) {
      return ctx.at;
    }
    return this.clipHere()?.end ?? this.sequence()?.current_revision?.length ?? 0;
  }

  /** Where something put in at the caret goes: the position, and the
   * texts there it follows (those before `ordinal`; null: all of them). */
  private insertionPlace(): [number, number | null] {
    const ctx = this.caretContext();
    return ctx?.kind === 'gap' || ctx?.kind === 'end'
      ? [ctx.at, ctx.ordinal]
      : ctx?.kind === 'title' || ctx?.kind === 'cut'
        ? [ctx.tag.at, ctx.tag.ordinal + 1]
        : [this.insertionPoint(), null];
  }

  /** A raw sequence of any kind, from any of one's projects, into the
   * document: mixing (docs/konzept-sequenzarten.md). */
  protected async insertRawSequence(): Promise<void> {
    if (this.readOnly()) {
      return;
    }
    const projects = await this.projectsService.list().catch(() => []);
    const groups = await Promise.all(
      projects.map(async (p) => ({
        project: p.name,
        icon: kindOf(p.kind).icon,
        sources: (await this.sourcesService.list(p.id).catch(() => [])).filter((s) => s.status === 'ready').map((s) => ({ id: s.id, name: s.original_filename })),
      })),
    );
    const sourceId = await this.dialogs.rawSequence(groups.filter((g) => g.sources.length));
    if (!sourceId) {
      return;
    }
    const [at, ordinal] = this.insertionPlace();
    await this.editClips('Rohsequenz einfügen', (id, rev) => this.sequencesService.insertRawSequence(id, rev, at, ordinal, sourceId), at);
  }

  protected async joinClipsAtCaret(): Promise<void> {
    if (this.readOnly()) {
      return;
    }
    const at = this.joinBoundary();
    if (at !== null && this.canJoinClips()) {
      await this.editClips('Clips verbinden', (id, rev) => this.sequencesService.joinClips(id, rev, at), at);
    }
  }

  /** A change of the document like any other: a revision, undone by
   * Cmd+Z, and of this document only. The pictures come after. */
  private async editClips(label: string, edit: (id: string, rev: string) => Promise<Sequence>, at: number): Promise<void> {
    const root = this.flowRoot()?.nativeElement;
    const sel = document.getSelection();
    const stop = root && sel ? this.currentStop(sel, root) : null;
    const index = root && stop ? this.caretStops(root).indexOf(stop) : 0;
    this.clipSelection.set([]);
    await this.undoable(label, () => this.structuralEdit({ index: Math.max(0, index) }, edit));
    this.seekTo(at);
  }

  /** Clips without a picture that were ordered already, so that a failing
   * one isn't ordered over and over. */
  private readonly ordered = new Set<string>();
  private drawing = false;

  /** Clips cut or joined here -- or brought back by undo, or never drawn
   * -- have no picture yet: the worker draws them, meanwhile they hold
   * their place. */
  private async drawMissingClips(): Promise<void> {
    const missing = this.omTiles().filter((t) => isPending(t) && !this.ordered.has(t.derivativeId));
    const variants = new Map<string, [number, number, string, string]>();
    for (const tile of this.omTiles()) {
      const variant = this.tileLook(tile).missingVariant;
      const key = `${tile.sourceId}:${tile.sourceStart}-${tile.sourceEnd}|${variant}`;
      if (variant && !this.ordered.has(key)) {
        variants.set(key, [tile.sourceStart, tile.sourceEnd, variant, tile.sourceId]);
      }
    }
    const sequence = this.sequence();
    const source = this.source();
    if ((!missing.length && !variants.size) || !sequence || !source || this.drawing) {
      return;
    }
    this.drawing = true;
    missing.forEach((t) => this.ordered.add(t.derivativeId));
    variants.forEach((_, key) => this.ordered.add(key));
    this.clipEditBusy.set('Clips werden gezeichnet …');
    try {
      const deadline = Date.now() + 180_000;
      for (const runId of await this.sequencesService.orderPictures(sequence.id, [...variants.values()])) {
        let run = await this.analysisService.get(runId);
        while (run.status === 'waiting' || run.status === 'running') {
          if (Date.now() > deadline) {
            throw new Error('Zeitüberschreitung');
          }
          await new Promise((resolve) => setTimeout(resolve, 500));
          run = await this.analysisService.get(runId);
        }
        if (run.status === 'failed' || run.status === 'cancelled') {
          throw new Error(run.error ?? 'fehlgeschlagen');
        }
      }
      const touched = new Set([...missing.map((t) => t.sourceId), ...this.omTiles().filter((t) => this.tileLook(t).missingVariant).map((t) => t.sourceId)]);
      for (const s of await Promise.all([...touched].map((id) => this.sourcesService.get(id)))) {
        this.setSource(s);
      }
      // drawn ones may be ordered again: an undo can bring them back after
      // they were tidied away. One still missing is not, or it would be
      // ordered for ever.
      const still = new Set(this.omTiles().filter(isPending).map((t) => t.derivativeId));
      missing.filter((t) => !still.has(t.derivativeId)).forEach((t) => this.ordered.delete(t.derivativeId));
    } catch (e) {
      const status = (e as { status?: number })?.status;
      if (status !== 403) {
        this.error.set(`Clips konnten nicht gezeichnet werden: ${(e as Error)?.message ?? e}`);
      }
    } finally {
      this.drawing = false;
      this.clipEditBusy.set(null);
    }
    // what was cut meanwhile
    void this.drawMissingClips();
  }

  /** The roll's precomputed picture (one per source). */
  private readonly spiral = computed(() => {
    const source = this.mixed() ? null : this.source();
    const picture = source ? spiralPicture(source.derivatives) : null;
    return source && picture ? { url: this.sourcesService.derivativeUrl(source.id, picture.id), geometry: picture.geometry } : null;
  });
  protected readonly spiralPictureUrl = computed(() => this.spiral()?.url ?? null);
  protected readonly spiralGeometry = computed(() => this.spiral()?.geometry ?? null);

  protected readonly paragraphPositions = computed(() => paragraphStarts(this.sequence()?.current_revision?.tags ?? []));

  /** A clip's OM image at the size it is shown: its height on the page,
   * times the zoom and the screen's pixel density. */
  protected tileUrl(tile: OmTile): string {
    const sourceId = tile.sourceId;
    if (!this.sources().has(sourceId)) {
      return '';
    }
    const picture = this.tileLook(tile).pictureId;
    if (!picture) {
      return NO_PICTURE;
    }
    const devicePixels = Math.ceil(this.sizeForTile(tile) * this.zoom() * (window.devicePixelRatio || 1));
    return this.sourcesService.derivativeUrl(sourceId, picture, devicePixels);
  }

  // ---- cursor (A): the position in the sequence itself, same thing the
  // video element's own playhead shows. Only a click on an actual clip
  // moves it (seekWithinTile/onTimeUpdate) -- clicking/typing in the text
  // flow to edit structure never does. ----

  protected seekWithinTile(tile: OmTile, event: MouseEvent): void {
    const fraction = this.clipFraction(event.currentTarget as HTMLElement, event.clientX, event.target as Element | null);
    this.seekTo(Math.round(tile.startMs + fraction * (tile.endMs - tile.startMs)));
  }

  /** Where along a whole clip (0..1) a point lies -- also when the clip
   * is divided over two lines: by the piece the point is in. */
  private clipFraction(clipEl: HTMLElement, clientX: number, target: Element | null): number {
    const clamp = (v: number) => Math.min(1, Math.max(0, v));
    const factor = this.pageRectFactor();
    const parts = clipEl.querySelectorAll<HTMLElement>('.clip-part');
    const part = target?.closest<HTMLElement>('.clip-part');
    if (parts.length && part && clipEl.contains(part)) {
      const r = part.getBoundingClientRect();
      const from = Number(part.dataset['from']);
      const to = Number(part.dataset['to']);
      return clamp(from + (to - from) * clamp((clientX - r.left * factor) / (r.width * factor)));
    }
    const r = (clipEl.querySelector('img') ?? clipEl).getBoundingClientRect();
    return r.width > 0 ? clamp((clientX - r.left * factor) / (r.width * factor)) : 0.5;
  }

  // ---- a clip of several keyframe columns can be divided across a line
  // break, like a word between syllables -- found live: "ein Clip, der
  // aus vielen OM-Images besteht, kann auch umbrechen ... wenn er über
  // die Zeile hinausgeht, dann abteilen". It's drawn as one piece per
  // column of the same image; the browser breaks between pieces where the
  // line is full. Needs the image's aspect ratio, known once it loaded
  // whole once. ----

  /** Height of the clip pictures in px: every picture of a raw sequence
   * is as high as the others (omimage.py; the workers of other kinds the
   * same), so the first one that loads gives it for all clips -- no
   * waiting for each lazily loaded image (which would shift the line
   * breaks while scrolling). */
  private readonly pictureHeight = signal<ReadonlyMap<string, number>>(new Map());

  protected onClipImageLoad(tile: OmTile, event: Event): void {
    const img = event.target as HTMLImageElement;
    if (!this.pictureHeight().has(tile.sourceId) && img.naturalWidth > 0 && !isPending(tile)) {
      // in the picture's own whole pixels, also when a smaller copy was sent
      // (whose width is rounded: the height worked back from it is not quite whole)
      // (from the picture shown: one drawn with the clip's choices has breaks of its own)
      const breaks = this.tileLook(tile).breaks;
      const height = Math.round((img.naturalHeight * (breaks[breaks.length - 1] - breaks[0])) / img.naturalWidth);
      this.pictureHeight.update((all) => new Map(all).set(tile.sourceId, height));
    }
  }

  protected readonly isPending = isPending;

  /** No picture yet: not drawn, or not yet with the clip's choices. */
  protected pendingTile(tile: OmTile): boolean {
    return this.tileLook(tile).pictureId === null;
  }

  protected clipWidthPx(tile: OmTile): number {
    return this.tileLook(tile).width;
  }

  protected clipPieces(tile: OmTile): TileLook['pieces'] {
    return this.tileLook(tile).pieces;
  }

  private positionFraction(tile: OmTile): number {
    const span = tile.endMs - tile.startMs;
    return span > 0 ? Math.min(1, Math.max(0, (this.positionMs() - tile.startMs) / span)) : 0;
  }

  protected activePart(tile: OmTile): number {
    return pieceAt(this.tileLook(tile).pieces, this.positionFraction(tile)).index;
  }

  protected partCursorPercent(tile: OmTile): number {
    return pieceAt(this.tileLook(tile).pieces, this.positionFraction(tile)).within * 100;
  }

  /** Marks where a divided clip actually breaks (the browser decides
   * that during layout), so the break reads like a hyphen. */
  private markClipBreaks(): void {
    const root = this.flowRoot()?.nativeElement;
    for (const clip of Array.from(root?.querySelectorAll<HTMLElement>('.flow-clip.splittable') ?? [])) {
      const parts = Array.from(clip.querySelectorAll<HTMLElement>('.clip-part'));
      parts.forEach((part, i) => {
        const next = parts[i + 1];
        const breaks = !!next && (next.offsetTop > part.offsetTop + part.offsetHeight / 2 || next.offsetLeft < part.offsetLeft
          || next.offsetTop < part.offsetTop - part.offsetHeight / 2);
        part.classList.toggle('break-after', breaks);
        next?.classList.toggle('break-before', breaks);
      });
    }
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

  /** Where in its raw sequence the player has to be, in seconds, once that
   * one's file is loaded (the player changes file between raw sequences). */
  private wantedTime: number | null = null;
  /** Go on playing once the next raw sequence's file is loaded. */
  private playOn = false;

  protected seekTo(positionMs: number): void {
    this.positionMs.set(positionMs);
    const clip = this.clipHere();
    if (!clip || this.kind().playback === 'none') {
      return;
    }
    const seconds = (clip.source_start + positionMs - clip.start) / 1000;
    const video = this.video()?.nativeElement;
    const url = this.videoUrl();
    if (!video || (url && video.getAttribute('src') !== url) || video.readyState < 1) {
      // the player, its new file or its metadata is still to come (WebKit
      // ignores a time set before it knows how long the file is)
      this.wantedTime = seconds;
      return;
    }
    video.currentTime = seconds;
  }

  protected onPlayerLoaded(): void {
    const video = this.video()?.nativeElement;
    if (video && this.wantedTime !== null) {
      video.currentTime = this.wantedTime;
      this.wantedTime = null;
      if (this.playOn) {
        this.playOn = false;
        void video.play();
      }
    }
  }

  protected onTimeUpdate(): void {
    const video = this.video()?.nativeElement;
    const clip = this.clipHere();
    if (!video || !clip || this.wantedTime !== null) {
      return;
    }
    const at = Math.round(video.currentTime * 1000);
    if (at >= clip.source_end - 20) {
      // the clip is over: on to the next one, which may lie elsewhere or in another raw sequence
      const next = this.clipRanges().find((c) => c.start === clip.end);
      if (next && (next.source !== clip.source || next.source_start !== clip.source_end)) {
        this.playOn = !video.paused;
        this.seekTo(next.start);
        if (this.wantedTime === null && this.playOn) {
          this.playOn = false;
        }
        return;
      }
    }
    this.positionMs.set(clip.start + Math.max(0, at - clip.source_start));
  }

  /** The tag already sitting at this ms position, if any -- used both for
   * Cut/Join and to build flowItems. */
  protected tagAt(ms: number): StructureTag | undefined {
    return this.sortedTags().find((t) => Math.abs(t.at - ms) < 1);
  }

  /** What a title should actually render as right now: its named style's
   * attributes (if any) with its own local override on top. */
  protected effectiveStyle(tag: StructureTag): TextStyleAttributes {
    return effectiveTextStyle(tag, this.allStyles());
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
    const name = tag.style_id ? this.paragraphStyles().find((s) => s.id === tag.style_id)?.name : undefined;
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
  private readonly liveTitleEdits = new Map<string, string>();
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
    return this.liveTitleEdits.get(this.tagKey(tag)) ?? tag.title;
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

  /** The text exactly as the browser last left it in each title (nbsp
   * and all), by tag key, with the title text it stands for. */
  private readonly liveTitleDom = new Map<string, { raw: string; text: string }>();

  /** Formatting of parts of each title while it is being typed (read
   * back from the DOM), by tag key -- saved together with the text. */
  private readonly liveRunEdits = new Map<string, TextRun[]>();

  protected displayRuns(tag: StructureTag): TextRun[] {
    return this.liveRunEdits.get(this.tagKey(tag)) ?? tag.runs ?? [];
  }

  /** The paragraph (its tag) each text between clips sits in. */
  private readonly markParagraphTag = computed(() => {
    const map = new Map<string, StructureTag>();
    for (const para of this.flowParagraphs()) {
      for (const item of para.items) {
        if (item.kind === 'cut' && para.headingTag) {
          map.set(this.tagKey(item.tag), para.headingTag);
        }
      }
    }
    return map;
  });

  /** How a text looks: a paragraph's text its own formatting; a text
   * between clips its paragraph's text formatting plus its own (found
   * live: an "A" between clips stayed unchanged when formatted). */
  protected textLook(tag: StructureTag): TextStyleAttributes {
    if (tag.level === HEADING_LEVEL) {
      return this.effectiveStyle(tag);
    }
    const para = this.markParagraphTag().get(this.tagKey(tag));
    return { ...(para ? pickAttributes(this.effectiveStyle(para), TEXT_CHARACTER_KEYS) : {}), ...tag.style };
  }

  protected hasRuns(tag: StructureTag): boolean {
    return this.displayRuns(tag).length > 0;
  }

  private readonly titleHtmlCache = new Map<string, { html: string; safe: SafeHtml }>();

  /** The title's content: its text, and where parts of it are formatted
   * (runs), one span per part carrying its own look. Built from escaped
   * text and checked values only. The same SafeHtml object while the
   * markup is unchanged, so Angular doesn't rewrite the DOM under the
   * caret. */
  protected titleHtml(tag: StructureTag): SafeHtml {
    const raw = this.renderedTitle(tag);
    const runs = this.displayRuns(tag);
    // a text between clips always in a span: its look (highlight above
    // all) belongs on the letters, not on its clip-high box
    const shown = keepSpaces(raw);
    let html = runs.length || tag.level !== HEADING_LEVEL ? this.runsHtml(tag, shown, runs) : textHtml(shown);
    // the empty placeholder must not look like a typed space to the
    // change check -- found live: a first typed space left the
    // placeholder in place (same markup, no rewrite)
    if (raw === SequenceViewerComponent.EMPTY_PLACEHOLDER && this.placeholderShown.has(this.tagKey(tag))) {
      html = '<!--empty-->' + html;
    }
    const key = this.tagKey(tag);
    const cached = this.titleHtmlCache.get(key);
    if (cached && cached.html === html) {
      return cached.safe;
    }
    const safe = this.sanitizer.bypassSecurityTrustHtml(html);
    this.titleHtmlCache.set(key, { html, safe });
    return safe;
  }

  private runsHtml(tag: StructureTag, raw: string, runs: TextRun[]): string {
    const base = this.textLook(tag);
    const cuts = new Set<number>([0, raw.length]);
    for (const r of runs) {
      cuts.add(Math.min(r.start, raw.length));
      cuts.add(Math.min(r.end, raw.length));
    }
    const points = [...cuts].sort((a, b) => a - b);
    let html = '';
    for (let i = 0; i + 1 < points.length; i++) {
      const [start, end] = [points[i], points[i + 1]];
      if (start >= end) {
        continue;
      }
      const own = runs.find((r) => r.start <= start && end <= r.end)?.style ?? {};
      const look = { ...base, ...own };
      const css: string[] = [
        `font-weight:${look.bold ? 700 : 400}`,
        `font-style:${look.italic ? 'italic' : 'normal'}`,
        `text-decoration:${[look.underline ? 'underline' : '', look.strikethrough ? 'line-through' : ''].filter(Boolean).join(' ') || 'none'}`,
      ];
      if (own.size && Number.isFinite(own.size)) {
        css.push(`font-size:${Number(own.size)}px`);
      }
      if (look.color && SAFE_COLOR.test(look.color)) {
        css.push(`color:${look.color}`);
      }
      if (look.highlightColor && SAFE_COLOR.test(look.highlightColor)) {
        css.push(`background-color:${look.highlightColor}`);
      }
      if (own.font && own.font in this.fontLabels) {
        css.push(`font-family:${own.font.replaceAll('"', "'")}`);
      }
      const letter = this.spacingEm(own.letterSpacing);
      if (letter !== null && Number.isFinite(letter)) {
        css.push(`letter-spacing:${letter}em`);
      }
      const word = this.spacingEm(own.wordSpacing);
      if (word !== null && Number.isFinite(word)) {
        css.push(`word-spacing:${word}em`);
      }
      html += `<span class="text-run" data-style="${escapeHtml(JSON.stringify(own))}" style="${css.join(';')}">${textHtml(raw.slice(start, end))}</span>`;
    }
    return html;
  }

  /** The runs as the browser left them after editing: each text node's
   * part takes the look of the run span it sits in. */
  private runsFromDom(el: HTMLElement): TextRun[] {
    const runs: TextRun[] = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let offset = 0;
    for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
      const span = n.parentElement?.closest<HTMLElement>('[data-style]');
      let style = {};
      if (span && el.contains(span)) {
        try {
          style = JSON.parse(span.dataset['style'] ?? '{}');
        } catch {
          style = {};
        }
      }
      runs.push({ start: offset, end: offset + n.length, style });
      offset += n.length;
    }
    return normalizeRuns(runs, offset);
  }

  /** Titles whose span holds the empty placeholder right now. */
  private readonly placeholderShown = new Set<string>();

  protected renderedTitle(tag: StructureTag): string {
    const shown = this.displayTitle(tag);
    // Found live: rewriting typed text in normalized form (a plain space
    // where Firefox had put an nbsp) let a trailing space collapse, and
    // the next letter landed without it. While the DOM text still means
    // the same as the title, it is rendered exactly as it is.
    // Only when it stands for exactly this text -- found live: a loose
    // (trimmed) comparison let leading spaces count as "the same", and the
    // span could keep showing a stale text.
    const dom = this.liveTitleDom.get(this.tagKey(tag));
    if (dom !== undefined && dom.text === shown) {
      return dom.raw;
    }
    if (shown) {
      this.placeholderShown.delete(this.tagKey(tag));
      return shown;
    }
    this.placeholderShown.add(this.tagKey(tag));
    return SequenceViewerComponent.EMPTY_PLACEHOLDER;
  }

  protected onFlowInput(): void {
    // Not event.target -- found live: for one contenteditable flow that's
    // always the editing host (.doc-flow) itself, so typing into an
    // existing title was never saved. The caret says which tag was edited.
    const anchor = document.getSelection()?.anchorNode;
    const anchorEl = anchor instanceof Element ? anchor : anchor?.parentElement;
    const tagEl = anchorEl?.closest<HTMLElement>('[data-tag-id]');
    const key = tagEl?.dataset['key'];
    if (!tagEl || !key || !tagEl.isContentEditable) {
      return;
    }
    // Only an empty title's placeholder goes -- found live: removing every
    // nbsp also ate real spaces, which Firefox writes as nbsp where a
    // plain one would collapse (at a line wrap, after a page break). The
    // rest are kept as ordinary spaces.
    const raw = tagEl.textContent ?? '';
    const sel = document.getSelection();
    let offset = sel?.anchorNode?.nodeType === Node.TEXT_NODE && tagEl.contains(sel.anchorNode)
      ? this.textOffset(tagEl, sel.anchorNode, sel.anchorOffset) : null;
    const tag = this.tagByKey(key);
    let text = raw;
    // The empty title's placeholder goes as soon as anything is typed
    // next to it. Found live: with a typed space the title no longer
    // counted as empty, so the placeholder stayed in the text for good.
    // It is the nbsp after the caret (text typed in front of it) -- the
    // typed character itself may be an nbsp too.
    const nbsp = SequenceViewerComponent.EMPTY_PLACEHOLDER;
    let placeholderAt = -1;
    if (tag && this.placeholderShown.has(key) && raw.length > 1) {
      placeholderAt = offset !== null ? raw.indexOf(nbsp, offset) : -1;
      if (placeholderAt < 0) {
        placeholderAt = raw.lastIndexOf(nbsp);
      }
    }
    if (placeholderAt >= 0) {
      this.placeholderShown.delete(key);
      text = raw.slice(0, placeholderAt) + raw.slice(placeholderAt + 1);
      if (offset !== null && offset > placeholderAt) {
        offset--;
      }
    }
    text = text.replaceAll(SequenceViewerComponent.EMPTY_PLACEHOLDER, ' ');
    if (text === raw.replaceAll(SequenceViewerComponent.EMPTY_PLACEHOLDER, ' ') && placeholderAt < 0) {
      this.liveTitleDom.set(key, { raw, text });
    } else {
      this.liveTitleDom.delete(key);
    }
    this.liveTitleEdits.set(key, text);
    if (tag) {
      let runs = this.runsFromDom(tagEl);
      if (placeholderAt >= 0) {
        runs = removeRange(runs, placeholderAt, placeholderAt + 1, text.length);
      }
      this.liveRunEdits.set(key, normalizeRuns(runs, text.length));
    }
    // Found live: "Hallo" got saved as "ollHa". Angular then writes the
    // new title into the span's text node, and replacing a text node's
    // data moves a caret inside it back to offset 0 (DOM spec) -- every
    // next keystroke landed at the title's start. Put it back afterwards.
    if (offset !== null) {
      const at = offset;
      afterNextRender(() => this.restoreTagCaret(key, at), { injector: this.injector });
    }
    if (this.titleSyncTimer) {
      clearTimeout(this.titleSyncTimer);
    }
    this.titleSyncTimer = setTimeout(() => void this.syncTitleEdits(), 600);
  }

  private restoreTagCaret(key: string, offset: number): void {
    const el = this.flowRoot()?.nativeElement.querySelector<HTMLElement>(`[data-key="${key}"]`);
    const sel = document.getSelection();
    const point = el ? this.textPoint(el, offset) : null;
    if (!el || !point || !sel || !el.contains(sel.anchorNode)) {
      return;
    }
    if (this.textOffset(el, sel.anchorNode, sel.anchorOffset) === offset && sel.anchorNode?.nodeType === Node.TEXT_NODE) {
      return;
    }
    const range = document.createRange();
    range.setStart(point.node, point.offset);
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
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
    for (const [key, text] of [...this.liveTitleEdits]) {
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
      const tag = this.tagByKey(key);
      // Verbatim -- found live: trimming dropped spaces typed at the start
      // of a paragraph (and a tab), so they were gone after a reload.
      const title = text;
      const runs = this.liveRunEdits.get(key);
      if (!tag || (tag.title === title && (!runs || runsEqual(tag.runs ?? [], runs)))) {
        if (this.liveTitleEdits.get(key) === text) {
          this.liveTitleEdits.delete(key);
          if (this.liveRunEdits.get(key) === runs) {
            this.liveRunEdits.delete(key);
          }
        }
        continue;
      }
      this.error.set(null);
      try {
        // A text between clips that was typed away entirely is gone, like a
        // deleted word -- found live: emptied marks stayed behind, invisible
        // and impossible to delete.
        const removeMark = tag.level !== HEADING_LEVEL && title === '';
        const updated = await this.undoable('Tippen', () => this.withLatestRevision((id, rev) => {
          const currentId = this.tagByKey(key)?.id ?? tag.id;
          return removeMark
            ? this.sequencesService.deleteTag(id, rev, currentId)
            : this.sequencesService.updateTag(id, rev, currentId, { title, ...(runs ? { runs } : {}) });
        }), key);
        this.sequence.set(updated);
        // Only clear the buffer if nothing newer was typed while this
        // PATCH was in flight -- otherwise the next sync picks it up.
        if (this.liveTitleEdits.get(key) === text) {
          this.liveTitleEdits.delete(key);
          if (this.liveRunEdits.get(key) === runs) {
            this.liveRunEdits.delete(key);
          }
        }
        const ctx = this.caretContext();
        if ((ctx?.kind === 'title' || ctx?.kind === 'cut') && this.tagKey(ctx.tag) === key) {
          const newTag = updated.current_revision?.tags.find((t) => this.tagKey(t) === key);
          if (newTag) {
            this.caretContext.set(newTag.level === HEADING_LEVEL ? { kind: 'title', tag: newTag } : { kind: 'cut', tag: newTag });
          }
        }
      } catch {
        this.error.set('Text konnte nicht gespeichert werden -- bitte erneut versuchen.');
      }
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
    if (root && sel?.focusNode && root.contains(sel.focusNode)) {
      this.followCaretInBook(sel);
    }
    if (!root || !sel || !sel.anchorNode || !root.contains(sel.anchorNode)) {
      // Selection is elsewhere (a sidebar input, nothing at all, ...) --
      // leave caretContext/clipSelection exactly as they were, same as a
      // real editor keeps showing the last selection's formatting while
      // you're typing a style name in a side panel.
      return;
    }
    if (sel.isCollapsed) {
      this.clipSelection.set([]);
      this.textSelection.set([]);
      this.paragraphSelection.set([]);
      this.textSelectionStart.set(null);
      const stop = this.currentStop(sel, root);
      // Every caret position is one of a fixed set of "stops" -- a title
      // or mark's own text, a real gap marker, or a paragraph's end
      // marker. A caret resting anywhere else (native click resolution
      // between two atomic clips, a paragraph container index, a gap that
      // only redirects to a tag) is moved onto its stop, so it's always
      // somewhere it's actually rendered and somewhere typing is handled.
      if (stop && !this.selectionIsInside(sel, stop)) {
        this.placeCaretAtStop(stop, 1);
        return;
      }
      this.caretContext.set(stop ? this.contextForStop(stop) : null);
    } else {
      this.caretContext.set(null);
      this.clipSelection.set(this.clipsInSelection(sel, root));
      this.lastFlowRange = sel.getRangeAt(0).cloneRange();
      const texts = this.textsInSelection(sel, root);
      this.textSelection.set(texts);
      this.paragraphSelection.set(this.paragraphsInSelection(sel, root));
      const first = texts[0] ? root.querySelector<HTMLElement>(`[data-key="${texts[0]}"]`) : null;
      const range = sel.getRangeAt(0);
      this.textSelectionStart.set(
        first ? { key: texts[0], offset: first.contains(range.startContainer) ? this.textOffset(first, range.startContainer, range.startOffset) : 0 } : null,
      );
    }
  }

  // ---- caret stops. Found live, after many rounds of patching ms math:
  // "ich kann den Textcursor immer noch nicht an Anfang oder Ende des
  // Paragraphen setzen". Verified with real mouse clicks: a caret placed
  // as a container index after the last clip had a 0x0 rect -- not
  // rendered at all. Every position is now a real element with its own
  // text node, in DOM order:
  //   paragraph: title (start) · gap · clip · gap · clip · … · end marker
  // The leading gap and a gap right before a mark aren't stops of their
  // own (same boundary as the title / mark next to them). ----

  private caretStops(root: HTMLElement): HTMLElement[] {
    return Array.from(root.querySelectorAll<HTMLElement>('.flow-title, .flow-cut, .flow-gap')).filter(
      (el) => !this.redirectOf(el),
    );
  }

  /** Sibling flow items, skipping page-break spacers. */
  private nextItem(el: Element): HTMLElement | null {
    let n = el.nextElementSibling;
    while (n?.classList.contains('page-spacer')) {
      n = n.nextElementSibling;
    }
    return n as HTMLElement | null;
  }

  private prevItem(el: Element): HTMLElement | null {
    let n = el.previousElementSibling;
    while (n?.classList.contains('page-spacer')) {
      n = n.previousElementSibling;
    }
    return n as HTMLElement | null;
  }

  /** A marker that isn't a stop itself, but stands for the tag next to it. */
  private redirectOf(el: HTMLElement): HTMLElement | null {
    if (!el.classList.contains('flow-gap') || el.classList.contains('flow-end')) {
      return null;
    }
    if (el.classList.contains('lead')) {
      return el.parentElement?.querySelector<HTMLElement>(':scope > .flow-title') ?? null;
    }
    const next = this.nextItem(el);
    return next?.classList.contains('flow-cut') ? next : null;
  }

  private currentStop(sel: Selection, root: HTMLElement): HTMLElement | null {
    const node = sel.anchorNode;
    const el = node instanceof Element ? node : node?.parentElement;
    if (!el || !root.contains(el)) {
      return null;
    }
    const direct = el.closest<HTMLElement>('.flow-title, .flow-cut, .flow-gap');
    if (direct && root.contains(direct)) {
      return this.redirectOf(direct) ?? direct;
    }
    // A container index (a paragraph or the flow root): the stop right
    // before the next element, or the paragraph's end marker.
    if (el === root || el.classList.contains('flow-paragraph')) {
      const nodes = el.childNodes;
      for (let i = sel.anchorOffset; i < nodes.length; i++) {
        const n = nodes[i];
        if (!(n instanceof HTMLElement) || n.classList.contains('page-spacer')) {
          continue;
        }
        if (n.matches('.flow-title, .flow-cut, .flow-gap')) {
          return this.redirectOf(n) ?? n;
        }
        if (n.classList.contains('flow-paragraph')) {
          return n.querySelector<HTMLElement>(':scope > .flow-title');
        }
        const prev = this.prevItem(n);
        if (prev?.classList.contains('flow-gap')) {
          return this.redirectOf(prev) ?? prev;
        }
      }
      const ends = el.querySelectorAll<HTMLElement>('.flow-end');
      return ends.length ? ends[ends.length - 1] : null;
    }
    return null;
  }

  private selectionIsInside(sel: Selection, stop: HTMLElement): boolean {
    return !!sel.anchorNode && stop.contains(sel.anchorNode) && sel.anchorNode !== stop.parentNode;
  }

  private contextForStop(stop: HTMLElement): CaretContext {
    const tagId = stop.dataset['tagId'];
    if (tagId) {
      const tag = this.sortedTags().find((t) => t.id === tagId);
      return tag ? (tag.level === HEADING_LEVEL ? { kind: 'title', tag } : { kind: 'cut', tag }) : null;
    }
    if (stop.classList.contains('flow-end')) {
      const at = Number(stop.dataset['endMs']);
      const nextTitle = stop.closest('.flow-paragraph')?.nextElementSibling?.querySelector<HTMLElement>(':scope > .flow-title');
      return { kind: 'end', at, ordinal: this.ordinalAfter(stop, at), next: nextTitle ? (this.tagOfElement(nextTitle) ?? null) : null };
    }
    const after = this.nextItem(stop);
    const ms = after ? Number(after.dataset['ms']) : NaN;
    return Number.isFinite(ms) ? { kind: 'gap', at: ms, ordinal: this.ordinalAfter(stop, ms) } : null;
  }

  /** The ordinal a tag created at this marker gets: right after every tag
   * at the same position that comes before the marker in the flow. */
  private ordinalAfter(marker: HTMLElement, at: number): number {
    const root = this.flowRoot()?.nativeElement;
    let ordinal = 0;
    for (const el of Array.from(root?.querySelectorAll<HTMLElement>(`[data-tag-id][data-ms="${at}"]`) ?? [])) {
      if (el.compareDocumentPosition(marker) & Node.DOCUMENT_POSITION_FOLLOWING) {
        ordinal = Math.max(ordinal, Number(el.dataset['ordinal']) + 1);
      }
    }
    return ordinal;
  }

  private tagOfElement(el: HTMLElement): StructureTag | undefined {
    return this.sortedTags().find((t) => t.id === el.dataset['tagId']);
  }

  /** Puts the caret on a stop -- into a title/mark's text (at its start
   * when moving forward, its end when moving back), or into a marker's
   * own zero-width text node, where it renders at the marker's font size
   * (clip-tall, see caretFontPx). */
  private placeCaretAtStop(stop: HTMLElement, direction: 1 | -1): void {
    const root = this.flowRoot()?.nativeElement;
    if (!root) {
      return;
    }
    // a title's text may sit in formatted parts (run spans): its first or
    // last text node, wherever it is
    const texts: Text[] = [];
    const walker = document.createTreeWalker(stop, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
      texts.push(n);
    }
    const isText = !stop.classList.contains('flow-gap');
    const text = (isText && direction === -1 ? texts[texts.length - 1] : texts[0]) ?? null;
    const empty = stop.textContent === SequenceViewerComponent.EMPTY_PLACEHOLDER;
    const range = document.createRange();
    if (text) {
      range.setStart(text, isText && direction === -1 && !empty ? text.length : 0);
    } else {
      range.setStart(stop, 0);
    }
    range.collapse(true);
    root.focus();
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    this.clipSelection.set([]);
    this.textSelection.set([]);
    this.paragraphSelection.set([]);
    this.textSelectionStart.set(null);
    this.caretContext.set(this.contextForStop(stop));
  }

  private clipsInSelection(sel: Selection, root: HTMLDivElement): OmTile[] {
    const range = sel.getRangeAt(0);
    const tiles: OmTile[] = [];
    for (const el of root.querySelectorAll<HTMLElement>('.flow-clip')) {
      if (range.intersectsNode(el)) {
        const id = el.dataset['clipKey'];
        const tile = id ? this.omTiles().find((t) => t.key === id) : undefined;
        if (tile) {
          tiles.push(tile);
        }
      }
    }
    return tiles;
  }

  /** The paragraphs a selection touches, by their paragraph tag's key. */
  private paragraphsInSelection(sel: Selection, root: HTMLDivElement): string[] {
    const range = sel.getRangeAt(0);
    const keys: string[] = [];
    for (const para of root.querySelectorAll<HTMLElement>('.flow-paragraph')) {
      const key = para.querySelector<HTMLElement>(':scope > .flow-title')?.dataset['key'];
      if (key && range.intersectsNode(para)) {
        keys.push(key);
      }
    }
    return keys;
  }

  /** The texts a selection covers at least one real character of (not
   * just a placeholder or a caret anchor). */
  private textsInSelection(sel: Selection, root: HTMLDivElement): string[] {
    const range = sel.getRangeAt(0);
    const keys: string[] = [];
    for (const el of root.querySelectorAll<HTMLElement>('.flow-title, .flow-cut')) {
      const key = el.dataset['key'];
      if (!key || !range.intersectsNode(el)) {
        continue;
      }
      const part = document.createRange();
      part.selectNodeContents(el);
      if (range.compareBoundaryPoints(Range.START_TO_START, part) > 0) {
        part.setStart(range.startContainer, range.startOffset);
      }
      if (range.compareBoundaryPoints(Range.END_TO_END, part) < 0) {
        part.setEnd(range.endContainer, range.endOffset);
      }
      const tag = this.tagByKey(key);
      const text = tag && this.displayTitle(tag) ? part.toString().replaceAll('\u200b', '') : '';
      if (text.length > 0) {
        keys.push(key);
      }
    }
    return keys;
  }

  protected isClipSelected(tile: OmTile): boolean {
    return this.clipSelection().some((t) => t.key === tile.key);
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
      // from the clip clicked before to this one -- found in review: the
      // browser extended its own (text) selection from wherever the caret
      // was instead, so clip + shift-clip didn't select the clips between
      const anchor = this.clipAnchor;
      const root = this.flowRoot()?.nativeElement;
      const anchorEl = anchor && root?.querySelector<HTMLElement>(`.flow-clip[data-clip-key="${anchor.key}"]`);
      const el = event.currentTarget as HTMLElement;
      if (anchorEl && anchorEl !== el) {
        const forward = !!(anchorEl.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
        const range = document.createRange();
        range.setStartBefore(forward ? anchorEl : el);
        range.setEndAfter(forward ? el : anchorEl);
        const sel = document.getSelection();
        sel?.removeAllRanges();
        sel?.addRange(range);
      }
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
    const fraction = this.clipFraction(el, event.clientX, event.target as Element | null);
    let gap: HTMLElement | null = null;
    if (fraction < CLIP_EDGE_GAP_FRACTION) {
      gap = this.prevItem(el);
    } else if (fraction > 1 - CLIP_EDGE_GAP_FRACTION) {
      gap = this.nextItem(el);
    }
    // The first clip's left neighbour is its paragraph's leading gap
    // (redirects to the title = paragraph start), the last clip's right
    // neighbour is the paragraph's end marker.
    if (gap?.classList.contains('flow-gap')) {
      this.placeCaretAtStop(this.redirectOf(gap) ?? gap, 1);
      return;
    }
    this.clipSelection.set([tile]);
    this.clipAnchor = tile;
    this.textSelection.set([]);
    this.paragraphSelection.set([]);
    this.textSelectionStart.set(null);
    this.caretContext.set(null);
  }

  /** The clip a plain click selected: where a shift-click selects from. */
  private clipAnchor: OmTile | null = null;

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
    this.placeCaretAtStop(event.currentTarget as HTMLElement, 1);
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

  protected lastTile(para: FlowParagraph): OmTile | null {
    for (let i = para.items.length - 1; i >= 0; i--) {
      const item = para.items[i];
      if (item.kind === 'clip') {
        return item.tile;
      }
    }
    return null;
  }

  protected firstTile(para: FlowParagraph): OmTile | null {
    const item = para.items.find((i) => i.kind === 'clip');
    return item?.kind === 'clip' ? item.tile : null;
  }

  protected isEndSelected(tile: OmTile): boolean {
    const ctx = this.caretContext();
    return ctx?.kind === 'end' && ctx.at === tile.endMs;
  }

  /** A caret's height comes from the font size where it sits, not the
   * box's height -- found live: "mach den Cursor so hoch wie der Clip, in
   * dem er ist". Every marker a caret can rest in gets a font size
   * matching its clip (~1.2em of glyph height = the clip's own height). */
  /** Height of the clip next to the text at items[index] in its own
   * paragraph (the one after it, else the one before) -- the box the
   * text sits in, so it rests on that clip's bottom line. Null in a
   * paragraph without clips: then it's just a line of text (found live:
   * a clip-tall empty box above text at the very start of the document). */
  protected neighbourClipHeight(para: FlowParagraph, index: number): number | null {
    const after = para.items.slice(index + 1).find((i) => i.kind === 'clip');
    const before = [...para.items.slice(0, index)].reverse().find((i) => i.kind === 'clip');
    const clip = after ?? before;
    return clip?.kind === 'clip' ? this.sizeForTile(clip.tile) : null;
  }

  protected titleHasText(para: FlowParagraph): boolean {
    return !!para.headingTag && !!this.displayTitle(para.headingTag);
  }

  /** A paragraph's own text before its first clip sits on the clips'
   * bottom line, like any text between clips -- clips are middle-aligned
   * (their centre ~4px above the text baseline), so the baseline moves
   * down by half a clip. */
  protected titleBaselineShift(para: FlowParagraph, tag: StructureTag): number | null {
    const first = this.firstTile(para);
    return this.displayTitle(tag) && first ? Math.round(4 - this.sizeForTile(first) / 2) : null;
  }

  protected caretFontPx(tile: OmTile | null): number {
    return Math.round((tile ? this.sizeForTile(tile) : 42) * 0.82);
  }

  // An empty title is the paragraph's start position and nothing else:
  // sized like its first clip, so the caret there is clip-tall too. With
  // text it's ordinary text in its own style.

  protected titleFontPx(para: FlowParagraph, tag: StructureTag): number {
    const first = this.firstTile(para);
    // an empty line without clips is just an empty text line
    return this.displayTitle(tag) || !first ? this.effectiveStyle(tag).size || 16 : this.caretFontPx(first);
  }

  protected titleHeightPx(para: FlowParagraph, tag: StructureTag): number | null {
    const first = this.firstTile(para);
    return this.displayTitle(tag) || !first ? null : this.sizeForTile(first);
  }

  /** Found live, a regression from the pt-based line spacing: line-height
   * set to the bare spacing value (6pt) squashed a title's own line to
   * 8px. Spacing is extra leading on top of the text's own height. */
  protected titleLineHeight(para: FlowParagraph, tag: StructureTag): string {
    const height = this.titleHeightPx(para, tag);
    if (height !== null) {
      return `${height}px`;
    }
    return `calc(1.25em + ${this.effectiveStyle(tag).lineSpacing ?? DEFAULT_LINE_SPACING_PT}pt)`;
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
    const marker = event.currentTarget as HTMLElement;
    this.placeCaretAtStop(this.redirectOf(marker) ?? marker, 1);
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
    const key = tileEl?.dataset['clipKey'];
    const tile = key ? this.omTiles().find((t) => t.key === key) : undefined;
    if (!tile || !tileEl) {
      return;
    }
    const fraction = this.clipFraction(tileEl, clientX, el);
    this.seekTo(Math.round(tile.startMs + fraction * (tile.endMs - tile.startMs)));
  }

  // ---- edit mode: the keyboard IS the editor, same as any text editor.
  // Bound directly on the flow element (not document-level) so it never
  // fires while focus is in a sidebar field like the style-name input. ----

  protected onFlowKeydown(event: KeyboardEvent): void {
    if (this.handleEditorShortcut(event)) {
      event.preventDefault();
      return;
    }
    // the caret isn't where this key belongs yet (see holdTypingFor)
    if (this.typingHeld > 0 && this.effectiveMode() === 'edit' && !event.metaKey && !event.ctrlKey && !event.altKey) {
      if (event.key === 'Enter' || event.key === 'Backspace') {
        event.preventDefault();
        this.gapTypeBuffer = event.key === 'Enter' ? `${this.gapTypeBuffer}\n` : this.gapTypeBuffer.slice(0, -1);
        return;
      }
    }
    if ((event.key === 'Backspace' || event.key === 'Delete') && this.effectiveMode() === 'edit') {
      const deleting = this.deleteAcrossSelection();
      if (deleting) {
        event.preventDefault();
        return;
      }
    }
    const ctx = this.caretContext();
    // A tab is text, as in any text editor -- not "move focus elsewhere".
    if (event.key === 'Tab' && !event.metaKey && !event.ctrlKey && !event.altKey && this.effectiveMode() === 'edit') {
      event.preventDefault();
      if (!event.shiftKey && !this.insertIntoText('\t')) {
        this.insertPlainText('\t');
      }
      return;
    }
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
    if (event.key === 'Backspace' || event.key === 'Delete' || event.key === 'Enter') {
      // Text editing inside a title/mark stays native; only the edges,
      // markers and line breaks are handled here -- like a text editor
      // with one rule on top: a clip is a word that can't be deleted.
      const action = this.structuralKeyAction(event.key, ctx);
      if (action) {
        event.preventDefault();
        if (this.effectiveMode() === 'edit') {
          this.holdTypingFor(action);
        }
      }
    }
  }

  /** Undo/redo, outline levels, section boundaries, manual breaks.
   * Chords with Cmd count even while Cmd alone would be the navigate peek
   * (the element's keydown comes before the document's, which ends it). */
  private handleEditorShortcut(event: KeyboardEvent): boolean {
    const mod = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    if (mod && !event.altKey && key === 'z') {
      void (event.shiftKey ? this.redo() : this.undo());
      return true;
    }
    if (event.ctrlKey && !event.metaKey && !event.altKey && key === 'y') {
      void this.redo();
      return true;
    }
    // Strg+Alt+1..9 heading level, Strg+Alt+0 body text (like Word);
    // the code, not the key -- Alt changes the key on a Mac
    const digit = /^Digit([0-9])$/.exec(event.code);
    if (mod && event.altKey && digit) {
      const tag = this.paragraphTag();
      if (tag) {
        void this.setOutlineLevel(tag, Number(digit[1]));
      }
      return true;
    }
    if (event.altKey && event.shiftKey && !mod && event.key.startsWith('Arrow')) {
      const tag = this.paragraphTag();
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        if (tag) {
          void this.shiftOutline(tag, event.key === 'ArrowLeft' ? -1 : 1);
        }
        return true;
      }
      const heading = this.activeSectionTag();
      if (heading) {
        void this.moveSectionBoundary(heading, event.key === 'ArrowUp' ? -1 : 1);
      }
      return true;
    }
    if (event.key === 'Enter' && event.shiftKey && !mod && !event.altKey) {
      this.insertLineBreak();
      return true;
    }
    if (event.key === 'Enter' && mod && !event.altKey) {
      // Seitenumbruch: a new paragraph here that starts on a new page
      const action = this.structuralKeyAction('Enter', this.caretContext(), { pageBreakBefore: true });
      if (action) {
        void action();
      }
      return true;
    }
    return false;
  }

  /** Shift+Enter: a line break inside the paragraph -- a "\n" in the text
   * (or a text of its own between two clips). */
  private insertLineBreak(): void {
    if (this.effectiveMode() !== 'edit' || this.insertIntoText('\n')) {
      return;
    }
    const ctx = this.caretContext();
    if (ctx?.kind === 'gap' || ctx?.kind === 'end') {
      this.typeIntoGap(ctx, '\n');
    }
  }

  private caretOffsetIn(tag: StructureTag): number {
    const sel = document.getSelection();
    if (!this.displayTitle(tag) || sel?.anchorNode?.nodeType !== Node.TEXT_NODE) {
      return 0;
    }
    const el = sel.anchorNode.parentElement?.closest<HTMLElement>('[data-tag-id]');
    return el ? this.textOffset(el, sel.anchorNode, sel.anchorOffset) : sel.anchorOffset;
  }

  /** A caret position as a character offset into a text element -- a
   * page break can split a text run into several text nodes (see
   * pushTextLine), so a node offset alone isn't enough. */
  private textOffset(el: HTMLElement, node: Node | null, offset: number): number {
    if (!node || !el.contains(node)) {
      return 0;
    }
    const range = document.createRange();
    range.setStart(el, 0);
    try {
      range.setEnd(node, offset);
    } catch {
      return 0;
    }
    return range.toString().length;
  }

  /** The text node and offset for a character offset into a text element. */
  private textPoint(el: HTMLElement, offset: number): { node: Text; offset: number } | null {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let last: Text | null = null;
    for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
      if (offset <= n.length) {
        // right after a manual line break: the start of the next line, not
        // the end of the one before
        if (offset === n.length && n.data.endsWith('\n')) {
          const next = walker.nextNode() as Text | null;
          if (next) {
            return { node: next, offset: 0 };
          }
        }
        return { node: n, offset };
      }
      offset -= n.length;
      last = n;
    }
    return last ? { node: last, offset: last.length } : null;
  }

  /** What Backspace/Delete/Enter do at the caret -- null leaves it to the
   * browser (ordinary text editing inside a title/mark). */
  private structuralKeyAction(key: string, ctx: CaretContext, newParagraphStyle: TextStyleAttributes = {}): (() => Promise<void>) | null {
    const none = () => Promise.resolve();
    const root = this.flowRoot()?.nativeElement;
    const sel = document.getSelection();
    if (!ctx || !root || !sel?.isCollapsed) {
      return key === 'Enter' ? none : null;
    }
    const stops = this.caretStops(root);
    const current = this.currentStop(sel, root);
    const index = current ? stops.indexOf(current) : -1;

    if (key === 'Enter') {
      if (ctx.kind === 'gap' || ctx.kind === 'end') {
        // a new paragraph starts right here; the caret goes into it
        if (!this.canCreateTagAt(ctx.at)) {
          return none;
        }
        return () => this.structuralEdit({ index: index + 1 }, (id, rev) =>
          this.sequencesService.addTag(id, rev, ctx.at, '', HEADING_LEVEL, null, ctx.ordinal, [], newParagraphStyle),
        );
      }
      return () => this.splitAtCaret(ctx.tag, this.caretOffsetIn(ctx.tag), index, newParagraphStyle);
    }

    if (ctx.kind === 'gap' || ctx.kind === 'end') {
      // Delete at a paragraph's end joins the next paragraph onto it; at
      // a marker nothing else is deletable (the clip next to it is a word)
      if (key === 'Delete' && ctx.kind === 'end' && ctx.next) {
        const next = ctx.next;
        return () => this.removeParagraphBreak(next, index);
      }
      return none;
    }

    const tag = ctx.tag;
    const empty = !this.displayTitle(tag);
    const offset = this.caretOffsetIn(tag);
    const textLength = this.displayTitle(tag).length;
    const tagEl = root.querySelector<HTMLElement>(`[data-key="${this.tagKey(tag)}"]`);
    const paraEl = tagEl?.closest('.flow-paragraph');
    const hasItems = !!paraEl?.querySelector('.flow-clip, .flow-cut');

    // Deleting a text's last character. Found live: the browser then
    // removes the whole (now empty) element by itself, nothing is saved,
    // and the old text comes back with the next redraw -- impossible to
    // delete. Done here instead.
    const k = this.tagKey(tag);
    if (textLength === 1 && (key === 'Backspace' ? offset === 1 : offset === 0) && tagEl) {
      if (ctx.kind === 'cut') {
        return () => {
          this.liveTitleEdits.delete(k);
          this.liveTitleDom.delete(k);
          this.liveRunEdits.delete(k);
          return this.structuralEdit({ index: Math.max(0, index - 1), end: true }, (id, rev) =>
            this.sequencesService.deleteTag(id, rev, this.fresh(tag).id));
        };
      }
      return async () => {
        this.liveTitleEdits.set(k, '');
        this.liveTitleDom.delete(k);
        this.liveRunEdits.set(k, []);
        afterNextRender(() => this.placeCaretAtStartOfTitle(tagEl.dataset['tagId'] ?? tag.id), { injector: this.injector });
        if (this.titleSyncTimer) {
          clearTimeout(this.titleSyncTimer);
        }
        this.titleSyncTimer = setTimeout(() => void this.syncTitleEdits(), 600);
      };
    }

    if (key === 'Backspace') {
      if (!empty && offset > 0) {
        return null;
      }
      if (ctx.kind === 'cut') {
        // at the start of text between clips: the space before it belongs
        // to the clip and stays; an emptied text disappears
        return empty ? () => this.structuralEdit({ index: index - 1, end: true }, (id, rev) =>
          this.sequencesService.deleteTag(id, rev, this.fresh(tag).id)) : none;
      }
      if (index <= 0) {
        return none;
      }
      return () => this.removeParagraphBreak(tag, index - 1);
    }

    // Delete
    if (!empty && offset < textLength) {
      return null;
    }
    if (ctx.kind === 'cut' || hasItems) {
      return none;
    }
    if (empty) {
      // an empty line on its own: Delete removes it
      return () => this.structuralEdit({ index }, (id, rev) => this.sequencesService.deleteTag(id, rev, this.fresh(tag).id));
    }
    const nextTitle = paraEl?.nextElementSibling?.querySelector<HTMLElement>(':scope > .flow-title');
    const next = nextTitle ? this.tagOfElement(nextTitle) : undefined;
    return next ? () => this.removeParagraphBreak(next, index, { key: this.tagKey(tag), end: true }) : none;
  }

  /** The current version of a tag captured before an await (ids change
   * with every revision fork). */
  private fresh(tag: StructureTag): StructureTag {
    return this.tagByKey(this.tagKey(tag)) ?? tag;
  }

  /** Removes the paragraph break `tag` stands for. An empty paragraph
   * just disappears; one with text keeps it, as text between clips at the
   * same place in the previous paragraph -- nothing typed is ever lost. */
  private removeParagraphBreak(tag: StructureTag, index: number, caret?: { key: string; end: boolean }): Promise<void> {
    const empty = !this.displayTitle(tag);
    const target = caret ?? (empty ? { index, end: true } : { key: `${tag.at}:${tag.ordinal}:2`, end: false });
    return this.structuralEdit(target, (id, rev) => {
      const current = this.fresh(tag);
      return empty
        ? this.sequencesService.deleteTag(id, rev, current.id)
        : this.sequencesService.updateTag(id, rev, current.id, { level: 2 });
    });
  }

  /** Return inside a title or a text between clips: the text after the
   * caret starts a new paragraph right after it (with whatever follows),
   * like splitting a line in a text editor. */
  private async splitAtCaret(tag: StructureTag, offset: number, index: number, newParagraphStyle: TextStyleAttributes = {}): Promise<void> {
    const text = this.displayTitle(tag);
    const left = text.slice(0, offset);
    const right = text.slice(offset);
    // the formatted parts go along with their text
    const runs = this.displayRuns(tag);
    const leftRuns = sliceRuns(runs, 0, offset);
    const rightRuns = sliceRuns(runs, offset, text.length);
    const dropMark = tag.level !== HEADING_LEVEL && !left;
    await this.structuralEdit({ index: dropMark ? index : index + 1 }, async (id, rev) => {
      const current = this.fresh(tag);
      let updated = await this.sequencesService.addTag(
        id, rev, current.at, right, HEADING_LEVEL, null, current.ordinal + 1, rightRuns, newParagraphStyle,
      );
      const kept = updated.current_revision?.tags.find((t) => this.tagKey(t) === this.tagKey(current));
      if (kept && updated.current_revision_id && (kept.title !== left || !runsEqual(kept.runs ?? [], leftRuns))) {
        updated = dropMark
          ? await this.sequencesService.deleteTag(id, updated.current_revision_id, kept.id)
          : await this.sequencesService.updateTag(id, updated.current_revision_id, kept.id, { title: left, runs: leftRuns });
      }
      return updated;
    });
  }

  /** One structural edit on the latest revision -- pending title typing
   * is saved first (found live: Backspace on just-typed text raced its
   * own pending save on the same revision id) -- then the caret goes to a
   * stop of the re-rendered flow: by its index in the stop order, or a
   * tag by key; at its start, or its end. */
  /** Runs a revision-checked tag edit. When the sequence moved on in the
   * meantime (409 -- another tab, another person), it reloads the sequence
   * and runs the edit once more on the latest revision instead of losing
   * it. Edits look their tags up by key (fresh/tagByKey), so the retry
   * reaches the same tags under their new ids. */
  private writeQueue: Promise<unknown> = Promise.resolve();

  /** Runs a revision-checked tag edit. Edits run one after another
   * (found live: a title save and a new paragraph sent at the same moment
   * blocked each other with 409s). When the sequence moved on anyway
   * (another tab, another person), it reloads the sequence and runs the
   * edit once more on the latest revision instead of losing it. Edits
   * look their tags up by key (fresh/tagByKey), so the retry reaches the
   * same tags under their new ids. */
  private withLatestRevision(edit: (sequenceId: string, revisionId: string) => Promise<Sequence>): Promise<Sequence> {
    const run = async (): Promise<Sequence> => {
      const sequence = this.sequence();
      if (!sequence?.current_revision_id) {
        throw new Error('sequence not loaded');
      }
      let result: Sequence;
      let base = sequence.current_revision_id;
      try {
        result = await edit(sequence.id, base);
      } catch (e) {
        if (!(e instanceof HttpErrorResponse) || e.status !== 409) {
          throw e;
        }
        await this.refreshSequence();
        const latest = this.sequence();
        if (!latest?.current_revision_id) {
          throw e;
        }
        base = latest.current_revision_id;
        result = await edit(latest.id, base);
      }
      this.sequence.set(result);
      if (result.current_revision_id) {
        this.noteRevisionWrite(base, result.current_revision_id);
      }
      return result;
    };
    const next = this.writeQueue.then(run, run);
    this.writeQueue = next.catch(() => undefined);
    return next;
  }

  // ---- Rückgängig / Wiederholen (see undo-history.ts). Every revision
  // write is recorded -- by itself, or as part of the user action around
  // it (undoable), which also catches the parts outside the revision:
  // clip formatting (features) and the page setup. ----

  private readonly history = new UndoHistory<Feature[], Partial<PageSetup>>();
  /** Bumped whenever the history changes, so the buttons follow. */
  private readonly historyVersion = signal(0);
  protected readonly canUndo = computed(() => (this.historyVersion(), this.history.canUndo));
  protected readonly canRedo = computed(() => (this.historyVersion(), this.history.canRedo));
  protected readonly undoTitle = computed(() => (this.historyVersion(), this.history.undoLabel));
  protected readonly redoTitle = computed(() => (this.historyVersion(), this.history.redoLabel));
  private undoGroup: {
    before: string | null;
    after: string | null;
    features: Feature[];
    page: Partial<PageSetup>;
  } | null = null;
  private undoReplaying = false;
  private undoBusy = false;

  private noteRevisionWrite(before: string, after: string): void {
    if (this.undoReplaying || before === after) {
      return;
    }
    if (this.undoGroup) {
      this.undoGroup.before ??= before;
      this.undoGroup.after = after;
      return;
    }
    this.history.record({ label: 'Bearbeiten', revision: { before, after, current: after }, time: Date.now() });
    this.historyVersion.update((v) => v + 1);
  }

  /** One undo step for a whole user action, however many writes it takes.
   * Pending typing is saved first, as its own step. */
  private async undoable<T>(label: string, action: () => Promise<T>, typingKey?: string): Promise<T> {
    if (this.undoGroup || this.undoReplaying) {
      return action();
    }
    if (!typingKey) {
      await this.flushPendingTitleSync();
    }
    const start = this.sequence();
    const group = { before: null, after: null, features: start?.features ?? [], page: start?.page ?? {} };
    this.undoGroup = group;
    try {
      return await action();
    } finally {
      this.undoGroup = null;
      const end = this.sequence();
      const entry: UndoEntry<Feature[], Partial<PageSetup>> = { label, time: Date.now(), typingKey };
      if (group.before && group.after && group.before !== group.after) {
        entry.revision = { before: group.before, after: group.after, current: group.after };
      }
      if (end && featuresKey(group.features) !== featuresKey(end.features)) {
        entry.features = { before: group.features, after: end.features };
      }
      if (end && JSON.stringify(group.page) !== JSON.stringify(end.page ?? {})) {
        entry.page = { before: group.page, after: end.page ?? {} };
      }
      if (entry.revision || entry.features || entry.page) {
        this.history.record(entry);
        this.historyVersion.update((v) => v + 1);
      }
    }
  }

  protected undo(): Promise<void> {
    return this.replayHistory('undo');
  }

  protected redo(): Promise<void> {
    return this.replayHistory('redo');
  }

  private async replayHistory(direction: 'undo' | 'redo'): Promise<void> {
    if (this.undoBusy) {
      return;
    }
    this.undoBusy = true;
    const caretKey = this.caretKeyForRestore();
    try {
      await this.flushPendingTitleSync();
      await this.writeQueue;
      const entry = direction === 'undo' ? this.history.peekUndo() : this.history.peekRedo();
      const sequence = this.sequence();
      if (!entry || !sequence?.current_revision_id) {
        return;
      }
      if (!UndoHistory.applies(entry, sequence.current_revision_id)) {
        this.history.clear();
        this.historyVersion.update((v) => v + 1);
        this.error.set('Rückgängig/Wiederholen nicht möglich -- die Sequenz wurde inzwischen anderswo geändert.');
        return;
      }
      this.error.set(null);
      this.undoReplaying = true;
      let newCurrent: string | null = null;
      if (entry.revision) {
        const target = direction === 'undo' ? entry.revision.before : entry.revision.after;
        const updated = await this.sequencesService.revert(sequence.id, sequence.current_revision_id, target);
        this.liveTitleDom.clear();
        this.sequence.set(updated);
        newCurrent = updated.current_revision_id;
      }
      if (entry.features) {
        await this.restoreFeatures(direction === 'undo' ? entry.features.before : entry.features.after);
      }
      if (entry.page) {
        await this.restorePage(direction === 'undo' ? entry.page.before : entry.page.after);
      }
      if (entry.custom) {
        await (direction === 'undo' ? entry.custom.undo() : entry.custom.redo());
      }
      if (entry.features || entry.page) {
        await this.refreshSequence();
      }
      if (direction === 'undo') {
        this.history.completeUndo(newCurrent);
      } else {
        this.history.completeRedo(newCurrent);
      }
      this.refreshContext(this.sequence()!);
      this.restoreCaretAfterReplay(caretKey);
    } catch {
      this.error.set(`${direction === 'undo' ? 'Rückgängig' : 'Wiederholen'} fehlgeschlagen.`);
    } finally {
      this.undoReplaying = false;
      this.undoBusy = false;
      this.historyVersion.update((v) => v + 1);
    }
  }

  private caretKeyForRestore(): string | null {
    const ctx = this.caretContext();
    return ctx?.kind === 'title' || ctx?.kind === 'cut' ? this.tagKey(ctx.tag) : (this.paragraphTag() ? this.tagKey(this.paragraphTag()!) : null);
  }

  private restoreCaretAfterReplay(key: string | null): void {
    setTimeout(() => {
      const root = this.flowRoot()?.nativeElement;
      if (!root) {
        return;
      }
      const target = (key ? root.querySelector<HTMLElement>(`[data-key="${key}"]`) : null) ?? this.caretStops(root)[0];
      if (target) {
        this.placeCaretAtStop(target, -1);
      }
    }, 0);
  }

  /** Makes the clip formatting features equal to a snapshot -- matched
   * by type and range (ids change when one is created again). */
  private async restoreFeatures(target: Feature[]): Promise<void> {
    const sequence = this.sequence();
    if (!sequence) {
      return;
    }
    const range = (f: Feature) => `${f.type}|${f.start}|${f.end}`;
    const wanted = new Map(target.map((f) => [range(f), f]));
    const present = new Set<string>();
    for (const f of sequence.features) {
      const t = wanted.get(range(f));
      if (!t || present.has(range(f))) {
        await this.sequencesService.deleteFeature(sequence.id, f.id);
        continue;
      }
      present.add(range(f));
      if (JSON.stringify(t.properties) !== JSON.stringify(f.properties) || t.style_id !== f.style_id) {
        const cleared = Object.fromEntries(Object.keys(f.properties).filter((k) => !(k in t.properties)).map((k) => [k, null]));
        await this.sequencesService.updateFeature(sequence.id, f.id, {
          properties: { ...cleared, ...t.properties } as Feature['properties'],
          style_id: t.style_id,
        });
      }
    }
    for (const t of target) {
      if (!present.has(range(t))) {
        await this.sequencesService.createFeature(sequence.id, t.type, t.start, t.end, t.properties, t.style_id);
      }
    }
  }

  private async restorePage(target: Partial<PageSetup>): Promise<void> {
    const sequence = this.sequence();
    if (!sequence) {
      return;
    }
    const keys = new Set([...Object.keys(sequence.page ?? {}), ...Object.keys(target)]) as Set<keyof PageSetup>;
    const patch = Object.fromEntries([...keys].map((k) => [k, target[k] ?? null]));
    await this.sequencesService.updateSequence(sequence.id, { page: patch });
  }

  /** A selection over more than one text (or text and clips): the browser
   * would delete it from the page only -- found live: nothing of it was
   * saved. Instead, as in a text editor: the selected part of every text
   * goes, paragraph breaks inside the selection go (the paragraph after
   * joins the one before; its remaining text stays, as text between
   * clips), emptied texts between clips disappear. Clips stay -- they are
   * the video. Null when the selection lies within one text (the
   * browser's own editing handles that). */
  private deleteAcrossSelection(): Promise<void> | null {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    if (!sel || !root || sel.isCollapsed || !sel.rangeCount || this.selectionTextElement()) {
      return null;
    }
    const range = sel.getRangeAt(0);
    if (!root.contains(range.commonAncestorContainer)) {
      return null;
    }
    const nbsp = SequenceViewerComponent.EMPTY_PLACEHOLDER;
    type Op = { key: string; remove?: boolean; title?: string; level?: number; runs?: TextRun[] };
    const ops: Op[] = [];
    const elements = Array.from(root.querySelectorAll<HTMLElement>('.flow-title[data-key], .flow-cut[data-key]')).filter((el) =>
      range.intersectsNode(el),
    );
    let caret: { key?: string; index?: number; end?: boolean } = { index: 0 };
    elements.forEach((el, n) => {
      const key = el.dataset['key']!;
      const tag = this.tagByKey(key);
      if (!tag) {
        return;
      }
      const text = this.displayTitle(tag) ? (el.textContent ?? '').replaceAll(nbsp, ' ') : '';
      const start = el.contains(range.startContainer) ? this.textOffset(el, range.startContainer, range.startOffset) : 0;
      const end = el.contains(range.endContainer) ? this.textOffset(el, range.endContainer, range.endOffset) : text.length;
      const rest = text.slice(0, start) + text.slice(end);
      const restRuns = removeRange(this.displayRuns(tag), start, end, rest.length);
      const breakInside = tag.level === HEADING_LEVEL && !el.contains(range.startContainer);
      if (breakInside) {
        ops.push(rest.trim() ? { key, level: 2, title: rest, runs: restRuns } : { key, remove: true });
      } else if (tag.level !== HEADING_LEVEL && !rest.trim()) {
        ops.push({ key, remove: true });
      } else if (rest !== text) {
        ops.push({ key, title: rest, runs: restRuns });
      }
      if (n === 0) {
        const stops = this.caretStops(root);
        caret = breakInside || (tag.level !== HEADING_LEVEL && !rest.trim())
          ? { index: Math.max(0, stops.indexOf(el) - 1), end: true }
          : { key, end: true };
      }
    });
    if (!ops.length) {
      return Promise.resolve();
    }
    for (const op of ops) {
      this.liveTitleEdits.delete(op.key);
      this.liveTitleDom.delete(op.key);
      this.liveRunEdits.delete(op.key);
    }
    return this.structuralEdit(caret, async (id, rev) => {
      let current: Sequence | null = null;
      for (const op of ops) {
        const tags: StructureTag[] = current?.current_revision?.tags ?? this.sequence()?.current_revision?.tags ?? [];
        const tag: StructureTag | undefined = tags.find((t) => this.tagKey(t) === op.key);
        if (!tag) {
          continue;
        }
        const revision: string = current?.current_revision_id ?? rev;
        current = op.remove
          ? await this.sequencesService.deleteTag(id, revision, tag.id)
          : await this.sequencesService.updateTag(id, revision, tag.id, {
              title: op.title,
              ...(op.runs ? { runs: op.runs } : {}),
              ...(op.level ? { level: op.level } : {}),
            });
      }
      return current ?? this.sequence()!;
    });
  }

  private async structuralEdit(
    caret: { index?: number; key?: string; end?: boolean },
    edit: (sequenceId: string, revisionId: string) => Promise<Sequence>,
  ): Promise<void> {
    this.typingHeld++;
    let done = false;
    try {
      await this.flushPendingTitleSync();
      if (this.sequence()?.current_revision_id) {
        this.error.set(null);
        this.sequence.set(await this.withLatestRevision(edit));
        done = true;
      }
    } catch {
      this.error.set('Ändern fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
    if (!done) {
      this.gapTypeBuffer = '';
      this.typingHeld--;
      return;
    }
    setTimeout(() => {
      const root = this.flowRoot()?.nativeElement;
      if (!root) {
        this.typingHeld--;
        return;
      }
      const stops = this.caretStops(root);
      const target = caret.key
        ? root.querySelector<HTMLElement>(`[data-key="${caret.key}"]`)
        : stops[Math.max(0, Math.min(caret.index ?? 0, stops.length - 1))];
      if (target) {
        this.placeCaretAtStop(target, caret.end ? -1 : 1);
      }
      this.releaseTyping();
    }, 0);
  }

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

  /** The ms position a paragraph is currently being created at, if any --
   * createTagAt is async (one API round trip), and caretContext only
   * flips from 'gap' to 'title' once it resolves. Found live by actually
   * typing several characters fast into a gap: every keystroke that landed
   * before the first one's round trip completed still saw caretContext as
   * 'gap' and tried to create a *second*, competing paragraph at the exact
   * same position -- only one survived, with the wrong character. This
   * guard (plus gapTypeBuffer below) makes every keystroke after the first
   * queue up instead of racing a duplicate creation. */
  private pendingGapCreation: string | null = null;
  private gapTypeBuffer = '';
  /** Structural edits whose caret isn't in place yet: typing waits. */
  private typingHeld = 0;

  /** Typing into a gap writes text between the two clips there, like
   * text between two words -- found live: "zwischen den Wörtern (Clips)
   * soll man auch einfach Text schreiben können [...] ein Absatz entsteht
   * erst durch ein RETURN". The text is a level-2 tag (a mark) at that
   * position; only Enter creates a paragraph. The first character creates
   * the tag and goes into it in one motion. */
  /** Paste inserts plain text only, exactly as if it were typed -- found
   * live: the browser's own paste put the clipboard's HTML (e.g. a copy of
   * a text element of this very page, attributes and all) into the flow,
   * which the editor never saw as text, and pasting into a gap between
   * clips did nothing at all. Line breaks become spaces (a paragraph is
   * one text run). */
  protected onFlowPaste(event: ClipboardEvent): void {
    event.preventDefault();
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    const stretch = this.stretchFrom(event.clipboardData);
    if (stretch) {
      void this.pasteStretch(stretch);
      return;
    }
    this.insertPlainText(event.clipboardData?.getData('text/plain') ?? '');
  }

  /** Puts text straight into the title/mark with the (collapsed) caret,
   * without the browser's editing -- for a tab, which browsers would turn
   * into spaces or drop in ordinary text. The formatted part before the
   * caret takes it in, as with typing. False when the caret isn't in a
   * text. */
  private insertIntoText(insert: string): boolean {
    const sel = document.getSelection();
    const anchor = sel?.anchorNode;
    const anchorEl = anchor instanceof Element ? anchor : anchor?.parentElement;
    const el = anchorEl?.closest<HTMLElement>('.flow-title[data-key], .flow-cut[data-key]');
    const key = el?.dataset['key'];
    const tag = key ? this.tagByKey(key) : undefined;
    if (!sel || !sel.isCollapsed || !el || !key || !tag) {
      return false;
    }
    const text = this.displayTitle(tag);
    const offset = text ? Math.min(text.length, this.textOffset(el, sel.anchorNode, sel.anchorOffset)) : 0;
    const next = text.slice(0, offset) + insert + text.slice(offset);
    const runs = this.displayRuns(tag).map((r) =>
      r.end < offset ? r : r.start < offset ? { ...r, end: r.end + insert.length } : { ...r, start: r.start + insert.length, end: r.end + insert.length },
    );
    this.liveTitleEdits.set(key, next);
    this.liveRunEdits.set(key, normalizeRuns(runs, next.length));
    this.liveTitleDom.delete(key);
    this.placeholderShown.delete(key);
    const caret = offset + insert.length;
    afterNextRender(() => {
      const target = this.flowRoot()?.nativeElement.querySelector<HTMLElement>(`[data-key="${key}"]`);
      const point = target ? this.textPoint(target, caret) : null;
      if (point) {
        const range = document.createRange();
        range.setStart(point.node, point.offset);
        range.collapse(true);
        document.getSelection()?.removeAllRanges();
        document.getSelection()?.addRange(range);
      }
    }, { injector: this.injector });
    if (this.titleSyncTimer) {
      clearTimeout(this.titleSyncTimer);
    }
    this.titleSyncTimer = setTimeout(() => void this.syncTitleEdits(), 600);
    return true;
  }

  /** Inserts text at the caret as if typed: into a title/mark natively,
   * or -- at a gap between clips -- as a new text there. execCommand
   * doesn't raise beforeinput, so the gap case goes through typeIntoGap
   * directly (found live: pasting into a gap did nothing). */
  private insertPlainText(raw: string): void {
    const text = raw.replace(/\s*[\r\n]+\s*/g, ' ');
    if (!text || this.effectiveMode() !== 'edit') {
      return;
    }
    const replacing = this.deleteAcrossSelection();
    if (replacing) {
      void replacing.then(() => setTimeout(() => this.insertPlainText(text), 0));
      return;
    }
    const flow = this.flowRoot()?.nativeElement;
    if (flow && !flow.contains(document.activeElement)) {
      flow.focus({ preventScroll: true });
    }
    const ctx = this.caretContext();
    if (ctx?.kind === 'gap' || ctx?.kind === 'end') {
      this.typeIntoGap(ctx, text);
      return;
    }
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    const anchor = sel?.anchorNode;
    const anchorEl = anchor instanceof Element ? anchor : anchor?.parentElement;
    if (sel && root && anchorEl?.closest('.flow-gap') && (ctx?.kind === 'title' || ctx?.kind === 'cut')) {
      const stop = this.currentStop(sel, root);
      if (!stop || stop.classList.contains('flow-gap')) {
        return;
      }
      this.placeCaretAtStop(stop, 1);
    }
    document.execCommand('insertText', false, text);
  }

  protected onFlowBeforeInput(event: InputEvent): void {
    // Edit menu Undo/Redo: ours, never the browser's DOM history
    if (event.inputType === 'historyUndo' || event.inputType === 'historyRedo') {
      event.preventDefault();
      void (event.inputType === 'historyUndo' ? this.undo() : this.redo());
      return;
    }
    if (this.effectiveMode() !== 'edit') {
      return;
    }
    // Typed while a new paragraph or text is still being created: kept,
    // and written once the caret is in it. Found live: at the end of the
    // sequence "neu" became "nu", a letter typed in between went nowhere.
    if (this.typingHeld > 0 && event.inputType === 'insertText' && event.data) {
      event.preventDefault();
      this.gapTypeBuffer += event.data;
      return;
    }
    if (event.inputType.startsWith('delete') || event.inputType === 'insertText' || event.inputType.startsWith('insertFrom')) {
      const deleting = this.deleteAcrossSelection();
      if (deleting) {
        event.preventDefault();
        const data = event.inputType === 'insertText' ? event.data : event.inputType.startsWith('insertFrom')
          ? (event.dataTransfer?.getData('text/plain') ?? event.data) : null;
        if (data) {
          // after the caret is back in place (structuralEdit's own timeout)
          void deleting.then(() => setTimeout(() => this.insertPlainText(data), 0));
        }
        return;
      }
    }
    const ctx = this.caretContext();
    // A marker's zero-width text node only anchors the caret -- nothing
    // the browser would write into it natively is ever wanted there.
    // Found live: with the caret stuck in a paragraph's leading gap (its
    // context already "title"), typed text landed in the gap itself --
    // never saved, and the DOM out of sync with Angular.
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    const anchor = sel?.anchorNode;
    const anchorEl = anchor instanceof Element ? anchor : anchor?.parentElement;
    if (sel && root && anchorEl?.closest('.flow-gap') && (ctx?.kind === 'title' || ctx?.kind === 'cut')) {
      event.preventDefault();
      const stop = this.currentStop(sel, root);
      if (stop && !stop.classList.contains('flow-gap') && event.inputType === 'insertText' && event.data) {
        this.placeCaretAtStop(stop, 1);
        document.execCommand('insertText', false, event.data);
      }
      return;
    }
    if (ctx?.kind !== 'gap' && ctx?.kind !== 'end') {
      return;
    }
    event.preventDefault();
    if (event.inputType === 'insertFromPaste' || event.inputType === 'insertFromDrop') {
      this.insertPlainText(event.dataTransfer?.getData('text/plain') ?? event.data ?? '');
      return;
    }
    if (event.inputType !== 'insertText' || !event.data) {
      return;
    }
    this.typeIntoGap(ctx, event.data);
  }

  /** Text right here: at a gap between two clips, or after a paragraph's
   * last clip (the end marker) -- a new text there, typed or pasted. */
  private typeIntoGap(ctx: { at: number; ordinal: number }, data: string): void {
    if (!this.canCreateTagAt(ctx.at)) {
      return;
    }
    const pending = `${ctx.at}:${ctx.ordinal}`;
    if (this.pendingGapCreation === pending) {
      this.gapTypeBuffer += data;
      return;
    }
    this.pendingGapCreation = pending;
    void this.createTagAt(ctx.at, data, 2, ctx.ordinal);
  }

  /** A tag may sit anywhere up to and including the sequence end (an
   * empty paragraph after the last clip) -- never past it. Found live the
   * hard way: a tag stored past the end made every later GET fail (the
   * API now rejects it too). */
  private canCreateTagAt(ms: number): boolean {
    const length = this.sequence()?.current_revision?.length;
    return length === undefined || length === null || ms <= length;
  }

  private async createTagAt(at: number, initialText: string, level: number, ordinal: number): Promise<void> {
    this.typingHeld++;
    let newTag: StructureTag | undefined;
    try {
      await this.flushPendingTitleSync();
      if (this.sequence()?.current_revision_id) {
        this.error.set(null);
        const updated = await this.withLatestRevision((id, rev) =>
          this.sequencesService.addTag(id, rev, at, initialText, level, null, ordinal),
        );
        this.sequence.set(updated);
        newTag = updated.current_revision?.tags.find((t) => t.at === at && t.level === level && t.ordinal === ordinal);
      }
    } catch {
      this.error.set('Anlegen fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
    const created = newTag;
    if (!created) {
      this.pendingGapCreation = null;
      this.gapTypeBuffer = '';
      this.typingHeld--;
      return;
    }
    this.caretContext.set(level === HEADING_LEVEL ? { kind: 'title', tag: created } : { kind: 'cut', tag: created });
    setTimeout(() => {
      this.placeCaretAtEndOfTitle(created.id);
      this.pendingGapCreation = null;
      this.releaseTyping();
    }, 0);
  }

  /** A key's structural edit: typing waits until its caret is in place. */
  private holdTypingFor(action: () => Promise<void>): void {
    this.typingHeld++;
    // the edit places its caret in a timeout of its own
    void action().finally(() => setTimeout(() => this.releaseTyping(), 10));
  }

  /** The caret is in place: what was typed meanwhile goes there. */
  private releaseTyping(): void {
    if (this.typingHeld > 1) {
      this.typingHeld--;
    } else {
      this.drainHeldTyping();
    }
  }

  /** Writes what was typed meanwhile, a piece at a time: text up to the
   * next Return, then the Return with the caret where that left it. New
   * keys keep queueing behind it until everything is written. */
  private drainHeldTyping(): void {
    const held = this.gapTypeBuffer;
    const line = held.indexOf('\n');
    if (!held) {
      this.typingHeld--;
      return;
    }
    if (line !== 0) {
      const text = line < 0 ? held : held.slice(0, line);
      this.gapTypeBuffer = held.slice(text.length);
      if (!this.insertIntoText(text)) {
        document.execCommand('insertText', false, text);
      }
      setTimeout(() => this.drainHeldTyping(), 0);
      return;
    }
    this.gapTypeBuffer = held.slice(1);
    this.onSelectionChange();
    const action = this.structuralKeyAction('Enter', this.caretContext());
    void (action?.() ?? Promise.resolve()).finally(() => setTimeout(() => this.drainHeldTyping(), 10));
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
    const text = el.textContent ?? '';
    // before an empty tag's placeholder, never after it
    const empty = text === SequenceViewerComponent.EMPTY_PLACEHOLDER;
    const point = this.textPoint(el, atStart || empty ? 0 : text.length);
    if (point) {
      range.setStart(point.node, point.offset);
    } else {
      range.setStart(el, 0);
    }
    range.collapse(true);
    const sel = document.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
  }

  /** Arrow-key stepping, one caret stop at a time -- found live: native
   * caret movement skips a whole run of contenteditable=false clips in one
   * press, not "von Zwischenraum zu Zwischenraum" (one gap at a time).
   * Within a title/mark's own text native letter-by-letter movement is
   * left alone; only stepping out of it at its edge is intercepted. */
  private handleArrowStep(direction: 1 | -1): boolean {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    if (!sel || !root || !sel.isCollapsed) {
      return false;
    }
    const current = this.currentStop(sel, root);
    if (!current) {
      return false;
    }
    const isText = !current.classList.contains('flow-gap') && !current.classList.contains('collapsed');
    if (isText) {
      const inside = current.contains(sel.anchorNode);
      const textLength = ((inside ? current : sel.anchorNode)?.textContent ?? '').length;
      const offset = inside ? this.textOffset(current, sel.anchorNode, sel.anchorOffset) : sel.anchorOffset;
      const atEnd = direction === 1 && offset >= textLength;
      const atStart = direction === -1 && offset === 0;
      if (!atEnd && !atStart) {
        // a page break inside the text: native movement would spend one
        // press just stepping over the (invisible) spacer
        const node = sel.anchorNode;
        const neighbour = node?.nodeType === Node.TEXT_NODE
          ? direction === 1
            ? sel.anchorOffset === (node as Text).length ? node.nextSibling : null
            : sel.anchorOffset === 0 ? node.previousSibling : null
          : null;
        if (!inside || !(neighbour instanceof HTMLElement) || !neighbour.classList.contains('page-spacer')) {
          return false;
        }
        const point = this.textPoint(current, offset + direction);
        if (point) {
          const range = document.createRange();
          range.setStart(point.node, point.offset);
          range.collapse(true);
          sel.removeAllRanges();
          sel.addRange(range);
        }
        return true;
      }
    }
    const stops = this.caretStops(root);
    const target = stops[stops.indexOf(current) + direction];
    if (target) {
      this.placeCaretAtStop(target, direction);
    }
    return true;
  }

  /** ArrowDown/ArrowUp -- found live: "es soll möglich sein, mit dem
   * Cursor nach unten in die untere Zeile zu springen und dort zwischen
   * zwei Clips zu sein". Resolved geometrically: every stop's own rect
   * says which visual row it's on (clips wrap at different widths and
   * heights, so no fixed line-height guess); the nearest row above/below,
   * then the stop on it horizontally closest to the caret. Rows are
   * compared by vertical centre, since text and clips on one line have
   * different tops. */
  private handleArrowLineStep(direction: 1 | -1): boolean {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    if (!sel || !root || !sel.isCollapsed) {
      return false;
    }
    const current = this.currentStop(sel, root);
    if (!current) {
      return false;
    }
    const caretRect = sel.getRangeAt(0).getClientRects()[0];
    const currentRect = current.getBoundingClientRect();
    const currentX = caretRect && caretRect.height > 0 ? caretRect.left : currentRect.left + currentRect.width / 2;
    const centre = (r: DOMRect) => r.top + r.height / 2;
    const currentY = centre(currentRect);
    const EPS = 12;
    const stops = this.caretStops(root).map((el) => ({ el, rect: el.getBoundingClientRect() }));
    let targetY: number | null = null;
    for (const { rect } of stops) {
      const y = centre(rect);
      if (direction === 1 && y > currentY + EPS) {
        targetY = targetY === null ? y : Math.min(targetY, y);
      } else if (direction === -1 && y < currentY - EPS) {
        targetY = targetY === null ? y : Math.max(targetY, y);
      }
    }
    if (targetY === null) {
      return true;
    }
    let best: HTMLElement | null = null;
    let bestDist = Infinity;
    for (const { el, rect } of stops) {
      if (Math.abs(centre(rect) - targetY) > EPS) {
        continue;
      }
      const x = el.classList.contains('flow-gap') ? rect.left + rect.width / 2 : rect.left;
      const dist = Math.abs(x - currentX);
      if (dist < bestDist) {
        bestDist = dist;
        best = el;
      }
    }
    if (best) {
      this.placeCaretAtStop(best, 1);
    }
    return true;
  }

  @HostListener('document:keydown', ['$event'])
  protected onKeydown(event: KeyboardEvent): void {
    const target = event.target as HTMLElement | null;
    const inField = !!target?.closest?.('input, textarea, select, [contenteditable="true"]');
    if (!event.defaultPrevented && !inField && (event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'z') {
      event.preventDefault();
      void (event.shiftKey ? this.redo() : this.undo());
    }
    if (this.viewerMode() === 'navigate' && !inField && !event.metaKey && !event.ctrlKey && !event.altKey && !event.defaultPrevented) {
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        this.stepPosition(event.key === 'ArrowRight' ? 1 : -1, event.shiftKey);
        return;
      }
      if (event.key === ' ' && !target?.closest?.('button')) {
        event.preventDefault();
        this.togglePlayback();
        return;
      }
    }
    if (event.key === 'Meta') {
      this.metaHeld.set(true);
      this.metaChord = false;
    } else if (event.metaKey) {
      // Found live on the Mac: Cmd+V/X/C/Z/A are editing shortcuts, but
      // holding Cmd for them counted as the navigate peek -- paste and cut
      // did nothing, and the menus vanished. Any key pressed together with
      // Cmd ends the peek until Cmd is released.
      this.metaChord = true;
      this.metaHeld.set(false);
    }
  }

  /** Cmd is down, but as part of a shortcut, not as the navigate peek. */
  private metaChord = false;

  @HostListener('document:keyup', ['$event'])
  protected onKeyup(event: KeyboardEvent): void {
    if (event.key === 'Meta') {
      this.metaHeld.set(false);
      this.metaChord = false;
    }
  }

  // Cmd released while the window itself lost focus (alt-tab etc.) never
  // fires keyup -- without this, the temporary navigate peek could get
  // stuck on.
  @HostListener('window:blur')
  protected onWindowBlur(): void {
    this.metaHeld.set(false);
    this.metaChord = false;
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
  private onGlobalPointerMove(event: PointerEvent, zone: NgZone): void {
    if (!event.metaKey) {
      this.metaChord = false;
    }
    const held = event.metaKey && !this.metaChord;
    if (held !== this.metaHeld()) {
      zone.run(() => this.metaHeld.set(held));
    }
  }

  protected adjustZoom(delta: number): void {
    this.zoom.set(this.clampZoom(this.zoom() + delta));
    this.viewMode.set(this.spread() ? 'spread' : null);
  }

  protected zoomPercent(): number {
    return Math.round(this.zoom() * 100);
  }

  private clampZoom(value: number): number {
    return Math.round(Math.min(3, Math.max(0.5, value)) * 100) / 100;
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
    const pages = this.spread() ? 2 : 1;
    this.zoom.set(this.clampZoom(available / (pages * this.pageGeometry().width + (pages - 1) * this.spreadGap)));
  }

  protected fitPage(): void {
    const scrollEl = this.pageScroll()?.nativeElement;
    if (!scrollEl) {
      return;
    }
    const pages = this.spread() ? 2 : 1;
    const widthRatio = (scrollEl.clientWidth - 32) / (pages * this.pageGeometry().width + (pages - 1) * this.spreadGap);
    const heightRatio = (scrollEl.clientHeight - 32) / this.pageGeometry().height;
    this.zoom.set(this.clampZoom(Math.min(widthRatio, heightRatio)));
  }

  // ---- Gliederung (Bauprompt sections 4 and 8): headings are paragraphs
  // with an outline level (from their style H1..H4, or set directly);
  // the server builds the sections from them. The table of contents, the
  // roll and the page all show that one outline. ----

  protected readonly sections = computed<HierarchySection[]>(() => this.sequence()?.current_revision?.hierarchy ?? []);

  /** The section the caret's paragraph is in (the deepest one) -- with no
   * caret, the one at the playhead. Its heading's tag id. */
  protected readonly activeSectionTagId = computed<string | null>(() => {
    const sections = this.sections();
    if (!sections.length) {
      return null;
    }
    const para = this.paragraphTag();
    if (para) {
      return this.sectionTagIdAt(para);
    }
    const pos = this.positionMs();
    let found: string | null = null;
    for (const s of sections) {
      if (s.start <= pos && pos < s.end) {
        found = s.tag_id;
      }
    }
    return found;
  });

  /** The deepest section a paragraph belongs to: the last heading at or
   * before it in paragraph order (sections come in reading order). */
  private sectionTagIdAt(tag: StructureTag): string | null {
    const byId = new Map((this.sequence()?.current_revision?.tags ?? []).map((t) => [t.id, t]));
    let found: string | null = null;
    for (const s of this.sections()) {
      const h = byId.get(s.tag_id);
      if (h && (h.at < tag.at || (h.at === tag.at && h.ordinal <= tag.ordinal))) {
        found = s.tag_id;
      }
    }
    return found;
  }

  private activeSectionTag(): StructureTag | null {
    const id = this.activeSectionTagId();
    return (id && this.sequence()?.current_revision?.tags.find((t) => t.id === id)) || null;
  }

  private sectionOf(tag: StructureTag): HierarchySection | undefined {
    return this.sections().find((s) => s.tag_id === tag.id);
  }

  /** The paragraph style that makes a heading of this level (H1..H4). */
  private headingStyleFor(level: number): ParagraphStyle | undefined {
    const styles = this.paragraphStyles();
    return styles.find((s) => s.name === `H${level}` && s.attributes.outlineLevel === level)
      ?? styles.find((s) => s.attributes.outlineLevel === level);
  }

  /** Makes a paragraph a heading of `level` (0: body text) -- with the
   * matching heading style when there is one (it brings the look along,
   * as Strg+Alt+1 does in Word), else as direct formatting. */
  protected setOutlineLevel(tag: StructureTag, level: number): Promise<void> {
    const style = level > 0 ? this.headingStyleFor(level) : this.paragraphStyles().find((s) => s.name === 'Text' && !s.attributes.outlineLevel);
    const changes = level > 0 && !style
      ? { style: { outlineLevel: level } }
      : { style_id: style?.id ?? null, char_style_id: null, style: { outlineLevel: null } as unknown as TextStyleAttributes };
    return this.undoable(level > 0 ? `Überschrift ${level}` : 'Textkörper', async () => {
      try {
        const updated = await this.withLatestRevision((id, rev) => this.sequencesService.updateTag(id, rev, this.fresh(tag).id, changes));
        this.sequence.set(updated);
        this.refreshContext(updated);
      } catch {
        this.error.set('Gliederungsebene konnte nicht gesetzt werden.');
      }
    });
  }

  /** Ebene höher/tiefer (Alt+Shift+←/→). Body text promoted becomes a
   * heading one level below the section it is in. */
  protected shiftOutline(tag: StructureTag, delta: -1 | 1): Promise<void> {
    const current = this.sectionOf(tag)?.level ?? null;
    let next: number;
    if (current === null) {
      if (delta > 0) {
        return Promise.resolve();
      }
      const enclosing = this.sectionTagIdAt(tag);
      const level = enclosing ? (this.sections().find((s) => s.tag_id === enclosing)?.level ?? 0) : 0;
      next = Math.min(9, level + 1);
    } else {
      next = Math.min(9, Math.max(1, current + delta));
    }
    return next === current ? Promise.resolve() : this.setOutlineLevel(tag, next);
  }

  /** Verschiebt die Grenze: the section's heading moves to the start of
   * the clip before it (earlier, that clip joins the section) or of its
   * second clip (later, its first clip goes to what comes before) --
   * never past a neighbouring paragraph. */
  protected async moveSectionBoundary(tag: StructureTag, direction: -1 | 1): Promise<void> {
    const current = this.fresh(tag);
    const paragraphs = this.sortedTags().filter((t) => t.level === HEADING_LEVEL);
    const index = paragraphs.findIndex((t) => this.tagKey(t) === this.tagKey(current));
    const prev = paragraphs[index - 1];
    const next = paragraphs[index + 1];
    const starts = this.omTiles().map((t) => t.startMs);
    let at: number | undefined;
    if (direction < 0) {
      at = starts.filter((ms) => ms < current.at).pop();
      if (at === undefined || (prev && at < prev.at)) {
        this.error.set('Die Grenze kann nicht früher liegen -- davor beginnt schon der vorige Absatz.');
        return;
      }
    } else {
      at = starts.find((ms) => ms > current.at);
      const limit = next ? next.at : (this.sequence()?.current_revision?.length ?? 0);
      if (at === undefined || at >= limit) {
        this.error.set('Die Grenze kann nicht später liegen -- danach beginnt schon der nächste Absatz.');
        return;
      }
    }
    const target = at;
    // after whatever already sits at the new place (text before that clip
    // stays with the paragraph before)
    const ordinal = Math.max(-1, ...this.sortedTags().filter((t) => t.at === target && this.tagKey(t) !== this.tagKey(current)).map((t) => t.ordinal)) + 1;
    this.error.set(null);
    await this.undoable('Grenze verschieben', () =>
      this.structuralEdit({ key: `${target}:${ordinal}:${HEADING_LEVEL}` }, (id, rev) =>
        this.sequencesService.updateTag(id, rev, this.fresh(current).id, { at: target, ordinal }),
      ),
    );
    this.seekTo(target);
  }

  /** A section chosen in the table of contents: its heading on the page
   * (caret at its start, scrolled into view) and its start in the player. */
  protected openSection(section: HierarchySection): void {
    const tag = this.sequence()?.current_revision?.tags.find((t) => t.id === section.tag_id);
    const root = this.flowRoot()?.nativeElement;
    this.seekTo(section.start);
    const el = tag && root ? root.querySelector<HTMLElement>(`[data-key="${this.tagKey(tag)}"]`) : null;
    if (root && el) {
      root.focus({ preventScroll: true });
      this.placeCaretAtStop(el, 1);
      this.showOnPage(el);
    }
  }

  /** A point on the roll: the player goes there, the page shows its clip. */
  protected seekFromRoll(ms: number): void {
    this.seekTo(ms);
    const tile = this.omTiles().find((t) => t.startMs <= ms && ms < t.endMs);
    const el = tile ? this.flowRoot()?.nativeElement.querySelector<HTMLElement>(`[data-clip-key="${tile.key}"]`) : null;
    if (el) {
      this.showOnPage(el.querySelector<HTMLElement>('.clip-part') ?? el);
    }
  }

  /** Scrolls the page area (never the window around it) so that `el` is
   * in its middle; in the book view its row gets the real page first.
   * Found live: scrollIntoView also scrolled the window, so the roll
   * slipped away under the pointer and the next click missed. */
  private showOnPage(el: HTMLElement): void {
    const scroller = this.pageScroll()?.nativeElement;
    if (!scroller) {
      return;
    }
    const frame = this.pageFrame();
    if (this.spread() && frame) {
      const row = Math.floor((this.columnOf(el.getBoundingClientRect(), frame) + 1) / 2);
      if (row >= 0 && row < this.bookRows()) {
        this.setBookRow(row);
      }
    }
    const factor = this.pageRectFactor();
    const rect = el.getBoundingClientRect();
    const view = scroller.getBoundingClientRect();
    scroller.scrollTop += ((rect.top + rect.bottom) / 2) * factor - (view.top + view.bottom) / 2;
  }

  /** A click on the empty page below the text puts the caret at the very
   * end, as in any word processor -- found live: nothing happened there,
   * so nothing could be added after the last clip. */
  protected onPageClick(event: MouseEvent): void {
    const root = this.flowRoot()?.nativeElement;
    const target = event.target as Element;
    if (!root || target.closest('.flow-paragraph') || !document.getSelection()?.isCollapsed) {
      return;
    }
    const stops = this.caretStops(root);
    const last = stops[stops.length - 1];
    const rects = last?.getClientRects();
    const end = rects?.[rects.length - 1];
    if (!end) {
      return;
    }
    const frame = this.pageFrame();
    const factor = this.pageRectFactor();
    const click = new DOMRect(event.clientX / factor, event.clientY / factor, 0, 0);
    const pagesOn = this.columnOf(click, frame) - this.columnOf(end, frame);
    if (pagesOn > 0 || (pagesOn === 0 && click.top > end.bottom)) {
      root.focus({ preventScroll: true });
      this.placeCaretAtStop(last, -1);
    }
  }

  /** The Absatz panel's Gliederungsebene: a direct paragraph attribute;
   * the style's own level needs no override. */
  protected activeOutlineLevel(): number {
    const tag = this.activeTextTag();
    const level = tag ? this.effectiveStyle(tag).outlineLevel : null;
    return typeof level === 'number' && level >= 1 && level <= 9 ? level : 0;
  }

  protected onOutlineLevelSelect(event: Event): void {
    const level = Number((event.target as HTMLSelectElement).value);
    const tag = this.activeTextTag();
    if (!tag || !Number.isFinite(level)) {
      return;
    }
    const styleLevel = this.paragraphStyles().find((s) => s.id === tag.style_id)?.attributes.outlineLevel ?? 0;
    void this.setLocalStyle({ outlineLevel: level === (styleLevel || 0) ? null : level } as TextStyleAttributes);
  }

  protected readonly outlineLevelChoices = [1, 2, 3, 4, 5, 6];

  protected levelName(level: number): string {
    return this.sequence()?.hierarchy_profile?.[String(level)] ?? '';
  }

  // ---- Seitenumbruch: a paragraph attribute (Ctrl/Cmd+Enter, or the
  // Absatz panel) -- the paragraph starts on a new page. ----

  protected pageBreakBefore(para: FlowParagraph): boolean {
    return !!para.headingTag && !!this.effectiveStyle(para.headingTag).pageBreakBefore;
  }

  protected activePageBreak(): boolean {
    const tag = this.activeTextTag();
    return !!tag && !!this.effectiveStyle(tag).pageBreakBefore;
  }

  protected togglePageBreak(): void {
    void this.setLocalStyle({ pageBreakBefore: this.activePageBreak() ? null : true } as TextStyleAttributes);
  }

  // ---- formatting: a style assignment plus a local override merged on
  // top of it (see effectiveTextStyle) -- every control below writes just
  // one of the two, never replaces the whole style object. ----

  /** Every paragraph-format control targets the paragraph the caret is
   * in -- in its text, a gap, text between clips, its end -- or the one
   * holding the selected clips. */
  private activeTextTag(): StructureTag | null {
    return this.paragraphTag();
  }

  /** What the text (character) controls format: the texts a selection
   * covers -- also when clips are selected with them (found live: "wenn
   * etwas markiert ist, wo ein Textzeichen drin ist, müssen sich auch die
   * Textattribute ändern können") -- else, with nothing selected, the
   * text of the paragraph with the caret. */
  protected readonly textTargets = computed<StructureTag[]>(() => {
    const keys = this.textSelection();
    if (keys.length) {
      return keys.map((k) => this.tagByKey(k)).filter((t): t is StructureTag => !!t);
    }
    if (this.clipSelection().length) {
      return [];
    }
    const tag = this.paragraphTag();
    return tag ? [tag] : [];
  });

  /** The text whose values the text controls show. */
  private textTag(): StructureTag | null {
    return this.textTargets()[0] ?? null;
  }

  /** Re-points the caret context at the current revision's tags after a
   * formatting edit forked it (ids change; position+ordinal+level don't). */
  private refreshContext(updated: Sequence): void {
    const ctx = this.caretContext();
    const tags = updated.current_revision?.tags ?? [];
    const match = (t: StructureTag) => tags.find((x) => this.tagKey(x) === this.tagKey(t));
    if (ctx?.kind === 'title' || ctx?.kind === 'cut') {
      const tag = match(ctx.tag);
      if (tag) {
        this.caretContext.set({ ...ctx, tag });
      }
    } else if (ctx?.kind === 'end' && ctx.next) {
      this.caretContext.set({ ...ctx, next: match(ctx.next) ?? null });
    }
  }

  protected activeAlign(): 'left' | 'center' | 'right' | 'justify' {
    const tag = this.activeTextTag();
    return (tag && this.effectiveStyle(tag).align) || 'left';
  }

  /** "Satz": left, centred, right, justified -- a property of the whole
   * paragraph block, whatever it holds (clips, text, both). */
  protected paraAlign(para: FlowParagraph): string {
    return (para.headingTag && this.effectiveStyle(para.headingTag).align) || 'left';
  }

  protected activeStyleId(): string | null {
    return this.activeTextTag()?.style_id ?? null;
  }

  protected activeAttr(key: 'bold' | 'italic' | 'underline' | 'strikethrough'): boolean {
    return !!this.textValues()[key];
  }

  protected activeSize(): number {
    return this.textValues().size ?? 16;
  }

  protected activeIndent(): number {
    return this.activeTextTag() ? (this.effectiveStyle(this.activeTextTag()!).indent ?? 0) : 0;
  }

  protected activeLineSpacing(): number {
    return this.activeTextTag()
      ? (this.effectiveStyle(this.activeTextTag()!).lineSpacing ?? DEFAULT_LINE_SPACING_PT)
      : DEFAULT_LINE_SPACING_PT;
  }

  /** Letter spacing of the paragraph's text, in percent (100 = normal). */
  protected activeLetterSpacing(): number {
    return this.textValues().letterSpacing ?? 100;
  }

  /** Word spacing in percent -- of the selected clips (the gap before each
   * clip) or of the paragraph's text. */
  protected activeWordSpacing(): number {
    if (this.charTarget() === 'clips') {
      return this.clipEffectiveStyle().wordSpacing ?? 100;
    }
    return this.textValues().wordSpacing ?? 100;
  }

  /** CSS letter-/word-spacing for a percentage (null = normal). */
  protected spacingEm(percent: number | undefined): number | null {
    return percent === undefined || percent === 100 ? null : ((percent - 100) / 100) * SPACING_EM_PER_100_PERCENT;
  }

  protected activeFont(): string {
    return this.textValues().font || '';
  }

  protected onFontChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    void this.setTextStyle({ font: value || null } as unknown as TextStyleAttributes);
  }

  protected activeColor(): string {
    return this.textValues().color ?? this.colorPalette[0];
  }

  protected activeHighlightColor(): string {
    const value = this.textValues().highlightColor ?? '';
    return value === 'transparent' ? '' : value;
  }

  /** The last non-collapsed selection in the flow -- found live: typing a
   * size into a side-panel field moves the focus (and in some browsers
   * the document selection) out of the text before the value is applied. */
  private lastFlowRange: Range | null = null;

  /** The selection in the flow: the live one, else (focus in the side
   * panel) the last one, while the panel still shows it as selected. */
  private flowSelectionRange(): Range | null {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    if (!root) {
      return null;
    }
    if (sel && sel.rangeCount && !sel.isCollapsed && root.contains(sel.getRangeAt(0).commonAncestorContainer)) {
      return sel.getRangeAt(0);
    }
    const last = this.lastFlowRange;
    return this.textSelection().length && last && root.contains(last.startContainer) && root.contains(last.endContainer) ? last : null;
  }

  /** Where the selection lies in each text it covers: [start, end) by
   * tag key, read from the DOM. */
  private selectionTextRanges(): Map<string, { start: number; end: number }> {
    const ranges = new Map<string, { start: number; end: number }>();
    const root = this.flowRoot()?.nativeElement;
    const range = this.flowSelectionRange();
    if (!root || !range) {
      return ranges;
    }
    for (const key of this.textSelection()) {
      const el = root.querySelector<HTMLElement>(`[data-key="${key}"]`);
      if (!el) {
        continue;
      }
      const length = (el.textContent ?? '').length;
      const start = el.contains(range.startContainer) ? this.textOffset(el, range.startContainer, range.startOffset) : 0;
      const end = el.contains(range.endContainer) ? this.textOffset(el, range.endContainer, range.endOffset) : length;
      ranges.set(key, { start, end });
    }
    return ranges;
  }

  /** A selection's ends as text positions where they sit in a title (its
   * DOM gets rebuilt by a formatting change), else as DOM points. */
  private saveSelection(): (() => void) | null {
    const sel = document.getSelection();
    const root = this.flowRoot()?.nativeElement;
    const range = this.flowSelectionRange();
    if (!sel || !root || !range) {
      return null;
    }
    const point = (node: Node, offset: number) => {
      const el = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>('.flow-title[data-key], .flow-cut[data-key]');
      return el ? { key: el.dataset['key']!, offset: this.textOffset(el, node, offset) } : { node, offset };
    };
    const a = point(range.startContainer, range.startOffset);
    const b = point(range.endContainer, range.endOffset);
    return () => {
      const resolve = (p: typeof a): { node: Node; offset: number } | null => {
        if ('key' in p) {
          const el = root.querySelector<HTMLElement>(`[data-key="${p.key}"]`);
          return el ? this.textPoint(el, p.offset) : null;
        }
        return root.contains(p.node) ? p : null;
      };
      const start = resolve(a);
      const end = resolve(b);
      if (!start || !end) {
        return;
      }
      const r = document.createRange();
      r.setStart(start.node, start.offset);
      r.setEnd(end.node, end.offset);
      sel.removeAllRanges();
      sel.addRange(r);
    };
  }

  /** A character (text) value: with a selection, for exactly the selected
   * characters (found live: "alles was markiert ist, wird mit der
   * entsprechenden Formatierung formatiert") -- a whole text selected
   * takes it on the text itself; without one, for the text of the
   * paragraph with the caret. */
  private async setTextStyle(patch: TextStyleAttributes): Promise<void> {
    return this.undoable('Zeichenformat', () => this.setTextStyleImpl(patch));
  }

  private async setTextStyleImpl(patch: TextStyleAttributes): Promise<void> {
    const targets = this.textTargets();
    if (!targets.length) {
      return;
    }
    const ranges = this.selectionTextRanges();
    const restore = this.saveSelection();
    await this.flushPendingTitleSync();
    // a value taken away inside a selection is "none" there, not "the
    // paragraph's": highlight off stays off
    const runPatch = { ...patch } as Record<string, unknown>;
    if ('highlightColor' in runPatch && !runPatch['highlightColor']) {
      runPatch['highlightColor'] = 'transparent';
    }
    this.error.set(null);
    try {
      for (const target of targets) {
        const key = this.tagKey(target);
        const updated = await this.withLatestRevision((id, rev) => {
          const tag = this.tagByKey(key);
          if (!tag) {
            throw new Error('gone');
          }
          const text = tag.title;
          const runs = tag.runs ?? [];
          const part = ranges.get(key);
          if (part && part.end > part.start && (part.start > 0 || part.end < text.length)) {
            return this.sequencesService.updateTag(id, rev, tag.id, {
              runs: applyRunPatch(runs, part.start, part.end, runPatch as TextStyleAttributes, text.length),
            });
          }
          const cleared = clearRunKeys(runs, Object.keys(patch), text.length);
          return this.sequencesService.updateTag(id, rev, tag.id, {
            style: patch,
            ...(runsEqual(cleared, runs) ? {} : { runs: cleared }),
          });
        });
        this.sequence.set(updated);
        this.refreshContext(updated);
      }
    } catch {
      this.error.set('Formatieren fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
    if (restore) {
      afterNextRender(() => restore(), { injector: this.injector });
    }
  }

  /** What the text controls show: the look at the selection's start (its
   * text's formatting plus the formatted part there), else the paragraph
   * text's. */
  private textValues(): TextStyleAttributes {
    const tag = this.textTag();
    if (!tag) {
      return {};
    }
    const base = this.textLook(tag);
    const start = this.textSelectionStart();
    if (start && start.key === this.tagKey(tag)) {
      return { ...base, ...styleAt(this.displayRuns(tag), start.offset, this.displayTitle(tag).length) };
    }
    return base;
  }

  /** Paragraph values (alignment, indent, spacing): for every paragraph
   * a selection touches, as in a word processor; else the one with the
   * caret. */
  private async setLocalStyle(patch: TextStyleAttributes): Promise<void> {
    return this.undoable('Absatzformat', () => this.setLocalStyleImpl(patch));
  }

  private async setLocalStyleImpl(patch: TextStyleAttributes): Promise<void> {
    const selected = this.paragraphSelection();
    const active = this.activeTextTag();
    const keys = selected.length ? selected : active ? [this.tagKey(active)] : [];
    if (!keys.length) {
      return;
    }
    const restore = this.saveSelection();
    await this.flushPendingTitleSync();
    const sequence = this.sequence();
    if (!sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      for (const key of keys) {
        const updated = await this.withLatestRevision((id, rev) => {
          const tag = this.tagByKey(key);
          if (!tag) {
            throw new Error('gone');
          }
          return this.sequencesService.updateTag(id, rev, tag.id, { style: patch });
        });
        this.sequence.set(updated);
        this.refreshContext(updated);
      }
      if (restore) {
        afterNextRender(() => restore(), { injector: this.injector });
      }
    } catch {
      this.error.set('Formatieren fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  protected toggleBold(): void {
    if (this.textTag()) {
      void this.setTextStyle({ bold: !this.textValues().bold });
    }
  }

  protected toggleItalic(): void {
    if (this.textTag()) {
      void this.setTextStyle({ italic: !this.textValues().italic });
    }
  }

  protected toggleUnderline(): void {
    if (this.textTag()) {
      void this.setTextStyle({ underline: !this.textValues().underline });
    }
  }

  protected toggleStrikethrough(): void {
    if (this.textTag()) {
      void this.setTextStyle({ strikethrough: !this.textValues().strikethrough });
    }
  }

  protected onHighlightColorInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    void this.setTextStyle({ highlightColor: value || null } as unknown as TextStyleAttributes);
  }

  protected clearHighlightColor(): void {
    void this.setTextStyle({ highlightColor: null } as unknown as TextStyleAttributes);
  }

  protected setAlign(align: 'left' | 'center' | 'right' | 'justify'): void {
    void this.setLocalStyle({ align });
  }

  protected adjustSize(delta: number): void {
    this.setTextSize(this.activeSize() + delta);
  }

  private setTextSize(size: number): void {
    void this.setTextStyle({ size: Math.round(Math.min(144, Math.max(6, size))) });
  }

  /** The text size typed into the field (Enter or leaving it). */
  protected onTextSizeInput(event: Event): void {
    const input = event.target as HTMLInputElement;
    const value = Number(input.value.replace(',', '.'));
    if (!input.value.trim() || !Number.isFinite(value)) {
      input.value = String(this.activeSize());
      return;
    }
    this.setTextSize(value);
  }

  protected adjustIndent(delta: number): void {
    void this.setLocalStyle({ indent: Math.min(160, Math.max(0, this.activeIndent() + delta)) });
  }

  /** Every paragraph implies its layout -- found live: "jeder Absatz
   * impliziert eine bestimmte Formatierung im Layout (Zeilenumbruch,
   * Platz davor, Platz danach, Einrückung)". Space before/after in pt,
   * from the paragraph's own style (an empty line keeps it too). */
  protected paraSpaceBefore(para: FlowParagraph): number {
    return para.headingTag ? (this.effectiveStyle(para.headingTag).spaceBefore ?? 0) : 0;
  }

  protected paraSpaceAfter(para: FlowParagraph): number {
    return para.headingTag ? (this.effectiveStyle(para.headingTag).spaceAfter ?? DEFAULT_SPACE_AFTER_PT) : DEFAULT_SPACE_AFTER_PT;
  }

  protected activeSpace(key: 'spaceBefore' | 'spaceAfter'): number {
    const tag = this.activeTextTag();
    const fallback = key === 'spaceAfter' ? DEFAULT_SPACE_AFTER_PT : 0;
    return tag ? (this.effectiveStyle(tag)[key] ?? fallback) : fallback;
  }

  protected adjustSpace(key: 'spaceBefore' | 'spaceAfter', delta: number): void {
    void this.setLocalStyle({ [key]: Math.min(72, Math.max(0, this.activeSpace(key) + delta)) });
  }

  protected adjustLineSpacing(delta: number): void {
    const next = Math.round(Math.min(40, Math.max(0, this.activeLineSpacing() + delta)));
    void this.setLocalStyle({ lineSpacing: next });
  }

  protected adjustLetterSpacing(delta: number): void {
    void this.setTextStyle({ letterSpacing: Math.min(300, Math.max(50, this.activeLetterSpacing() + delta)) });
  }

  protected adjustWordSpacing(delta: number): void {
    const next = Math.min(400, Math.max(0, this.activeWordSpacing() + delta));
    // both, when clips and text are selected together
    void (async () => {
      if (this.clipSelection().length) {
        await this.setLocalClipProperty({ wordSpacing: next });
      }
      if (this.textTargets().length) {
        await this.setTextStyle({ wordSpacing: next });
      }
    })();
  }

  protected onColorInput(event: Event): void {
    void this.setTextStyle({ color: (event.target as HTMLInputElement).value });
  }

  // ---- Styles: something stored that is called up and applied to a
  // whole paragraph -- its text, its clips, the paragraph itself. Not the
  // same as formatting (found live: "die vordefinierten Styles sind dafür,
  // dass man etwas schon Gespeichertes abrufen kann, das dann am gesamten
  // Absatz angewandt wird"). A style is a paragraph style; its text and
  // clip values live in the character style linked to it. ----

  protected onStyleSelectChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    void this.applyStyleToParagraph(value === '' ? null : value);
  }

  /** The tiles of the paragraph a tag starts. */
  private paragraphTiles(tag: StructureTag): OmTile[] {
    const key = this.tagKey(tag);
    return this.omTiles().filter((t) => {
      const owner = this.tileParagraphTag().get(t.key);
      return owner && this.tagKey(owner) === key;
    });
  }

  /** Applies a style to the paragraph with the caret: the paragraph takes
   * the style, and its own direct formatting -- of the paragraph, of its
   * text and of its clips -- goes, so it looks exactly like the style. */
  protected async applyStyleToParagraph(styleId: string | null): Promise<void> {
    return this.undoable('Style anwenden', () => this.applyStyleToParagraphImpl(styleId));
  }

  private async applyStyleToParagraphImpl(styleId: string | null): Promise<void> {
    const tag = this.activeTextTag();
    const sequence = this.sequence();
    if (!tag || !sequence?.current_revision_id) {
      return;
    }
    this.error.set(null);
    try {
      const tiles = this.paragraphTiles(tag);
      if (tiles.length) {
        const start = Math.min(...tiles.map((t) => t.startMs));
        const end = Math.max(...tiles.map((t) => t.endMs));
        let partial = false;
        for (const f of sequence.features.filter((x) => x.type === 'clip_style')) {
          const fEnd = f.end ?? Number.MAX_SAFE_INTEGER;
          if (f.start >= start && fEnd <= end) {
            await this.sequencesService.deleteFeature(sequence.id, f.id);
          } else if (f.start < end && fEnd > start) {
            partial = true;
          }
        }
        // a formatting run reaching into the paragraph from outside: an
        // empty, more specific one over the paragraph lets the style show
        if (partial) {
          await this.sequencesService.createFeature(sequence.id, 'clip_style', start, end, {});
        }
      }
      const updated = await this.withLatestRevision((id, rev) => {
        const current = this.fresh(tag);
        return this.sequencesService.updateTag(id, rev, current.id, {
          style_id: styleId,
          char_style_id: null,
          style: this.clearKeys(current.style, [...PARAGRAPH_KEYS, ...TEXT_CHARACTER_KEYS]),
          runs: [],
        });
      });
      this.sequence.set(updated);
      await this.refreshSequence();
      this.refreshContext(this.sequence()!);
      if (styleId) {
        this.editorStyleId.set(styleId);
      }
    } catch {
      this.error.set('Style anwenden fehlgeschlagen -- evtl. hat sich die Sequenz zwischenzeitlich geändert.');
    }
  }

  /** Whether the paragraph with the caret differs from its style (direct
   * formatting on it, its text or its clips). */
  protected paragraphHasOwnFormatting(): boolean {
    const tag = this.activeTextTag();
    if (!tag) {
      return false;
    }
    if (tag.char_style_id || (tag.runs ?? []).length || Object.values(tag.style ?? {}).some((v) => v !== null && v !== undefined)) {
      return true;
    }
    return this.paragraphTiles(tag).some((t) => {
      const f = this.featureForTile(t);
      return !!f && (!!f.style_id || Object.values(f.properties).some((v) => v !== null && v !== undefined));
    });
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

  /** What the selected clips look like now: their own feature, else the
   * formatting they inherit from a broader one (as rendered). */
  protected clipEffectiveStyle(): ClipStyleAttributes {
    const first = this.clipSelection()[0];
    if (!first) {
      return {};
    }
    const own = this.activeFeature();
    const base = this.clipStyleForTile(first);
    return own ? { ...base, ...effectiveClipStyle(own, this.allStyles()) } : base;
  }

  /** The sizes of all selected clips (distinct, ascending). */
  private selectedClipSizes(): number[] {
    return [...new Set(this.clipSelection().map((t) => this.sizeForTile(t)))].sort((a, b) => a - b);
  }

  /** Selected clips of different sizes: the size field shows the
   * largest, greyed -- like a text editor showing a mixed font size. */
  protected clipSizeMixed(): boolean {
    return this.selectedClipSizes().length > 1;
  }

  protected activeClipSize(): number {
    const sizes = this.selectedClipSizes();
    return sizes.length ? sizes[sizes.length - 1] : (this.clipEffectiveStyle().clipSize ?? (this.clipSelection()[0] ? this.tileKind(this.clipSelection()[0]) : this.kind()).clip_size);
  }

  protected activeClipView(): ClipView {
    return this.clipEffectiveStyle().clipView ?? 'om';
  }

  private setLocalClipProperty(patch: ClipStyleAttributes): Promise<void> {
    return this.applyToSelectedClips({ properties: patch });
  }

  /** Formats every selected clip. The selection's own feature (its exact
   * range) is created or updated -- but a clip with a narrower feature of
   * its own would keep that (the most specific wins, featureForTile):
   * found live, changing the size of several clips left some of them
   * as they were. Those narrower features get the change too; one that
   * reaches outside the selection is left alone and the clip gets its
   * own, single-clip feature instead. */
  private async applyToSelectedClips(change: { properties?: ClipStyleAttributes; style_id?: string | null }): Promise<void> {
    return this.undoable('Clipformat', () => this.applyToSelectedClipsImpl(change));
  }

  private async applyToSelectedClipsImpl(change: { properties?: ClipStyleAttributes; style_id?: string | null }): Promise<void> {
    const range = this.clipRange();
    const sequence = this.sequence();
    const tiles = [...this.clipSelection()];
    if (!range || !sequence || !tiles.length) {
      return;
    }
    this.error.set(null);
    try {
      const existing = this.activeFeature();
      let own: Feature;
      if (existing) {
        own = await this.sequencesService.updateFeature(sequence.id, existing.id, change);
      } else {
        // starts from what the clips inherit, so only the change differs
        const inherited = this.featureForTile(tiles[0]);
        own = await this.sequencesService.createFeature(
          sequence.id, 'clip_style', range.start, range.end,
          { ...(inherited?.properties ?? {}), ...(change.properties ?? {}) },
          change.style_id !== undefined ? change.style_id : (inherited?.style_id ?? null),
        );
      }
      await this.refreshSequence();
      const narrower = new Map<string, Feature>();
      const single: { tile: OmTile; from: Feature }[] = [];
      for (const tile of tiles) {
        const winner = this.featureForTile(tile);
        if (!winner || winner.id === own.id) {
          continue;
        }
        if (winner.start >= range.start && winner.end !== null && winner.end <= range.end) {
          narrower.set(winner.id, winner);
        } else {
          single.push({ tile, from: winner });
        }
      }
      for (const f of narrower.values()) {
        await this.sequencesService.updateFeature(sequence.id, f.id, change);
      }
      for (const { tile, from } of single) {
        await this.sequencesService.createFeature(
          sequence.id, 'clip_style', tile.startMs, tile.endMs,
          { ...from.properties, ...(change.properties ?? {}) },
          change.style_id !== undefined ? change.style_id : from.style_id,
        );
      }
      if (narrower.size || single.length) {
        await this.refreshSequence();
      }
    } catch {
      this.error.set('Clip formatieren fehlgeschlagen.');
    }
  }

  protected adjustClipSize(delta: number): void {
    void this.setClipSize(this.activeClipSize() + delta);
  }

  private setClipSize(size: number): Promise<void> {
    return this.setLocalClipProperty({ clipSize: Math.round(Math.min(144, Math.max(6, size))) });
  }

  /** A size typed into the field (Enter or leaving it). */
  protected onClipSizeInput(event: Event): void {
    const input = event.target as HTMLInputElement;
    const value = Number(input.value.replace(',', '.'));
    if (!input.value.trim() || !Number.isFinite(value)) {
      input.value = String(this.activeClipSize());
      return;
    }
    if (Math.round(value) !== this.activeClipSize() || this.clipSizeMixed()) {
      void this.setClipSize(value);
    }
  }

  /** What the selected clips (or the clip at the caret) are set to. */
  protected chosenOption(attribute: { id: string; options: [string, string][] }): string {
    return this.clipEffectiveStyle().variant?.[attribute.id] ?? attribute.options[0][0];
  }

  protected onAttributeChange(attribute: { id: string }, event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    void this.setLocalClipProperty({ variant: { ...(this.clipEffectiveStyle().variant ?? {}), [attribute.id]: value } });
  }

  protected onClipViewChange(event: Event): void {
    void this.setLocalClipProperty({ clipView: (event.target as HTMLSelectElement).value as ClipView });
  }


  // ---- Zeichen: direct formatting of the selected clips, or of the
  // text of the paragraph the caret is in. ----

  /** What the character controls format: the selected clips, else the
   * text of the paragraph the caret is in. */
  protected readonly charTarget = computed<'clips' | 'text' | null>(() =>
    this.clipSelection().length ? 'clips' : this.textTargets().length ? 'text' : null,
  );

  protected charTargetLabel(): string {
    const clips = this.clipSelection().length;
    const texts = this.textSelection().length;
    const parts = [
      ...(clips ? [`${clips} Clip(s)`] : []),
      ...(texts ? [`${texts} Text(e)`] : []),
    ];
    return parts.length ? parts.join(' + ') : 'Text';
  }










  /** An override patch that clears the given keys (only those present). */
  private clearKeys<T extends object>(override: T, keys: string[]): T {
    return Object.fromEntries(Object.keys(override).filter((k) => keys.includes(k)).map((k) => [k, null])) as T;
  }

  /** The clip formatting that applies to a clip: of all features covering
   * it, the most specific (shortest range; the newest on a tie) -- so
   * formatting one clip inside an already formatted run works. */
  /** How a clip looks: its paragraph style's clip values (from the
   * linked character style), then its own direct formatting on top. */
  private clipStyleForTile(tile: OmTile): ClipStyleAttributes {
    const tag = this.tileParagraphTag().get(tile.key);
    const linkedId = tag ? charStyleIdOf(tag, this.allStyles()) : null;
    const linked = linkedId ? this.allStyles().find((st) => st.id === linkedId)?.attributes : undefined;
    return { ...pickAttributes(linked ?? {}, CLIP_CHARACTER_KEYS), ...effectiveClipStyle(this.featureForTile(tile), this.allStyles()) };
  }

  private featureForTile(tile: OmTile): Feature | undefined {
    const span = (f: Feature) => (f.end ?? Number.MAX_SAFE_INTEGER) - f.start;
    let best: Feature | undefined;
    for (const f of this.sequence()?.features ?? []) {
      if (f.start <= tile.startMs && (f.end === null || tile.startMs < f.end) && (!best || span(f) <= span(best))) {
        best = f;
      }
    }
    return best;
  }

  /** The clip's rendered height in px -- a direct, pt-like size (see
   * ClipStyleAttributes.size), not a multiplier of some base height, so
   * it binds straight to [style.height.px] rather than a CSS transform. */
  protected sizeForTile(tile: OmTile): number {
    return this.tileLook(tile).size;
  }

  /** Everything the template needs per clip, computed once per change of
   * the document -- found live: read straight from the styles, a clip's
   * size, spacing and line spacing were worked out over 11,000 times per
   * render (once per binding of every keyframe piece), about 20 ms on
   * every keystroke and caret move. */
  private readonly tileLooks = computed(() => {
    const heights = this.pictureHeight();
    const looks = new Map<string, TileLook>();
    for (const tile of this.omTiles()) {
      looks.set(tile.key, this.computeTileLook(tile, heights.get(tile.sourceId) ?? null));
    }
    return looks;
  });

  private tileLook(tile: OmTile): TileLook {
    return this.tileLooks().get(tile.key) ?? this.computeTileLook(tile, this.pictureHeight().get(tile.sourceId) ?? null);
  }

  private computeTileLook(tile: OmTile, height: number | null): TileLook {
    const look = this.clipStyleForTile(tile);
    const size = look.clipSize ?? this.tileKind(tile).clip_size;
    const tag = this.tileParagraphTag().get(tile.key);
    const pt = (tag ? this.effectiveStyle(tag).lineSpacing : undefined) ?? DEFAULT_LINE_SPACING_PT;
    const variant = variantKey(look.variant, this.clipAttributesOf(tile));
    const drawn = variant ? this.variantPictures().get(`${tile.sourceId}:${tile.sourceStart}-${tile.sourceEnd}|${variant}`) : undefined;
    const breaks = drawn ? pictureBreaks(drawn) : tile.breaks;
    const total = breaks[breaks.length - 1] - breaks[0];
    const scale = height ? size / height : 0;
    return {
      size,
      spacing: (CLIP_BASE_GAP_PX * (look.wordSpacing ?? 100)) / 100,
      lineSpacingPx: (pt * PT_TO_PX) / 2,
      width: scale * total,
      pieces: breaks.length > 2 && height !== null ? piecesOf(breaks).map((p) => ({ ...p, x: scale * total * p.from, width: scale * total * (p.to - p.from) })) : [],
      breaks,
      pictureId: !variant ? (isPending(tile) ? null : tile.derivativeId) : (drawn?.id ?? null),
      missingVariant: variant && !drawn && !isPending(tile) ? variant : null,
    };
  }

  /** The clip-to-clip spacing, rendered as this clip's own margin-left --
   * found live to default far too wide (a fixed 14px); 4px is just enough
   * for a text cursor to visibly land in. */
  protected spacingForTile(tile: OmTile): number {
    return this.tileLook(tile).spacing;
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
    return this.tileLook(tile).lineSpacingPx;
  }

  // ---- Format-Editor: a standalone style manager, independent of any
  // current selection, modelled on a real document editor's Styles pane --
  // pick a style first, then see and edit *all* of its attributes (grouped
  // the way a font/paragraph dialog would: character-level vs.
  // paragraph-level), plus New and Duplicate, not just a flat list of
  // every style's name and a couple of fields at once. ----

  protected readonly editorStyleId = signal<string | null>(null);

  protected readonly editorStyles = computed<ParagraphStyle[]>(() => this.paragraphStyles());

  /** The character style holding the edited style's text and clip values. */
  private readonly editorCharStyle = computed<ParagraphStyle | null>(() => {
    const id = this.editorSelectedStyle()?.attributes.charStyleId;
    return (id && this.characterStyles().find((st) => st.id === id)) || null;
  });

  protected readonly editorSelectedStyle = computed<ParagraphStyle | null>(
    () => this.editorStyles().find((s) => s.id === this.editorStyleId()) ?? null,
  );

  protected toggleFormatEditor(): void {
    const next = !this.formatEditorOpen();
    this.formatEditorOpen.set(next);
    if (next) {
      this.editorStyleId.set(this.activeStyleId() ?? this.editorStyleId() ?? this.editorStyles()[0]?.id ?? null);
    }
  }


  protected onEditorStyleSelect(event: Event): void {
    this.editorStyleId.set((event.target as HTMLSelectElement).value || null);
  }

  /** The values of the paragraph with the caret, as a style would hold
   * them: paragraph values, text values, and its clips' values (the
   * first clip's). */
  private currentParagraphValues(): { paragraph: Record<string, unknown>; character: Record<string, unknown> } | null {
    const tag = this.activeTextTag();
    if (!tag) {
      return null;
    }
    const text = this.effectiveStyle(tag);
    const first = this.paragraphTiles(tag)[0];
    const clip = first ? this.clipStyleForTile(first) : {};
    return {
      paragraph: pickAttributes(text, PARAGRAPH_KEYS),
      character: { ...pickAttributes(text, TEXT_CHARACTER_KEYS), ...pickAttributes(clip, ['clipView', 'clipSize']) },
    };
  }

  /** "+ Neu": a new style from the paragraph with the caret (blank when
   * there is none), applied to it right away. */
  protected async createStyleInEditor(): Promise<void> {
    const sequence = this.sequence();
    if (!sequence) {
      return;
    }
    const values = this.currentParagraphValues();
    const taken = new Set(this.paragraphStyles().map((st) => st.name));
    let name = 'Neuer Style';
    for (let n = 2; taken.has(name); n++) {
      name = `Neuer Style ${n}`;
    }
    this.error.set(null);
    try {
      const char = await this.sequencesService.createStyle(sequence.id, 'character', name, values?.character ?? {});
      const style = await this.sequencesService.createStyle(sequence.id, 'paragraph', name, {
        ...(values?.paragraph ?? {}),
        charStyleId: char.id,
      });
      await this.refreshSequence();
      this.editorStyleId.set(style.id);
      if (values) {
        await this.applyStyleToParagraph(style.id);
      }
    } catch {
      this.error.set('Style anlegen fehlgeschlagen.');
    }
  }

  /** "Aktuelle Werte übernehmen": the paragraph with the caret's values
   * go into the edited style (every paragraph using it changes along),
   * and that paragraph gets the style, now without own formatting. */
  protected async takeOverCurrentValues(): Promise<void> {
    const sequence = this.sequence();
    const style = this.editorSelectedStyle();
    const values = this.currentParagraphValues();
    if (!sequence || !style || !values) {
      return;
    }
    this.error.set(null);
    try {
      const charId = await this.ensureEditorCharStyle(style);
      await this.sequencesService.updateStyle(sequence.id, charId, { attributes: this.fullReplace(this.editorCharStyleOf(charId), values.character, CHARACTER_KEYS) });
      await this.sequencesService.updateStyle(sequence.id, style.id, { attributes: this.fullReplace(style.attributes, values.paragraph, PARAGRAPH_KEYS) });
      await this.refreshSequence();
      await this.applyStyleToParagraph(style.id);
    } catch {
      this.error.set('Werte übernehmen fehlgeschlagen.');
    }
  }

  protected canTakeOverCurrentValues(): boolean {
    return !!this.editorSelectedStyle() && !!this.activeTextTag();
  }

  private editorCharStyleOf(id: string): Record<string, unknown> {
    return (this.characterStyles().find((st) => st.id === id)?.attributes ?? {}) as Record<string, unknown>;
  }

  /** A patch that sets exactly `values` for the given keys: keys the
   * style had but the values don't are cleared. */
  private fullReplace(current: object, values: Record<string, unknown>, keys: string[]): Record<string, unknown> {
    const patch: Record<string, unknown> = {};
    for (const k of keys) {
      if (k in values) {
        patch[k] = values[k];
      } else if ((current as Record<string, unknown>)[k] !== undefined) {
        patch[k] = null;
      }
    }
    return patch;
  }

  /** The edited style's character style, created (and linked) if it has
   * none yet. */
  private async ensureEditorCharStyle(style: ParagraphStyle): Promise<string> {
    const linked = style.attributes.charStyleId;
    if (linked && this.characterStyles().some((st) => st.id === linked)) {
      return linked;
    }
    const sequence = this.sequence()!;
    const char = await this.sequencesService.createStyle(sequence.id, 'character', style.name, {});
    await this.sequencesService.updateStyle(sequence.id, style.id, { attributes: { charStyleId: char.id } });
    await this.refreshSequence();
    return char.id;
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
      // the copy gets its own text/clip values, so editing it leaves the
      // original alone
      const char = this.editorCharStyle();
      const charCopy = await this.sequencesService.createStyle(
        sequence.id, 'character', `${style.name} Kopie`, char?.attributes ?? {},
      );
      const copy = await this.sequencesService.createStyle(
        sequence.id, 'paragraph', `${style.name} Kopie`, { ...style.attributes, charStyleId: charCopy.id },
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
      // paragraph values on the style itself, text/clip values on its
      // character style
      const targetId = (PARAGRAPH_KEYS as string[]).includes(key) ? style.id : await this.ensureEditorCharStyle(style);
      await this.sequencesService.updateStyle(sequence.id, targetId, { attributes: { [key]: value } });
      await this.refreshSequence();
    } catch {
      this.error.set('Style ändern fehlgeschlagen.');
    }
  }

  protected editorAttr(key: string): unknown {
    const attributes = (PARAGRAPH_KEYS as string[]).includes(key)
      ? this.editorSelectedStyle()?.attributes
      : this.editorCharStyle()?.attributes;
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
