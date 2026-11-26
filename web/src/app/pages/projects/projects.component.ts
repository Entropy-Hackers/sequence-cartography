import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { byKind, kindOf, KindsService } from '../../core/kinds';
import { Project } from '../../core/models';
import { ProjectsService } from '../../core/projects.service';
import { SourcesService } from '../../core/sources.service';
import { WorkEntry, WorksService } from '../../core/works.service';
import { spiralPictureId } from '../../shared/spiral';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { DialogsService, failure } from '../../shared/dialogs';

/** "2 Dokumente · 1 Rohsequenz", "9 Musikstücke", or "leer". */
export function contentsOf(project: Project, works = 0): string {
  if (project.kind && project.kind !== 'movie' && works) {
    const kind = kindOf(project.kind);
    return `${works} ${works === 1 ? kind.one : kind.many}`;
  }
  const parts = [
    project.documents ? `${project.documents} ${project.documents === 1 ? 'Dokument' : 'Dokumente'}` : '',
    project.raw_sequences ? `${project.raw_sequences} ${project.raw_sequences === 1 ? 'Rohsequenz' : 'Rohsequenzen'}` : '',
  ].filter(Boolean);
  return parts.join(' · ') || 'leer';
}

@Component({
  selector: 'app-projects',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatMenuModule, RouterLink, SpiralRollComponent],
  templateUrl: './projects.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './projects.component.scss',
})
export class ProjectsComponent {
  private readonly projectsService = inject(ProjectsService);
  private readonly dialogs = inject(DialogsService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly router = inject(Router);
  private readonly sources = inject(SourcesService);
  private readonly works = inject(WorksService);
  private readonly kinds = inject(KindsService);

  /** Null until loaded. */
  protected readonly projects = signal<Project[] | null>(null);
  protected readonly failed = signal(false);
  /** The sequences of other data than film, which every project of their kind shows. */
  private readonly entries = signal<WorkEntry[]>([]);
  protected readonly kindOf = kindOf;

  constructor() {
    void this.reload();
  }

  protected async reload(): Promise<void> {
    void this.works.list().then((all) => this.entries.set(all), () => this.entries.set([]));
    try {
      const [projects] = await Promise.all([this.projectsService.list(), this.kinds.load()]);
      this.projects.set(byKind(projects));
      this.failed.set(false);
    } catch {
      this.failed.set(true);
    }
  }

  private worksOf(project: Project): WorkEntry[] {
    return project.kind === 'movie' ? [] : this.entries().filter((w) => w.kind === project.kind);
  }

  protected contentsOf(project: Project): string {
    return contentsOf(project, this.worksOf(project).length);
  }

  /** Up to four spirals of what is in it. */
  protected spirals(project: Project): string[] {
    const works = this.worksOf(project);
    if (works.length) {
      return works.slice(0, 4).map((w) => this.works.icon(w));
    }
    return (project.previews ?? []).filter((d) => spiralPictureId([d]) === d.id).map((d) => `roll:${this.sources.derivativeUrl(d.source_id, d.id)}`);
  }

  protected isEmpty(project: Project): boolean {
    return !project.documents && !project.raw_sequences && !this.worksOf(project).length;
  }

  /** Why it can't be deleted, or null if it can. */
  protected undeletable(project: Project): string | null {
    if (project.role !== 'owner') {
      return 'nur der Eigentümer';
    }
    return this.isEmpty(project) ? null : 'nicht leer';
  }

  protected async create(): Promise<void> {
    const name = await this.dialogs.text({ title: 'Neues Projekt', label: 'Name', value: '', action: 'Anlegen' });
    if (name) {
      await this.run('Anlegen', async () => {
        const project = await this.projectsService.create(name);
        await this.router.navigate(['/projects', project.id]);
      });
    }
  }

  protected async rename(project: Project): Promise<void> {
    const name = await this.dialogs.text({ title: 'Projekt umbenennen', label: 'Name', value: project.name, action: 'Umbenennen' });
    if (name && name !== project.name) {
      await this.run('Umbenennen', () => this.projectsService.rename(project.id, name));
    }
  }

  protected async delete(project: Project): Promise<void> {
    if (await this.dialogs.confirm({ title: 'Projekt löschen?', message: `Das leere Projekt „${project.name}“ wird gelöscht.`, action: 'Löschen' })) {
      await this.run('Löschen', () => this.projectsService.delete(project.id));
    }
  }

  private async run(what: string, action: () => Promise<unknown>): Promise<void> {
    try {
      await action();
    } catch (error) {
      this.snackBar.open(failure(what, error), 'OK', { duration: 8000 });
    }
    await this.reload();
  }
}
