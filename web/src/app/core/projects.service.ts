import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { Project, ProjectMember } from './models';

@Injectable({ providedIn: 'root' })
export class ProjectsService {
  constructor(private readonly http: HttpClient) {}

  list(): Promise<Project[]> {
    return firstValueFrom(this.http.get<Project[]>(`${API_BASE}/projects`));
  }

  get(projectId: string): Promise<Project> {
    return firstValueFrom(this.http.get<Project>(`${API_BASE}/projects/${projectId}`));
  }

  create(name: string, kind = 'movie'): Promise<Project> {
    return firstValueFrom(this.http.post<Project>(`${API_BASE}/projects`, { name, kind }));
  }

  rename(projectId: string, name: string): Promise<Project> {
    return firstValueFrom(this.http.patch<Project>(`${API_BASE}/projects/${projectId}`, { name }));
  }

  /** Only an empty one (409 otherwise). */
  delete(projectId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/projects/${projectId}`));
  }

  members(projectId: string): Promise<ProjectMember[]> {
    return firstValueFrom(this.http.get<ProjectMember[]>(`${API_BASE}/projects/${projectId}/members`));
  }

  addMember(projectId: string, email: string, role: string): Promise<ProjectMember> {
    return firstValueFrom(
      this.http.post<ProjectMember>(`${API_BASE}/projects/${projectId}/members`, { email, role }),
    );
  }
}
