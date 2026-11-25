import { HttpClient } from '@angular/common/http';
import { afterRenderEffect, ChangeDetectionStrategy, Component, computed, DestroyRef, effect, ElementRef, inject, signal, untracked, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { Band, bandHeights, formatPosition, formText, FormTheme, periodPoint, periodPosition, positionOf, sectionsOf, themeArcs, Work, wordAt, WorkParagraph, WorkWord, xOf } from './work';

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

interface Column {
  /** Its place in the word's picture. */
  x: number;
  width: number;
}

interface ShownWord {
  index: number;
  word: WorkWord;
  columns: Column[];
}

interface ShownPart {
  paragraph: WorkParagraph;
  words: ShownWord[];
}

interface ShownParagraph {
  index: number;
  chapter: string | null;
  form: string;
  /** One, or in running text several themes after each other. */
  parts: ShownPart[];
}

/** Running text: how long a paragraph of several themes becomes, s. */
const RUNNING = 50;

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
  /** Music: every theme on a line of its own, instead of running text. */
  protected readonly verse = signal(false);
  /** The theme looked at ("0A": chapter and letter); the rest steps back. */
  protected readonly theme = signal<string | null>(null);
  protected readonly justify = signal(true);
  protected readonly spiralId = signal('');
  protected readonly position = signal(0);
  protected readonly selected = signal(-1);
  protected readonly playing = signal(false);
  /** Stretch set by hand, by word. */
  protected readonly ownStretch = signal<ReadonlyMap<number, number>>(new Map());
  /** Columns after which a line divides a word ("word:column"). */
  protected readonly divided = signal<ReadonlySet<string>>(new Set());

  private readonly sheet = viewChild<ElementRef<HTMLElement>>('sheet');
  private readonly player = viewChild<ElementRef<HTMLAudioElement>>('player');
  /** What the sheet's width was last laid out for. */
  private readonly sheetWidth = signal(0);
  private playingPart = -1;

  protected readonly currentId = computed(() => this.params()?.get('id') ?? this.entries()[0]?.id ?? null);
  protected readonly sections = computed(() => (this.work() ? sectionsOf(this.work()!) : []));
  protected readonly paragraphStarts = computed(() => this.work()?.paragraphs.map((p) => p.start) ?? []);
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
  protected readonly arcs = computed(() => themeArcs(this.work()?.form?.themes ?? []));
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

  protected readonly paragraphs = computed<ShownParagraph[]>(() => {
    const work = this.work();
    if (!work) {
      return [];
    }
    const starts = new Map(work.chapters.map((c) => [c.start, c.title]));
    const running = !!work.form && !this.verse();
    const parts: ShownPart[] = work.paragraphs.map((paragraph) => ({ paragraph, words: [] }));
    work.words.forEach((word, index) => {
      parts[word.paragraph]?.words.push({ index, word, columns: word.breaks.slice(0, -1).map((x, i) => ({ x, width: word.breaks[i + 1] - x })) });
    });
    const out: ShownParagraph[] = [];
    parts.forEach((part, index) => {
      const chapter = starts.get(part.paragraph.start) ?? null;
      const last = out[out.length - 1];
      if (running && last && chapter === null && part.paragraph.start - last.parts[0].paragraph.start < RUNNING) {
        last.parts.push(part);
      } else {
        out.push({ index, chapter, form: work.form ? formText(work.form.themes, part.paragraph.chapter ?? 0) : '', parts: [part] });
      }
    });
    return out;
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
      this.verse();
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
            divided.add(`${word.dataset['index']}:${i}`);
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
      this.failed.set(false);
      this.height.set(work.height);
      this.stretch.set(1);
      this.hidden.set(new Set());
      this.options.set({});
      this.evenBars.set(false);
      this.verse.set(false);
      this.theme.set(null);
      this.ownStretch.set(new Map());
      this.spiralId.set(work.spirals[0].id);
      this.position.set(0);
      this.selected.set(-1);
      this.work.set(work);
    } catch {
      this.failed.set(true);
    }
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

  protected themeKey(t: { chapter?: number; letter?: string | null }): string | null {
    return t.letter ? `${t.chapter ?? 0}${t.letter}` : null;
  }

  /** Look at one theme, or (again) at everything. */
  protected lookAt(t: { chapter?: number; letter?: string | null }): void {
    const key = this.themeKey(t);
    this.theme.set(key === this.theme() ? null : key);
  }

  protected stepsBack(t: { chapter?: number; letter?: string | null }): boolean {
    return this.theme() !== null && this.themeKey(t) !== this.theme();
  }

  protected onTheme(t: FormTheme): void {
    this.lookAt(t);
    this.goTo(t.start);
  }

  protected arc(from: number, to: number): string {
    const k = 1000 / (this.work()?.length ?? 1);
    const height = Math.min(46, 8 + (to - from) * k * 0.28);
    return `M${from * k} 50C${from * k} ${50 - height * 1.3} ${to * k} ${50 - height * 1.3} ${to * k} 50`;
  }

  protected lanePath(values: readonly number[]): string {
    const w = 1000 / values.length;
    return values.map((v, i) => (v > 0.02 ? `M${(i * w).toFixed(2)} ${(6 - 5.5 * v).toFixed(2)}h${w.toFixed(2)}v${(11 * v).toFixed(2)}h${(-w).toFixed(2)}z` : '')).join('');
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
      this.sheet()?.nativeElement.querySelector(`[data-index="${index}"]`)?.scrollIntoView({ block: 'center' });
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
    if (event.key === ' ' && this.work()?.audio.length && !target.closest?.('button, input, select, a, textarea')) {
      event.preventDefault();
      void this.togglePlay();
    }
  }
}
