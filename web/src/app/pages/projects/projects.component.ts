import { Component, signal, ChangeDetectionStrategy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { RouterLink } from '@angular/router';
import { Project } from '../../core/models';
import { ProjectsService } from '../../core/projects.service';

@Component({
  selector: 'app-projects',
  standalone: true,
  imports: [FormsModule, MatCardModule, MatButtonModule, MatIconModule, MatFormFieldModule, MatInputModule, RouterLink],
  templateUrl: './projects.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './projects.component.scss',
})
export class ProjectsComponent {
  protected readonly projects = signal<Project[]>([]);
  protected readonly newProjectName = signal('');
  protected readonly creating = signal(false);

  constructor(private readonly projectsService: ProjectsService) {
    void this.reload();
  }

  private async reload(): Promise<void> {
    this.projects.set(await this.projectsService.list());
  }

  protected async createProject(): Promise<void> {
    const name = this.newProjectName().trim();
    if (!name) {
      return;
    }
    this.creating.set(true);
    try {
      await this.projectsService.create(name);
      this.newProjectName.set('');
      await this.reload();
    } finally {
      this.creating.set(false);
    }
  }
}
