import { DecimalPipe } from '@angular/common';
import { Component, computed, OnDestroy, signal, ChangeDetectionStrategy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ActivatedRoute, Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { AnalysisService } from '../../core/analysis.service';
import { EventsService } from '../../core/events.service';
import { Project, Sequence, SourceAsset } from '../../core/models';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { paragraphStarts, spiralPictureId } from '../../shared/spiral';
import { ProjectsService } from '../../core/projects.service';
import { SequencesService } from '../../core/sequences.service';
import { SourcesService } from '../../core/sources.service';

interface SequenceCard {
  sequence: Sequence;
  lengthMs: number;
  /** Positions where paragraphs start. */
  paragraphs: number[];
}

function toCard(sequence: Sequence): SequenceCard {
  const revision = sequence.current_revision;
  return { sequence, lengthMs: revision?.length ?? 0, paragraphs: paragraphStarts(revision?.tags ?? []) };
}

@Component({
  selector: 'app-atlas',
  standalone: true,
  imports: [SpiralRollComponent, 
    DecimalPipe,
    FormsModule,
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatChipsModule,
    MatProgressBarModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  templateUrl: './atlas.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './atlas.component.scss',
})
export class AtlasComponent implements OnDestroy {
  protected readonly projectId: string;
  protected readonly project = signal<Project | null>(null);
  protected readonly sources = signal<SourceAsset[]>([]);
  protected readonly sequenceCards = signal<SequenceCard[]>([]);
  protected readonly uploading = signal(false);
  protected readonly uploadError = signal<string | null>(null);

  /** source ids that already have a sequence built from them, so the
   * "Sequenz erstellen" action only shows up where it still makes sense. */
  protected readonly sourcesWithSequence = computed(
    () => new Set(this.sequenceCards().map((c) => c.sequence.current_revision?.placements[0]?.source_id)),
  );

  private readonly eventsSub: Subscription;

  constructor(
    route: ActivatedRoute,
    private readonly router: Router,
    private readonly projectsService: ProjectsService,
    private readonly sourcesService: SourcesService,
    private readonly sequencesService: SequencesService,
    private readonly analysisService: AnalysisService,
    private readonly events: EventsService,
  ) {
    this.projectId = route.snapshot.paramMap.get('id')!;
    void this.reload();

    this.eventsSub = this.events.events$.subscribe((event) => {
      if (event['entityType'] === 'analysis_run') {
        void this.onAnalysisEvent(event['payload'] as { id: string; source_id: string; status: string });
      }
    });
  }

  ngOnDestroy(): void {
    this.eventsSub.unsubscribe();
  }

  private async reload(): Promise<void> {
    const [project, sources, sequences] = await Promise.all([
      this.projectsService.get(this.projectId),
      this.sourcesService.list(this.projectId),
      this.sequencesService.list(this.projectId),
    ]);
    this.project.set(project);
    this.sources.set(sources);

    const full = await Promise.all(sequences.map((s) => this.sequencesService.get(s.id)));
    this.sequenceCards.set(full.map(toCard));
  }

  private async onAnalysisEvent(payload: { id: string; source_id: string; status: string }): Promise<void> {
    if (!this.sources().some((s) => s.id === payload.source_id)) {
      return;
    }
    if (payload.status === 'ready' || payload.status === 'failed') {
      const refreshed = await this.sourcesService.get(payload.source_id);
      this.sources.update((list) => list.map((s) => (s.id === refreshed.id ? refreshed : s)));
    }
  }

  protected async onFileSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) {
      return;
    }
    this.uploading.set(true);
    this.uploadError.set(null);
    try {
      const source = await this.sourcesService.upload(this.projectId, file);
      this.sources.update((list) => [...list, source]);
      await this.analysisService.start(source.id);
    } catch {
      this.uploadError.set('Upload fehlgeschlagen.');
    } finally {
      this.uploading.set(false);
    }
  }

  protected async createSequence(source: SourceAsset): Promise<void> {
    const sequence = await this.sequencesService.createFromSource(this.projectId, source.original_filename, source.id);
    this.sequenceCards.update((list) => [...list, toCard(sequence)]);
  }

  protected openSequence(sequenceId: string): void {
    void this.router.navigate(['/projects', this.projectId, 'sequences', sequenceId]);
  }

  /** The card's spiral picture -- precomputed by the worker from the
   * motion image of the source its first placement shows. Null while
   * analysis hasn't produced one: the card then shows the bare track. */
  protected pictureUrlFor(sequence: Sequence): string | null {
    const sourceId = sequence.current_revision?.placements[0]?.source_id;
    const source = this.sources().find((s) => s.id === sourceId);
    const id = source ? spiralPictureId(source.derivatives) : null;
    return source && id ? this.sourcesService.derivativeUrl(source.id, id) : null;
  }
}
