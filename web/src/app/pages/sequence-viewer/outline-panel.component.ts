import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { HierarchySection } from '../../core/models';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';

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

/** Gliederung: the roll (the whole sequence as one wound track showing
 * its motion picture, its paragraphs and chapters as spaces in the track, the current
 * position as a ring) above the table of contents. Both show the same
 * outline as the page -- the hierarchy the server builds from the heading
 * paragraphs. */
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
  readonly levelNames = input<Record<string, string>>({});
  readonly editable = input(true);
  /** The source's precomputed spiral picture, if there is one. */
  readonly pictureUrl = input<string | null>(null);

  readonly openSection = output<HierarchySection>();
  readonly sectionAction = output<{ action: SectionAction; section: HierarchySection }>();
  readonly seek = output<number>();
  readonly renameLevel = output<{ level: number; name: string }>();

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

  // ---- the table of contents ----

  protected label(s: HierarchySection): string {
    const name = s.level_name ? `${s.level_name} ` : '';
    return `${name}${s.address}  ${s.title.trim() || '(ohne Titel)'}`;
  }

  protected readonly sectionLabel = (s: HierarchySection): string => this.label(s);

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
