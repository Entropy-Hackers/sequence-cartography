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

  create(name: string): Promise<Project> {
    return firstValueFrom(this.http.post<Project>(`${API_BASE}/projects`, { name }));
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
