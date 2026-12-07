import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { byKind, kindOf, KindsService } from '../../core/kinds';
import { Project, ROLE_NAMES } from '../../core/models';
import { ProjectsService } from '../../core/projects.service';
import { SourcesService } from '../../core/sources.service';
import { spiralPicture, SpiralGeometry } from '../../shared/spiral';
import { SpiralRollComponent } from '../../shared/spiral-roll.component';
import { DialogsService, failure } from '../../shared/dialogs';

/** "2 Dokumente · 1 Rohsequenz", or "leer". */
export function contentsOf(project: Project): string {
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
  private readonly kinds = inject(KindsService);

  /** Null until loaded. */
  protected readonly projects = signal<Project[] | null>(null);
  protected readonly failed = signal(false);
  protected readonly kindOf = kindOf;
  protected readonly roleNames = ROLE_NAMES;

  constructor() {
    void this.reload();
  }

  protected async reload(): Promise<void> {
    try {
      const [projects] = await Promise.all([this.projectsService.list(), this.kinds.load()]);
      this.projects.set(byKind(projects));
      this.failed.set(false);
    } catch {
      this.failed.set(true);
    }
  }

  protected contentsOf(project: Project): string {
    return contentsOf(project);
  }

  /** Up to four spirals of what is in it: the one by length of each raw
   * sequence, else its six-winding one. */
  protected spirals(project: Project): { url: string; geometry: SpiralGeometry }[] {
    const bySource = new Map<string, { url: string; geometry: SpiralGeometry }>();
    for (const d of project.previews ?? []) {
      const picture = spiralPicture(project.previews.filter((x) => x.source_id === d.source_id));
      if (picture && !bySource.has(d.source_id)) {
        bySource.set(d.source_id, { url: this.sources.derivativeUrl(d.source_id, picture.id), geometry: picture.geometry });
      }
    }
    return [...bySource.values()].slice(0, 4);
  }

  protected isEmpty(project: Project): boolean {
    return !project.documents && !project.raw_sequences;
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

  /** Who is in it with which rights: a project admin changes them. */
  protected async showMembers(project: Project): Promise<void> {
    await this.dialogs.members({ projectId: project.id, projectName: project.name, role: project.role });
    await this.reload(); // one's own rights or the admins may have changed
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
