import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, OnDestroy, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AnalysisService } from '../../core/analysis.service';
import { EventsService } from '../../core/events.service';
import { DocumentSummary, Project, SourceAsset } from '../../core/models';
import { kindOf, KindsService } from '../../core/kinds';
import { ProjectsService } from '../../core/projects.service';
import { SequencesService } from '../../core/sequences.service';
import { SourcesService } from '../../core/sources.service';
import { DialogsService, failure } from '../../shared/dialogs';
import { percent, usedShare } from '../../shared/clips';
import { spiralPicture, SpiralGeometry } from '../../shared/spiral';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';

type SortBy = 'changed' | 'title' | 'length';

/** "1:02:05", "4:05". */
export function duration(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

/** A project: its documents, and the raw sequences they refer to. */
@Component({
  selector: 'app-atlas',
  standalone: true,
  imports: [DatePipe, FormsModule, MatButtonModule, MatIconModule, MatMenuModule, MatProgressBarModule, RouterLink, SpiralRollComponent],
  templateUrl: './atlas.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './atlas.component.scss',
})
export class AtlasComponent implements OnDestroy {
  private readonly router = inject(Router);
  private readonly projectsService = inject(ProjectsService);
  private readonly sourcesService = inject(SourcesService);
  private readonly sequencesService = inject(SequencesService);
  private readonly analysisService = inject(AnalysisService);
  private readonly dialogs = inject(DialogsService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly kinds = inject(KindsService);

  protected readonly projectId = inject(ActivatedRoute).snapshot.paramMap.get('id')!;
  protected readonly project = signal<Project | null>(null);
  protected readonly sources = signal<SourceAsset[]>([]);
  protected readonly documents = signal<DocumentSummary[] | null>(null);
  protected readonly failed = signal(false);
  protected readonly uploading = signal(false);
  /** Analyses under way: source id -> 0..1. */
  protected readonly progress = signal<Record<string, number>>({});
  protected readonly search = signal('');
  protected readonly sortBy = signal<SortBy>('changed');

  protected readonly kind = computed(() => kindOf(this.project()?.kind ?? 'movie'));
  protected readonly films = computed(() => (this.project()?.kind ?? 'movie') === 'movie');
  protected readonly canEdit = computed(() => (this.project()?.role ?? 'reader') !== 'reader');
  protected readonly readySources = computed(() => this.sources().filter((s) => s.status === 'ready'));
  protected readonly shown = computed(() => {
    const words = this.search().toLowerCase().split(/\s+/).filter(Boolean);
    const found = (this.documents() ?? []).filter((d) => words.every((w) => d.title.toLowerCase().includes(w)));
    const by = this.sortBy();
    return found.sort((a, b) =>
      by === 'title' ? a.title.localeCompare(b.title, 'de', { numeric: true })
        : by === 'length' ? b.length - a.length
          : (b.changed_at ?? '').localeCompare(a.changed_at ?? ''));
  });

  protected readonly duration = duration;

  private readonly events = inject(EventsService).events$.subscribe((event) => {
    if (event['entityType'] === 'analysis_run') {
      void this.onAnalysisEvent(event['payload'] as { source_id: string; status?: string; progress?: number });
    }
  });

  constructor() {
    void this.kinds.load();
    void this.reload();
  }

  ngOnDestroy(): void {
    this.events.unsubscribe();
  }

  protected async reload(): Promise<void> {
    try {
      const [project, sources, documents] = await Promise.all([
        this.projectsService.get(this.projectId),
        this.sourcesService.list(this.projectId),
        this.sequencesService.list(this.projectId),
      ]);
      this.project.set(project);
      this.sources.set(sources);
      this.documents.set(documents);
      this.failed.set(false);
    } catch {
      this.failed.set(true);
    }
  }

  private async onAnalysisEvent(payload: { source_id: string; status?: string; progress?: number }): Promise<void> {
    if (!this.sources().some((s) => s.id === payload.source_id)) {
      return;
    }
    const done = payload.status === 'ready' || payload.status === 'failed';
    this.progress.update(({ [payload.source_id]: _, ...others }) => (done ? others : { ...others, [payload.source_id]: payload.progress ?? 0 }));
    if (done) {
      // (the analysis may have made a document)
      await this.reload();
    }
  }

  // ---- documents ----

  protected async newDocument(sourceId: string | null = null): Promise<void> {
    const taken = (this.documents() ?? []).map((d) => d.title);
    const answer = await this.dialogs.newDocument({ sources: this.readySources(), sourceId, taken });
    if (answer) {
      await this.run('Anlegen', () => this.sequencesService.createFromSource(this.projectId, answer.title, answer.sourceId));
    }
  }

  /** The raw sequence as the automatic analysis suggests it, in one click. */
  protected async defaultDocument(source: SourceAsset): Promise<void> {
    await this.run('Anlegen', async () => {
      const document = await this.sequencesService.createDefault(source.id);
      if (document) {
        this.snackBar.open(`„${document.title}“ angelegt`, 'OK', { duration: 4000 });
      } else {
        this.progress.update((p) => ({ ...p, [source.id]: 0 }));
        this.snackBar.open('Wird zuerst analysiert; das Dokument entsteht danach von selbst.', 'OK', { duration: 8000 });
      }
    });
  }

  protected async renameDocument(document: DocumentSummary): Promise<void> {
    const title = await this.dialogs.text({ title: 'Dokument umbenennen', label: 'Titel', value: document.title, action: 'Umbenennen' });
    if (title && title !== document.title) {
      await this.run('Umbenennen', () => this.sequencesService.updateSequence(document.id, { title }));
    }
  }

  protected async copyDocument(document: DocumentSummary): Promise<void> {
    const title = await this.dialogs.text({ title: 'Dokument kopieren', label: 'Titel der Kopie', value: `${document.title} (Kopie)`, action: 'Kopieren' });
    if (title) {
      await this.run('Kopieren', () => this.sequencesService.copy(document.id, title));
    }
  }

  protected async deleteDocument(document: DocumentSummary): Promise<void> {
    const sure = await this.dialogs.confirm({
      title: 'Dokument löschen?',
      message: `„${document.title}“ wird mit seinem ganzen Verlauf endgültig gelöscht. Die Rohsequenzen bleiben erhalten.`,
      action: 'Löschen',
    });
    if (!sure || !(await this.run('Löschen', () => this.sequencesService.delete(document.id)))) {
      return;
    }
    const unused = this.sources().filter((s) => document.source_ids.includes(s.id) && !this.isUsed(s));
    if (unused.length) {
      const names = unused.map((s) => `„${s.original_filename}“`).join(', ');
      this.snackBar.open(`Gelöscht. ${names} wird jetzt von keinem Dokument mehr verwendet.`, 'OK', { duration: 8000 });
    }
  }

  /** The card's spiral picture -- precomputed by the worker from the
   * motion image of the first raw sequence the document shows. Null while
   * there is none: the card then shows the bare track. */
  protected pictureUrl(sourceId: string | undefined): string | null {
    const source = this.sources().find((s) => s.id === sourceId);
    const picture = source ? spiralPicture(source.derivatives) : null;
    return source && picture ? this.sourcesService.derivativeUrl(source.id, picture.id) : null;
  }

  protected pictureGeometry(sourceId: string | undefined): SpiralGeometry | null {
    const source = this.sources().find((s) => s.id === sourceId);
    return source ? (spiralPicture(source.derivatives)?.geometry ?? null) : null;
  }

  // ---- raw sequences ----

  protected isUsed(source: SourceAsset): boolean {
    return !!source.documents?.length;
  }

  protected usedIn(source: SourceAsset): string {
    return (source.documents ?? []).map((d) => d.title).join(', ');
  }

  protected usage(source: SourceAsset): string {
    return percent(usedShare(source.used_ranges, source.length));
  }

  protected isBusy(source: SourceAsset): boolean {
    return source.id in this.progress();
  }

  protected async onFileSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) {
      return;
    }
    this.uploading.set(true);
    await this.run('Hochladen', async () => {
      const source = await this.sourcesService.upload(this.projectId, file);
      await this.analysisService.start(source.id);
      this.progress.update((p) => ({ ...p, [source.id]: 0 }));
    });
    this.uploading.set(false);
  }

  protected async analyse(source: SourceAsset): Promise<void> {
    await this.run('Analyse', async () => {
      await this.analysisService.start(source.id);
      this.progress.update((p) => ({ ...p, [source.id]: 0 }));
    });
  }

  protected async deleteSource(source: SourceAsset): Promise<void> {
    const sure = await this.dialogs.confirm({
      title: 'Rohsequenz löschen?',
      message: `„${source.original_filename}“ wird von keinem Dokument verwendet. Das Video und alle daraus berechneten Bilder werden endgültig gelöscht.`,
      action: 'Löschen',
    });
    if (sure) {
      await this.run('Löschen', () => this.sourcesService.delete(source.id));
    }
  }

  // ---- the project ----

  protected async showMembers(): Promise<void> {
    const project = this.project();
    if (!project) {
      return;
    }
    await this.dialogs.members({ projectId: project.id, projectName: project.name, role: project.role });
    // one's own rights may have changed, or the project's admins
    try {
      this.project.set(await this.projectsService.get(project.id));
    } catch {
      // no longer a member: the list of projects
      void this.router.navigateByUrl('/projects');
    }
  }

  protected async renameProject(): Promise<void> {
    const project = this.project();
    const name = project && (await this.dialogs.text({ title: 'Projekt umbenennen', label: 'Name', value: project.name, action: 'Umbenennen' }));
    if (project && name && name !== project.name) {
      await this.run('Umbenennen', () => this.projectsService.rename(project.id, name));
    }
  }

  protected async deleteProject(): Promise<void> {
    const project = this.project();
    if (project && (await this.dialogs.confirm({ title: 'Projekt löschen?', message: `Das leere Projekt „${project.name}“ wird gelöscht.`, action: 'Löschen' }))) {
      try {
        await this.projectsService.delete(project.id);
        await this.router.navigate(['/projects']);
      } catch (error) {
        this.snackBar.open(failure('Löschen', error), 'OK', { duration: 8000 });
        await this.reload();
      }
    }
  }

  /** Runs a change, tells when it failed, and shows what is there now. */
  private async run(what: string, action: () => Promise<unknown>): Promise<boolean> {
    let ok = true;
    try {
      await action();
    } catch (error) {
      ok = false;
      this.snackBar.open(failure(what, error), 'OK', { duration: 8000 });
    }
    await this.reload();
    return ok;
  }
}
