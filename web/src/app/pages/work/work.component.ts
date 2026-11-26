import { ChangeDetectionStrategy, Component, computed, DestroyRef, effect, ElementRef, inject, signal, untracked, viewChild } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { kindOf, KindsService } from '../../core/kinds';
import { WorksService } from '../../core/works.service';
import { StoredForm, WorkshopService } from '../../core/workshop.service';
import { DialogsService } from '../../shared/dialogs';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { Block, bookOf, FORMATS, GAPS, LineWord, pageGeometry, pagesIn, rowOf } from './book';
import { barAt, barLines, fitting, formText, Heading, headingText, linesAt, moveRange, nudgeHeading, removeHeading, renameHeading, sameHeadings, Section, sectionAt, sectionsFrom, setHeading, STYLES } from './headings';
import { Column, paragraphsOf, ShownWord, timeOf } from './layout';
import { Band, bandHeights, formatPosition, inkOn, outlineOf, OutlineRow, periodPoint, periodPosition, positionOf, rowAt, sectionsOf, Work, wordAt, WorkWord, xOf } from './work';

/** Between two pages standing one below the other. */
const PAGE_GAP = 24;
/** Around the pages. */
const MARGIN = 24;
const VIEW_KEY = 'seqcarto.workView';

type ViewMode = 'width' | 'page' | 'spread' | null;

interface View {
  mode: ViewMode;
  zoom: number;
  format: string;
  landscape: boolean;
}

function readView(): View {
  const usual: View = { mode: 'spread', zoom: 1, format: 'A4', landscape: false };
  try {
    const saved = JSON.parse(localStorage.getItem(VIEW_KEY) ?? 'null') as Partial<View> | null;
    if (!saved) {
      return usual;
    }
    return {
      mode: saved.mode === null || ['width', 'page', 'spread'].includes(saved.mode as string) ? (saved.mode as ViewMode) : usual.mode,
      zoom: typeof saved.zoom === 'number' && saved.zoom >= 0.2 && saved.zoom <= 4 ? saved.zoom : 1,
      format: FORMATS.includes(saved.format ?? '') ? saved.format! : 'A4',
      landscape: saved.landscape === true,
    };
  } catch {
    return usual; // private window: it just isn't remembered
  }
}

/** A sequence of other data than film -- music, a genome, an ECG, ... --
 * as a book: set as text on pages, with its table of contents and the
 * whole wound as a spiral beside it. */
@Component({
  selector: 'app-work',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, RouterLink, SpiralRollComponent],
  templateUrl: './work.component.html',
  styleUrl: './work.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown)': 'onKey($event)' },
})
export class WorkComponent {
  private readonly works = inject(WorksService);
  private readonly kinds = inject(KindsService);
  private readonly workshop = inject(WorkshopService);
  private readonly dialogs = inject(DialogsService);
  private readonly params = toSignal(inject(ActivatedRoute).paramMap);

  protected readonly work = signal<Work | null>(null);
  protected readonly failed = signal(false);
  protected readonly height = signal(118);
  protected readonly stretch = signal(1);
  protected readonly hidden = signal<ReadonlySet<string>>(new Set());
  /** Chosen option per band. */
  protected readonly options = signal<Readonly<Record<string, string>>>({});
  /** Every bar the same width, so that rhythms stand under each other. */
  protected readonly evenBars = signal(false);
  /** The heading style looked at; the rest steps back. */
  protected readonly looked = signal<string | null>(null);
  protected readonly justify = signal(true);
  protected readonly spiralId = signal('');
  protected readonly position = signal(0);
  protected readonly selected = signal(-1);
  protected readonly playing = signal(false);
  /** Stretch set by hand, by word. */
  protected readonly ownStretch = signal<ReadonlyMap<number, number>>(new Map());

  /** Music: the headings, as the piece brings them or as set by hand. */
  protected readonly headings = signal<Heading[] | null>(null);
  protected readonly editing = signal(false);
  protected readonly saved = signal<'' | 'saving' | 'saved' | 'failed'>('');
  /** What was set by hand could not be read: nothing may be written over it. */
  protected readonly locked = signal(false);
  /** The heading chosen, by its place in the list; -1: none. */
  protected readonly chosen = signal(-1);
  protected readonly styles = STYLES;
  protected readonly inkOn = inkOn;
  private readonly undoStack = signal<Heading[][]>([]);
  private lastSave: Promise<void> = Promise.resolve();

  private readonly scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  private readonly player = viewChild<ElementRef<HTMLAudioElement>>('player');
  private playingPart = -1;

  // ---- the book's pages
  private readonly view = signal(readView());
  protected readonly formats = FORMATS;
  protected readonly wordGap = GAPS.word;
  protected readonly format = computed(() => this.view().format);
  protected readonly landscape = computed(() => this.view().landscape);
  protected readonly mode = computed(() => this.view().mode);
  protected readonly spread = computed(() => this.view().mode === 'spread');
  protected readonly page = computed(() => pageGeometry(this.format(), this.landscape()));
  private readonly room = signal({ width: 0, height: 0 });
  private readonly scrollTop = signal(0);
  /** Fitted to the view, or as chosen. */
  protected readonly zoom = computed(() => {
    const { mode, zoom } = this.view();
    const { width, height } = this.room();
    if (!mode || !width) {
      return zoom;
    }
    const across = (width - 2 * MARGIN) / ((mode === 'spread' ? 2 : 1) * this.page().width);
    const fits = mode === 'width' ? across : Math.min(across, (height - 2 * MARGIN) / this.page().height);
    return Math.min(4, Math.max(0.2, fits));
  });
  protected readonly percent = computed(() => Math.round(this.zoom() * 100));

  protected readonly projectId = computed(() => this.params()?.get('id') ?? '');
  protected readonly currentId = computed(() => this.params()?.get('work') ?? null);
  protected readonly sections = computed(() => (this.work() ? sectionsOf(this.work()!) : []));
  /** Music: what the headings head. */
  protected readonly parts = computed(() => (this.work() && this.headings() ? sectionsFrom(this.headings()!, this.work()!) : []));
  protected readonly largeParts = computed(() => this.parts().filter((s) => s.level === 1));
  protected readonly smallParts = computed(() => this.parts().filter((s) => s.level === 2));
  protected readonly paragraphStarts = computed(() => [...new Set((this.headings() ?? this.work()?.paragraphs ?? []).map((p) => p.start))]);
  protected readonly scale = computed(() => this.height() / Math.max(1, (this.work()?.bands ?? []).reduce((sum, b) => sum + b.height, 0)));
  protected readonly bands = computed(() => bandHeights(this.work()?.bands ?? [], this.hidden(), this.height()));
  /** The bands shown, with the option chosen. */
  protected readonly shownBands = computed(() => (this.work()?.bands ?? []).map((band, i) => ({ key: `${band.id}-${this.options()[band.id] ?? band.options[0].id}`, height: this.bands()[i] })).filter((b) => b.height > 0));
  protected readonly choices = computed(() => (this.work()?.bands ?? []).filter((b) => b.options.length > 1 && !this.hidden().has(b.id)));
  /** As the piece brings them. */
  private readonly brought = computed(() => {
    const work = this.work();
    return work?.form ? fitting(work.form.headings, work) : [];
  });
  protected readonly corrected = computed(() => !!this.headings() && !sameHeadings(this.headings()!, this.brought()));
  protected readonly canUndo = computed(() => this.undoStack().length > 0);
  private readonly lines = computed(() => (this.work() ? barLines(this.work()!) : []));
  /** The bar at the position: where a heading would be set. */
  protected readonly bar = computed<[number, number]>(() => {
    const work = this.work();
    const lines = work ? linesAt(this.lines(), work, this.position()) : [];
    return lines.length > 1 ? barAt(lines, this.position()) : [0, 0];
  });
  protected readonly chosenHeading = computed(() => this.headings()?.[this.chosen()] ?? null);
  protected readonly here = computed(() => sectionAt(this.parts(), this.position()));
  protected readonly marks = computed(() => this.smallParts().map((s) => ({ start: s.start, end: s.end, color: s.color, dim: this.stepsBack(s.style) })));
  /** A bar's usual width in the pictures. */
  protected readonly barWidth = computed(() => {
    const widths = (this.work()?.words ?? []).flatMap((w) => w.breaks.slice(1).map((x, i) => x - w.breaks[i])).sort((a, b) => a - b);
    return widths[widths.length >> 1] ?? 1;
  });
  protected readonly wordHeight = computed(() => this.bands().reduce((a, b) => a + b, 0));
  protected readonly spiral = computed(() => this.work()?.spirals.find((s) => s.id === this.spiralId()) ?? null);
  protected readonly selectedWord = computed(() => this.work()?.words[this.selected()] ?? null);
  protected readonly chapterIndex = computed(() => this.sections().findIndex((s) => this.position() >= s.start && this.position() < s.end));
  protected readonly currentWord = computed(() => wordAt(this.work()?.words ?? [], this.position()));
  protected readonly periodMark = computed(() => {
    const s = this.spiral();
    return s?.kind === 'period' ? periodPoint(s, this.position()) : null;
  });

  private readonly paragraphs = computed(() => {
    const work = this.work();
    return work ? paragraphsOf(work, this.headings() ? this.parts() : null) : [];
  });

  protected readonly book = computed(() => {
    const geo = this.page();
    return bookOf(this.paragraphs(), {
      width: geo.width - geo.left - geo.right,
      height: geo.height - geo.top - geo.bottom,
      wordHeight: this.wordHeight(),
      widthOf: (shown, column) => column.width * this.scaleX(shown.index, shown.word, column),
    });
  });
  protected readonly pageNumbers = computed(() => this.book().pages.map((_, i) => i));
  private readonly rowHeight = computed(() => this.page().height * this.zoom() + PAGE_GAP);
  /** First and last page that are drawn: those in view and around. */
  protected readonly drawn = computed<[number, number]>(() => {
    const top = this.scrollTop() - MARGIN;
    const first = Math.floor(top / this.rowHeight()) - 1;
    const last = Math.floor((top + this.room().height) / this.rowHeight()) + 1;
    return pagesIn(first, last, this.spread(), this.book().pages.length);
  });
  protected readonly outline = computed(() => (this.work() ? outlineOf(this.work()!, this.parts()) : []));
  protected readonly activeRow = computed(() => rowAt(this.outline(), this.position()));
  /** What the title page lists: not more than fits. */
  protected readonly contents = computed(() => {
    const rows = this.outline();
    const top = rows.filter((r) => r.depth === 0);
    return rows.length <= 24 ? rows : top.length > 1 && top.length <= 44 ? top : [];
  });
  protected readonly kind = computed(() => kindOf(this.work()?.kind ?? ''));

  constructor() {
    void this.kinds.load();
    effect(() => {
      const id = this.currentId();
      untracked(() => void this.loadWork(id));
    });
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(([e]) => this.room.set({ width: Math.round(e.contentRect.width), height: Math.round(e.contentRect.height) }));
    effect(() => {
      const scroller = this.scroller()?.nativeElement;
      observer?.disconnect();
      if (scroller) {
        observer?.observe(scroller);
      }
    });
    effect(() => {
      const view = this.view();
      try {
        localStorage.setItem(VIEW_KEY, JSON.stringify(view));
      } catch {
        // private window: it just isn't remembered
      }
    });
    inject(DestroyRef).onDestroy(() => observer?.disconnect());
  }

  private async loadWork(id: string | null): Promise<void> {
    this.player()?.nativeElement.pause();
    this.work.set(null);
    this.headings.set(null);
    this.playing.set(false);
    this.playingPart = -1;
    if (!id) {
      return;
    }
    try {
      const work = await this.works.get<Work>(id);
      if (this.currentId() !== id) {
        return; // another one was opened meanwhile
      }
      const headings = work.form ? await this.loadHeadings(work) : null;
      if (this.currentId() !== id) {
        return;
      }
      this.failed.set(false);
      this.headings.set(headings);
      this.chosen.set(-1);
      this.editing.set(false);
      this.saved.set('');
      this.undoStack.set([]);
      this.height.set(work.height);
      this.stretch.set(1);
      this.hidden.set(new Set());
      this.options.set({});
      this.evenBars.set(false);
      this.looked.set(null);
      this.ownStretch.set(new Map());
      this.spiralId.set(work.spirals[0].id);
      this.position.set(0);
      this.selected.set(-1);
      this.scrollTop.set(0);
      this.work.set(work);
    } catch {
      this.failed.set(true);
    }
  }

  private async loadHeadings(work: Work): Promise<Heading[]> {
    let stored: StoredForm | null = null;
    try {
      stored = await this.workshop.form(work.id);
      this.locked.set(false);
    } catch {
      this.locked.set(true);
    }
    return fitting(stored?.headings ?? work.form!.headings, work);
  }

  protected url(file: string): string {
    return this.works.url(this.work()!, file);
  }

  protected background(word: WorkWord, key: string): string {
    return `url("${this.url(word.files[key])}")`;
  }

  /** Horizontal scale a word is shown at -- or, with even bars, a column. */
  protected scaleX(index: number, word: WorkWord, column?: Column): number {
    const scale = this.scale() * this.stretch();
    if (this.evenBars() && column) {
      return (scale * this.barWidth()) / Math.max(1, column.width);
    }
    return scale * (this.ownStretch().get(index) ?? word.stretch);
  }

  protected toggleBand(band: Band): void {
    const next = new Set(this.hidden());
    if (!next.delete(band.id)) {
      next.add(band.id);
    }
    if (next.size < (this.work()?.bands.length ?? 0)) {
      this.hidden.set(next);
    }
  }

  protected choose(band: Band, option: string): void {
    this.options.set({ ...this.options(), [band.id]: option });
  }

  protected about(s: Section): string {
    return `${headingText(s)} · ${this.at(s.start)} bis ${this.at(s.end)}`;
  }

  protected formOf(chapter: number): string {
    return formText(this.parts(), chapter);
  }

  protected title(shown: ShownWord): string {
    const part = this.headings() ? sectionAt(this.parts(), timeOf(shown.word, shown.columns[0].x)) : null;
    return [part ? headingText(part) : '', shown.word.label, shown.word.info, this.at(shown.word.start)].filter(Boolean).join(' · ');
  }

  /** Look at everything with one heading style, or (again) at everything. */
  protected lookAt(style: string): void {
    this.looked.set(style === this.looked() ? null : style);
  }

  protected stepsBack(style: string | null): boolean {
    return this.looked() !== null && style !== this.looked();
  }

  protected onPart(s: Section): void {
    if (this.editing()) {
      this.chosen.set(s.index);
    } else {
      this.lookAt(s.style);
    }
    this.goTo(s.start);
  }

  // ------------------------------------------------------------ headings

  protected toggleEditing(): void {
    this.editing.set(!this.editing());
    this.looked.set(null);
    this.chosen.set(-1);
  }

  private linesOf(h: Heading): readonly number[] {
    return this.work() ? linesAt(this.lines(), this.work()!, h.start) : [];
  }

  /** A heading of this style where the bar chosen begins. */
  protected set(style: string): void {
    const headings = this.headings();
    if (headings && this.bar()[1] > this.bar()[0]) {
      const at = this.bar()[0];
      const next = setHeading(headings, at, style);
      if (this.change(next)) {
        this.chosen.set(next.findIndex((h) => h.style === style && Math.abs(h.start - at) < 0.05));
      }
    }
  }

  /** The style of the heading chosen becomes another. */
  protected restyle(style: string): void {
    const h = this.chosenHeading();
    if (h) {
      const i = this.chosen();
      const without = removeHeading(this.headings()!, i);
      const next = setHeading(without, h.start, style).map((x) => (x.start === h.start && x.style === style ? { ...x, title: h.title || x.title } : x));
      if (this.change(next)) {
        this.chosen.set(next.findIndex((x) => x.start === h.start && x.style === style));
      }
    }
  }

  protected remove(): void {
    if (this.chosenHeading()) {
      this.change(removeHeading(this.headings()!, this.chosen()));
      this.chosen.set(-1);
    }
  }

  protected nudge(bars: number): void {
    const h = this.chosenHeading();
    if (h) {
      const moved = nudgeHeading(this.headings()!, this.chosen(), bars, this.linesOf(h));
      if (this.change(moved.headings)) {
        this.chosen.set(moved.index);
        this.position.set(moved.headings[moved.index].start);
      }
    }
  }

  protected rename(index: number, title: string): void {
    this.change(renameHeading(this.headings()!, index, title));
  }

  private change(next: Heading[]): boolean {
    const now = this.headings();
    if (!now || this.locked() || sameHeadings(next, now)) {
      return false;
    }
    this.undoStack.set([...this.undoStack(), now]);
    this.headings.set(next);
    this.save();
    return true;
  }

  protected undo(): void {
    const stack = this.undoStack();
    if (stack.length) {
      this.headings.set(stack[stack.length - 1]);
      this.undoStack.set(stack.slice(0, -1));
      this.chosen.set(-1);
      this.save();
    }
  }

  protected async backToBrought(): Promise<void> {
    const ok = await this.dialogs.confirm({ title: 'Vorschlag wiederherstellen?', message: 'Deine Überschriften in diesem Stück werden durch den Vorschlag ersetzt.', action: 'Wiederherstellen' });
    if (ok && this.headings()) {
      this.change(this.brought());
      this.chosen.set(-1);
    }
  }

  /** One after the other, and only the newest. */
  private save(): void {
    const work = this.work();
    const headings = this.headings();
    if (!work || !headings) {
      return;
    }
    const corrected = this.corrected();
    this.saved.set('saving');
    this.lastSave = this.lastSave.then(async () => {
      if (this.work() === work && this.headings() !== headings) {
        return; // a newer one waits
      }
      try {
        await (corrected ? this.workshop.save(work.id, { headings }) : this.workshop.reset(work.id));
        this.setSaved(work, headings, 'saved');
      } catch {
        this.setSaved(work, headings, 'failed');
      }
    });
  }

  private setSaved(work: Work, headings: Heading[], state: 'saved' | 'failed'): void {
    if (this.work() === work && this.headings() === headings) {
      this.saved.set(state);
    }
  }

  protected movable(index: number): boolean {
    const h = this.headings()?.[index];
    return !!h && moveRange(this.headings()!, index, this.linesOf(h)).length > 1;
  }

  protected isBar(shown: ShownWord, column: Column): boolean {
    return Math.abs(timeOf(shown.word, column.x) - this.bar()[0]) < 0.05;
  }

  protected setOwnStretch(value: number): void {
    this.ownStretch.set(new Map(this.ownStretch()).set(this.selected(), value));
  }

  protected at(position: number): string {
    const work = this.work();
    return work ? formatPosition(work.unit, position, work.length) : '';
  }

  protected pick(shown: ShownWord, column: Column, event: MouseEvent): void {
    // not offsetX: the pages are scaled
    const box = (event.currentTarget as Element).getBoundingClientRect();
    this.selected.set(shown.index);
    this.goTo(positionOf(shown.word, column.x + ((event.clientX - box.left) / box.width) * column.width), false);
  }

  protected goTo(position: number, scroll = true): void {
    this.position.set(position);
    const index = this.currentWord();
    if (scroll) {
      this.selected.set(index);
      const word = this.work()?.words[index];
      const x = word?.breaks.filter((b) => b <= xOf(word, position) + 0.5 && b < word.width).pop() ?? 0;
      this.scrollTo(this.book().places.get(`${index}:${x}`));
    }
    if (this.work()?.audio.length) {
      this.cue(position);
    }
  }

  protected onRow(row: OutlineRow): void {
    if (this.editing() && row.heading !== null) {
      this.chosen.set(row.heading);
    }
    this.goTo(row.start);
  }

  protected pageOf(row: OutlineRow): number | null {
    const book = this.book();
    const page = row.heading === null ? book.chapterPage[Number(row.key.slice(1))] : book.headingPage.get(row.heading);
    return page === undefined ? null : page + 1;
  }

  // ------------------------------------------------------------- pages

  protected onScroll(event: Event): void {
    this.scrollTop.set((event.target as HTMLElement).scrollTop);
  }

  /** So that the place is in the middle of the view. */
  private scrollTo(place: { page: number; y: number; height: number } | undefined): void {
    const scroller = this.scroller()?.nativeElement;
    if (scroller && place) {
      const y = MARGIN + rowOf(place.page, this.spread()) * this.rowHeight() + (this.page().top + place.y + place.height / 2) * this.zoom();
      scroller.scrollTo({ top: Math.max(0, y - scroller.clientHeight / 2) });
    }
  }

  /** Keeps what is in the middle of the view there. */
  private changeView(change: Partial<View>): void {
    this.view.set({ ...this.view(), ...change });
    const index = this.currentWord();
    const x = this.work()?.words[index]?.breaks[0] ?? 0;
    const place = this.book().places.get(`${index}:${x}`);
    if (index > 0) {
      setTimeout(() => this.scrollTo(place));
    }
  }

  protected show(mode: ViewMode): void {
    this.changeView(this.mode() === mode ? { mode: null, zoom: this.zoom() } : { mode });
  }

  protected adjustZoom(by: number): void {
    this.changeView({ mode: null, zoom: Math.min(4, Math.max(0.2, Math.round((this.zoom() + by) * 10) / 10)) });
  }

  protected setFormat(format: string): void {
    this.changeView({ format });
  }

  protected turnPage(): void {
    this.changeView({ landscape: !this.landscape() });
  }

  /** The next row of pages, or the one before. */
  protected leaf(by: 1 | -1): void {
    const scroller = this.scroller()?.nativeElement;
    if (scroller) {
      const at = (scroller.scrollTop - MARGIN + 2) / this.rowHeight();
      const row = by > 0 ? Math.floor(at) + 1 : Math.ceil(at) - 1;
      scroller.scrollTo({ top: Math.max(0, row * this.rowHeight()), behavior: 'smooth' });
    }
  }

  protected blockKey(block: Block): string {
    return block.kind === 'line' ? block.words[0].key : `${block.kind}${block.y}`;
  }

  protected lineWidth(words: readonly LineWord[]): number {
    return words.reduce((sum, w) => sum + w.columns.reduce((a, c) => a + c.width, 0), 0);
  }

  protected onPeriodClick(event: MouseEvent): void {
    const s = this.spiral();
    const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const position = s ? periodPosition(s, (event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height) : null;
    if (position !== null) {
      this.goTo(position);
    }
  }

  /** How far the playhead is into a column (0..1), or null outside it. */
  protected headIn(shown: ShownWord, column: Column): number | null {
    if (shown.index !== this.currentWord() || (!this.playing() && this.selected() !== shown.index)) {
      return null;
    }
    const x = xOf(shown.word, this.position()) - column.x;
    return x >= 0 && x < column.width ? x / column.width : null;
  }

  // ------------------------------------------------------------- sound

  protected async togglePlay(): Promise<void> {
    const player = this.player()?.nativeElement;
    if (!player) {
      return;
    }
    if (!player.paused) {
      player.pause();
      return;
    }
    this.cue(this.position());
    await player.play().catch(() => undefined);
  }

  private cue(position: number): void {
    const player = this.player()?.nativeElement;
    const audio = this.work()?.audio ?? [];
    const part = Math.max(0, audio.findIndex((a) => position >= a.start && position < a.end));
    if (!player || !audio.length) {
      return;
    }
    const wasPlaying = !player.paused;
    const seconds = position - audio[part].start;
    if (part === this.playingPart) {
      player.currentTime = seconds;
      return;
    }
    this.playingPart = part;
    player.src = this.url(audio[part].file);
    player.addEventListener('loadedmetadata', () => (player.currentTime = seconds), { once: true });
    if (wasPlaying) {
      void player.play().catch(() => undefined);
    }
  }

  protected onTime(): void {
    const player = this.player()?.nativeElement;
    const part = this.work()?.audio[this.playingPart];
    if (player && part && !player.paused) {
      this.position.set(part.start + player.currentTime);
    }
  }

  protected onEnded(): void {
    const audio = this.work()?.audio ?? [];
    const next = audio[this.playingPart + 1];
    if (next) {
      this.position.set(next.start);
      this.cue(next.start);
      void this.player()?.nativeElement.play().catch(() => undefined);
    }
  }

  protected onKey(event: KeyboardEvent): void {
    const target = event.target as HTMLElement;
    if (this.editing() && !target.closest?.('input, select, textarea')) {
      if ((event.ctrlKey || event.metaKey) && event.key === 'z') {
        event.preventDefault();
        this.undo();
        return;
      }
      if (!event.ctrlKey && !event.metaKey && !event.altKey && /^[a-h]$/i.test(event.key)) {
        this.set(`Thema ${event.key.toUpperCase()}`);
        return;
      }
      if (event.key === 'Delete' && this.chosenHeading()) {
        event.preventDefault();
        this.remove();
        return;
      }
    }
    if ((event.key === 'ArrowRight' || event.key === 'ArrowLeft') && !event.ctrlKey && !event.metaKey && !event.altKey && !target.closest?.('input, select, textarea')) {
      event.preventDefault();
      this.leaf(event.key === 'ArrowRight' ? 1 : -1);
      return;
    }
    if (event.key === ' ' && this.work()?.audio.length && !target.closest?.('button, input, select, a, textarea')) {
      event.preventDefault();
      void this.togglePlay();
    }
  }
}
