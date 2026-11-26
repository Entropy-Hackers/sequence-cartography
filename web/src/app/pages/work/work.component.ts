import { HttpClient } from '@angular/common/http';
import { afterRenderEffect, ChangeDetectionStrategy, Component, computed, DestroyRef, effect, ElementRef, inject, signal, untracked, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { StoredForm, WorkshopService } from '../../core/workshop.service';
import { DialogsService } from '../../shared/dialogs';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { barAt, barLines, fitting, formText, Heading, headingText, linesAt, moveHeading, moveRange, nudgeHeading, removeHeading, renameHeading, sameHeadings, Section, sectionAt, sectionsFrom, setHeading, STYLES } from './form';
import { Column, paragraphsOf, ShownWord, timeOf } from './layout';
import { Band, bandHeights, formatPosition, inkOn, periodPoint, periodPosition, positionOf, sectionsOf, Work, wordAt, WorkWord, xOf } from './work';

/** The results of `tools/werkstatt/export.py`, on the dev server only
 * (deploy/compose.dev.yaml, proxy.compose.json). */
const BASE = '/werkstatt-daten';

interface Entry {
  id: string;
  /** Pieces of the same kind share a tab. */
  group: string;
  short: string;
  icon: string;
  title: string;
}

/** The workshop: first pictures of other data than film -- music, genome,
 * ECG, ... -- set as text and wound as a spiral, to look at and work on. */
@Component({
  selector: 'app-werkstatt',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, RouterLink, SpiralRollComponent],
  templateUrl: './werkstatt.component.html',
  styleUrl: './werkstatt.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown)': 'onKey($event)' },
})
export class WerkstattComponent {
  private readonly http = inject(HttpClient);
  private readonly workshop = inject(WorkshopService);
  private readonly dialogs = inject(DialogsService);
  private readonly params = toSignal(inject(ActivatedRoute).paramMap);

  protected readonly entries = signal<Entry[]>([]);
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
  /** Columns after which a line divides a word ("word:column"). */
  protected readonly divided = signal<ReadonlySet<string>>(new Set());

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
  private grabbed: { index: number; before: Heading[] } | null = null;
  private lastSave: Promise<void> = Promise.resolve();

  private readonly sheet = viewChild<ElementRef<HTMLElement>>('sheet');
  private readonly player = viewChild<ElementRef<HTMLAudioElement>>('player');
  /** What the sheet's width was last laid out for. */
  private readonly sheetWidth = signal(0);
  private playingPart = -1;

  protected readonly currentId = computed(() => this.params()?.get('id') ?? this.entries()[0]?.id ?? null);
  protected readonly sections = computed(() => (this.work() ? sectionsOf(this.work()!) : []));
  /** Music: what the headings head. */
  protected readonly parts = computed(() => (this.work() && this.headings() ? sectionsFrom(this.headings()!, this.work()!) : []));
  protected readonly largeParts = computed(() => this.parts().filter((s) => s.level === 1));
  protected readonly smallParts = computed(() => this.parts().filter((s) => s.level === 2));
  protected readonly paragraphStarts = computed(() => [...new Set((this.headings() ?? this.work()?.paragraphs ?? []).map((p) => p.start))]);
  protected readonly tabs = computed(() => {
    const seen = new Set<string>();
    return this.entries().filter((e) => !seen.has(e.group) && seen.add(e.group));
  });
  protected readonly group = computed(() => this.entries().find((e) => e.id === this.currentId())?.group ?? null);
  protected readonly siblings = computed(() => this.entries().filter((e) => e.group === this.group()));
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

  protected readonly paragraphs = computed(() => {
    const work = this.work();
    return work ? paragraphsOf(work, this.headings() ? this.parts() : null) : [];
  });

  constructor() {
    void this.loadIndex();
    effect(() => {
      const id = this.currentId();
      untracked(() => void this.loadWork(id));
    });
    // which columns end a line inside a word: known only after layout
    afterRenderEffect(() => {
      this.paragraphs();
      this.height();
      this.stretch();
      this.ownStretch();
      this.evenBars();
      this.sheetWidth();
      const sheet = this.sheet()?.nativeElement;
      if (!sheet) {
        return;
      }
      const divided = new Set<string>();
      sheet.querySelectorAll<HTMLElement>('.word').forEach((word) => {
        const columns = word.querySelectorAll<HTMLElement>('.column');
        for (let i = 0; i + 1 < columns.length; i++) {
          if (columns[i + 1].offsetTop > columns[i].offsetTop + 4) {
            divided.add(`${word.dataset['index']}:${columns[i].dataset['x']}`);
          }
        }
      });
      this.divided.set(divided);
    });
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver((entries) => this.sheetWidth.set(Math.round(entries[0].contentRect.width)));
    effect(() => {
      const sheet = this.sheet()?.nativeElement;
      observer?.disconnect();
      if (sheet) {
        observer?.observe(sheet);
      }
    });
    inject(DestroyRef).onDestroy(() => observer?.disconnect());
  }

  private async loadIndex(): Promise<void> {
    try {
      this.entries.set(await firstValueFrom(this.http.get<Entry[]>(`${BASE}/index.json?t=${Date.now()}`)));
    } catch {
      this.failed.set(true);
    }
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
      const work = await firstValueFrom(this.http.get<Work>(`${BASE}/${id}/manifest.json?t=${Date.now()}`));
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
    // drawn anew, never an older picture from the browser's cache
    return `${BASE}/${this.work()?.id}/${file}?v=${this.work()?.version}`;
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

  protected grab(event: PointerEvent, s: Section): void {
    if (!this.locked()) {
      (event.target as Element).setPointerCapture(event.pointerId);
      this.grabbed = { index: s.index, before: this.headings()! };
      this.chosen.set(s.index);
    }
  }

  protected drag(event: PointerEvent): void {
    const box = (event.target as Element).closest('.form-picture')?.getBoundingClientRect();
    if (!this.grabbed || !box) {
      return;
    }
    const { index, before } = this.grabbed;
    const to = ((event.clientX - box.left) / box.width) * (this.work()?.length ?? 0);
    const moved = moveHeading(before, index, to, this.linesOf(before[index]));
    this.headings.set(moved.headings);
    this.chosen.set(moved.index);
    this.position.set(moved.headings[moved.index].start);
  }

  protected drop(): void {
    const before = this.grabbed?.before;
    this.grabbed = null;
    if (before && !sameHeadings(before, this.headings()!)) {
      this.undoStack.set([...this.undoStack(), before]);
      this.save();
    }
  }

  protected movable(index: number): boolean {
    const h = this.headings()?.[index];
    return !!h && moveRange(this.headings()!, index, this.linesOf(h)).length > 1;
  }

  protected isBar(shown: ShownWord, column: Column): boolean {
    return Math.abs(timeOf(shown.word, column.x) - this.bar()[0]) < 0.05;
  }

  protected lanePath(values: readonly number[]): string {
    const w = 1000 / values.length;
    return values.map((v, i) => (v > 0.02 ? `M${(i * w).toFixed(2)} ${(6 - 5.5 * v).toFixed(2)}h${w.toFixed(2)}v${(11 * v).toFixed(2)}h${(-w).toFixed(2)}z` : '')).join('');
  }

  /** A line through values 0..1, evenly spaced. */
  protected curve(values: readonly number[]): string {
    const w = 1000 / Math.max(1, values.length - 1);
    return values.map((v, i) => `${i ? 'L' : 'M'}${(i * w).toFixed(2)} ${(11 - 10 * v).toFixed(2)}`).join('');
  }

  protected onForm(event: MouseEvent): void {
    const box = (event.currentTarget as Element).getBoundingClientRect();
    this.goTo(((event.clientX - box.left) / box.width) * (this.work()?.length ?? 0));
  }

  protected setOwnStretch(value: number): void {
    this.ownStretch.set(new Map(this.ownStretch()).set(this.selected(), value));
  }

  protected at(position: number): string {
    const work = this.work();
    return work ? formatPosition(work.unit, position, work.length) : '';
  }

  protected pick(shown: ShownWord, column: Column, event: MouseEvent): void {
    const x = column.x + event.offsetX / this.scaleX(shown.index, shown.word, column);
    this.selected.set(shown.index);
    this.goTo(positionOf(shown.word, x), false);
  }

  protected goTo(position: number, scroll = true): void {
    this.position.set(position);
    const index = this.currentWord();
    if (scroll) {
      this.selected.set(index);
      const word = this.work()?.words[index];
      const x = word?.breaks.filter((b) => b <= xOf(word, position) + 0.5 && b < word.width).pop() ?? 0;
      this.sheet()?.nativeElement.querySelector(`[data-index="${index}"] [data-x="${x}"]`)?.scrollIntoView({ block: 'center' });
    }
    if (this.work()?.audio.length) {
      this.cue(position);
    }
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
    if (event.key === ' ' && this.work()?.audio.length && !target.closest?.('button, input, select, a, textarea')) {
      event.preventDefault();
      void this.togglePlay();
    }
  }
}
