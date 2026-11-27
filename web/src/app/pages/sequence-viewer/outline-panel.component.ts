import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { HierarchySection } from '../../core/models';
import { SpiralGeometry } from '../../shared/spiral';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';

export interface OutlineRow {
  section: HierarchySection;
  depth: number;
  /** Its place among all sections. */
  index: number;
}

const OPEN_STORAGE_KEY = 'seqcarto_outline_open';

function readOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_STORAGE_KEY) !== '0';
  } catch {
    return true;
  }
}

/** Gliederung: the roll (the whole sequence as one wound track showing
 * its motion picture, its paragraphs and chapters as spaces in the track, the current
 * position as a ring) above the table of contents. Both show the same
 * outline as the page -- the hierarchy the server builds from the heading
 * paragraphs. For finding one's way only: a click jumps there, editing
 * happens on the page (asked for 2026-11-23). Collapsible as a whole. */
@Component({
  selector: 'app-outline-panel',
  standalone: true,
  imports: [MatIconModule, SpiralRollComponent],
  templateUrl: './outline-panel.component.html',
  styleUrl: './outline-panel.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class OutlinePanelComponent {
  readonly sections = input<HierarchySection[]>([]);
  /** Positions where paragraphs start. */
  readonly paragraphs = input<number[]>([]);
  /** Sequence length in its own unit (ms for video). */
  readonly length = input(0);
  /** The playhead, in the same unit. */
  readonly position = input(0);
  /** The section the caret is in (its heading's tag id), if any. */
  readonly activeTagId = input<string | null>(null);
  /** How many levels the table of contents shows, the document's own
   * setting: the H1 headings by default (decided 2026-11-26). The roll
   * shows all of them as spaces. */
  readonly tocDepth = input(1);
  readonly tocDepthChange = output<number>();
  /** The source's precomputed spiral picture, if there is one, and what it was drawn with. */
  readonly pictureUrl = input<string | null>(null);
  readonly geometry = input<SpiralGeometry | null>(null);
  /** How a position is written; a film's time by default. */
  readonly formatPosition = input<((position: number) => string) | null>(null);

  readonly openSection = output<HierarchySection>();
  readonly seek = output<number>();

  protected readonly open = signal(readOpen());

  protected toggle(): void {
    this.open.update((open) => !open);
    try {
      localStorage.setItem(OPEN_STORAGE_KEY, this.open() ? '1' : '0');
    } catch {
      // private window: it just isn't remembered
    }
  }

  private readonly allRows = computed<OutlineRow[]>(() => {
    const depth: number[] = [];
    return this.sections().map((section, i) => {
      depth[i] = section.parent_index === null ? 0 : depth[section.parent_index] + 1;
      return { section, depth: depth[i], index: i };
    });
  });

  protected readonly rows = computed<OutlineRow[]>(() => this.allRows().filter((row) => row.depth < this.tocDepth()));

  /** The depths one may choose: as deep as the outline goes, and the one set. */
  protected readonly depthChoices = computed<number[]>(() => {
    const deepest = Math.max(this.tocDepth(), ...this.allRows().map((r) => r.depth + 1));
    return Array.from({ length: Math.min(6, deepest) }, (_, i) => i + 1);
  });

  protected onDepthChange(event: Event): void {
    this.tocDepthChange.emit(Number((event.target as HTMLSelectElement).value));
  }

  /** The active section and its ancestors, by index. */
  private readonly activeChain = computed<Set<number>>(() => {
    const sections = this.sections();
    const chain = new Set<number>();
    let index: number | null = sections.findIndex((s) => s.tag_id === this.activeTagId());
    while (index !== null && index >= 0) {
      chain.add(index);
      index = sections[index].parent_index;
    }
    return chain;
  });

  protected readonly activeIndex = computed(() => this.sections().findIndex((s) => s.tag_id === this.activeTagId()));

  protected isInActiveChain(index: number): boolean {
    return this.activeChain().has(index);
  }

  // ---- the table of contents ----

  protected label(s: HierarchySection): string {
    const name = s.level_name ? `${s.level_name} ` : '';
    return `${name}${s.address}  ${s.title.trim() || '(ohne Titel)'}`;
  }

  protected readonly sectionLabel = (s: HierarchySection): string => this.label(s);

  protected time(ms: number): string {
    const own = this.formatPosition();
    if (own) {
      return own(ms);
    }
    const total = Math.max(0, Math.round(ms / 1000));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const sec = String(total % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
  }
}
