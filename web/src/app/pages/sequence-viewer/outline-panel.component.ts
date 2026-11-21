import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { HierarchySection } from '../../core/models';
import { ROLL_GEOMETRY, spiralFraction, spiralPath, spiralPoint } from '../../shared/spiral';

/** What can be done to a section from the outline (Bauprompt section 8:
 * insert, rename, move the boundary, merge neighbours). */
export type SectionAction = 'promote' | 'demote' | 'earlier' | 'later' | 'merge';

export interface OutlineRow {
  section: HierarchySection;
  depth: number;
  /** A section before it at the same depth under the same parent --
   * the one a merge joins it onto. */
  hasPreviousSibling: boolean;
}

/** Muted, distinct hues for the top-level sections on the roll (the
 * RNA reference's coloured stretches); deeper sections share their
 * top-level section's colour and show as boundary points. */
const SECTION_COLORS = ['#c2410c', '#0f766e', '#7c3aed', '#b45309', '#1d4ed8', '#be185d'];

/** Gliederung: the roll (the whole sequence as one wound track, its
 * sections coloured, their starts as dark points, the current position
 * as a ring) above the table of contents. Both show the same outline as
 * the page -- the hierarchy the server builds from the heading paragraphs. */
@Component({
  selector: 'app-outline-panel',
  standalone: true,
  imports: [MatIconModule],
  templateUrl: './outline-panel.component.html',
  styleUrl: './outline-panel.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class OutlinePanelComponent {
  readonly sections = input<HierarchySection[]>([]);
  /** Sequence length in its own unit (ms for video). */
  readonly length = input(0);
  /** The playhead, in the same unit. */
  readonly position = input(0);
  /** The section the caret is in (its heading's tag id), if any. */
  readonly activeTagId = input<string | null>(null);
  readonly levelNames = input<Record<string, string>>({});
  readonly editable = input(true);

  readonly openSection = output<HierarchySection>();
  readonly sectionAction = output<{ action: SectionAction; section: HierarchySection }>();
  readonly seek = output<number>();
  readonly renameLevel = output<{ level: number; name: string }>();

  protected readonly size = ROLL_GEOMETRY.size;
  protected readonly namesOpen = signal(false);

  protected readonly rows = computed<OutlineRow[]>(() => {
    const sections = this.sections();
    const depth: number[] = [];
    const siblings = new Map<number | null, number>();
    return sections.map((section, i) => {
      depth[i] = section.parent_index === null ? 0 : depth[section.parent_index] + 1;
      const seen = siblings.get(section.parent_index) ?? 0;
      siblings.set(section.parent_index, seen + 1);
      return { section, depth: depth[i], hasPreviousSibling: seen > 0 };
    });
  });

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

  /** Levels in use plus the next deeper one, at least 1..4 -- the ones
   * worth naming. */
  protected readonly namedLevels = computed<number[]>(() => {
    const deepest = Math.max(4, ...this.sections().map((s) => s.level + 1));
    return Array.from({ length: Math.min(9, deepest) }, (_, i) => i + 1);
  });

  // ---- the roll ----

  private fraction(at: number): number {
    const length = this.length();
    return length > 0 ? Math.min(1, Math.max(0, at / length)) : 0;
  }

  protected readonly trackPath = spiralPath(0, 1);

  /** One coloured stretch per top-level section, plus the active
   * (deepest) section drawn over it. */
  protected readonly stretches = computed(() => {
    const sections = this.sections();
    const roots = sections.map((s, i) => ({ s, i })).filter(({ s }) => s.parent_index === null);
    return roots
      .filter(({ s }) => s.end > s.start)
      .map(({ s, i }, n) => ({
        index: i,
        d: spiralPath(this.fraction(s.start), this.fraction(s.end)),
        color: SECTION_COLORS[n % SECTION_COLORS.length],
        label: this.label(s),
      }));
  });

  protected readonly activeStretch = computed(() => {
    const index = this.activeIndex();
    const s = index >= 0 ? this.sections()[index] : null;
    return s && s.end > s.start ? spiralPath(this.fraction(s.start), this.fraction(s.end)) : null;
  });

  /** A dark point where each section starts -- larger for top-level ones. */
  protected readonly boundaries = computed(() =>
    this.sections().map((s, i) => ({ index: i, ...spiralPoint(this.fraction(s.start)), root: s.parent_index === null, label: this.label(s) })),
  );

  protected readonly startPoint = spiralPoint(0);
  protected readonly endPoint = spiralPoint(1);
  protected readonly positionPoint = computed(() => spiralPoint(this.fraction(this.position())));

  protected onRollClick(event: MouseEvent): void {
    const svg = event.currentTarget as SVGSVGElement;
    const box = svg.getBoundingClientRect();
    if (box.width <= 0 || this.length() <= 0) {
      return;
    }
    const x = ((event.clientX - box.left) / box.width) * this.size;
    const y = ((event.clientY - box.top) / box.height) * this.size;
    this.seek.emit(Math.round(spiralFraction(x, y) * this.length()));
  }

  // ---- the table of contents ----

  protected label(s: HierarchySection): string {
    const name = s.level_name ? `${s.level_name} ` : '';
    return `${name}${s.address}  ${s.title.trim() || '(ohne Titel)'}`;
  }

  protected time(ms: number): string {
    const total = Math.max(0, Math.round(ms / 1000));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const sec = String(total % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
  }

  protected act(event: Event, action: SectionAction, section: HierarchySection): void {
    event.stopPropagation();
    this.sectionAction.emit({ action, section });
  }

  protected onLevelName(level: number, event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    if ((this.levelNames()[String(level)] ?? '') !== value.trim()) {
      this.renameLevel.emit({ level, name: value });
    }
  }
}
