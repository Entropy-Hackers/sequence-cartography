import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { AnalysisRun } from './models';

@Injectable({ providedIn: 'root' })
export class AnalysisService {
  constructor(private readonly http: HttpClient) {}

  start(sourceId: string, params: Record<string, unknown> = {}): Promise<AnalysisRun> {
    return firstValueFrom(this.http.post<AnalysisRun>(`${API_BASE}/sources/${sourceId}/analyze`, { params }));
  }

  get(runId: string): Promise<AnalysisRun> {
    return firstValueFrom(this.http.get<AnalysisRun>(`${API_BASE}/analysis-runs/${runId}`));
  }

  listForSource(sourceId: string): Promise<AnalysisRun[]> {
    return firstValueFrom(this.http.get<AnalysisRun[]>(`${API_BASE}/sources/${sourceId}/analysis-runs`));
  }
}
