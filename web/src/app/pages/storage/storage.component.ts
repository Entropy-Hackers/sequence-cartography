import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { RawSequenceUsage, StorageReport } from '../../core/models';
import { SourcesService } from '../../core/sources.service';
import { percent, usedShare } from '../../shared/clips';
import { DialogsService, failure } from '../../shared/dialogs';

/** "1,4 GB", "12 MB", "3 KB". */
export function bytes(n: number): string {
  if (n < 1000) {
    return `${n} B`;
  }
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = n;
  let unit = -1;
  do {
    value /= 1000;
    unit++;
  } while (Math.round(value) >= 1000 && unit < units.length - 1);
  return `${value.toLocaleString('de', { maximumFractionDigits: value < 10 ? 1 : 0 })} ${units[unit]}`;
}

export interface UsageRow extends RawSequenceUsage {
  project: string;
  size: number;
  canEdit: boolean;
  /** How much of it documents show, "87 %". */
  share: string;
  /** No document refers to it. */
  unused: boolean;
}

/** What the projects take up, and tidying up: raw sequences no document
 * refers to, and leftovers of earlier analyses. Nothing is deleted unasked. */
@Component({
  selector: 'app-storage',
  standalone: true,
  imports: [MatButtonModule, MatCheckboxModule, MatIconModule, RouterLink],
  templateUrl: './storage.component.html',
  styleUrl: './storage.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class StorageComponent {
  private readonly sources = inject(SourcesService);
  private readonly dialogs = inject(DialogsService);
  private readonly snackBar = inject(MatSnackBar);

  protected readonly report = signal<StorageReport | null>(null);
  protected readonly failed = signal(false);
  protected readonly busy = signal(false);
  protected readonly onlyTidy = signal(false);
  protected readonly selected = signal<ReadonlySet<string>>(new Set());
  protected readonly bytes = bytes;

  protected readonly rows = computed<UsageRow[]>(() => {
    const report = this.report();
    if (!report) {
      return [];
    }
    const projects = new Map(report.projects.map((p) => [p.id, p]));
    return report.raw_sequences
      .map((r) => ({
        ...r,
        project: projects.get(r.project_id)?.name ?? '',
        size: r.original + r.pictures + r.leftovers,
        canEdit: (projects.get(r.project_id)?.role ?? 'reader') !== 'reader',
        share: percent(usedShare(r.used_ranges, r.length)),
        unused: r.documents.length === 0,
      }))
      .sort((a, b) => b.size - a.size);
  });
  protected readonly shown = computed(() => (this.onlyTidy() ? this.rows().filter((r) => r.unused || r.leftovers > 0) : this.rows()));
  protected readonly largest = computed(() => Math.max(1, ...this.rows().map((r) => r.size)));
  protected readonly chosen = computed(() => this.rows().filter((r) => this.selected().has(r.id)));
  protected readonly withLeftovers = computed(() => this.rows().filter((r) => r.leftovers > 0 && r.canEdit));
  protected readonly leftovers = computed(() => this.withLeftovers().reduce((sum, r) => sum + r.leftovers, 0));
  protected readonly manyVersions = computed(() => (this.report()?.documents ?? []).filter((d) => d.versions > 1).slice(0, 10));

  constructor() {
    void this.reload();
  }

  protected async reload(): Promise<void> {
    try {
      this.report.set(await this.sources.storage());
      this.failed.set(false);
      const deletable = new Set(this.rows().filter((r) => r.unused && r.canEdit).map((r) => r.id));
      this.selected.update((s) => new Set([...s].filter((id) => deletable.has(id))));
    } catch {
      this.failed.set(true);
    }
  }

  protected toggle(row: UsageRow): void {
    this.selected.update((s) => {
      const next = new Set(s);
      if (!next.delete(row.id)) {
        next.add(row.id);
      }
      return next;
    });
  }

  protected usedIn(row: UsageRow): string {
    return row.documents.map((d) => d.title).join(', ');
  }

  /** What deleting frees: nothing for files another one has too. */
  protected freed(rows: UsageRow[]): number {
    return rows.reduce((sum, r) => sum + (r.shared ? 0 : r.size), 0);
  }

  protected async deleteChosen(): Promise<void> {
    const chosen = this.chosen();
    const names = chosen.slice(0, 5).map((r) => `„${r.filename}“`).join(', ') + (chosen.length > 5 ? ` und ${chosen.length - 5} weitere` : '');
    const sure = await this.dialogs.confirm({
      title: chosen.length === 1 ? 'Rohsequenz löschen?' : `${chosen.length} Rohsequenzen löschen?`,
      message: `${names}: Videos und alle daraus berechneten Bilder werden endgültig gelöscht. Frei werden ${bytes(this.freed(chosen))}.`,
      action: 'Löschen',
    });
    if (sure) {
      await this.each('Löschen', chosen, (r) => this.sources.delete(r.id));
    }
  }

  protected async tidy(): Promise<void> {
    const rows = this.withLeftovers();
    const sure = await this.dialogs.confirm({
      title: 'Reste löschen?',
      message: `${bytes(this.leftovers())} Bilder früherer Analysen und Clip-Bearbeitungen, die nichts mehr verwendet. Rohsequenzen und Dokumente bleiben, wie sie sind.`,
      action: 'Löschen',
    });
    if (sure) {
      await this.each('Aufräumen', rows, (r) => this.sources.tidy(r.id));
    }
  }

  /** One after the other, going on after a failure; then what is there now. */
  private async each(what: string, rows: UsageRow[], action: (row: UsageRow) => Promise<unknown>): Promise<void> {
    const before = this.report()?.total ?? 0;
    this.busy.set(true);
    let problem: string | null = null;
    for (const row of rows) {
      try {
        await action(row);
      } catch (error) {
        problem ??= failure(`${what} von „${row.filename}“`, error);
      }
    }
    await this.reload();
    this.busy.set(false);
    this.snackBar.open(problem ?? `${bytes(Math.max(0, before - (this.report()?.total ?? 0)))} frei geworden`, 'OK', { duration: 8000 });
  }
}
