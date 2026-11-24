import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { AuthService } from './auth.service';
import { AnalysisRun, SourceAsset, StorageReport } from './models';

@Injectable({ providedIn: 'root' })
export class SourcesService {
  constructor(
    private readonly http: HttpClient,
    private readonly auth: AuthService,
  ) {}

  list(projectId: string): Promise<SourceAsset[]> {
    return firstValueFrom(this.http.get<SourceAsset[]>(`${API_BASE}/projects/${projectId}/sources`));
  }

  get(sourceId: string): Promise<SourceAsset> {
    return firstValueFrom(this.http.get<SourceAsset>(`${API_BASE}/sources/${sourceId}`));
  }

  /** Only one no document refers to (409 otherwise), with its files. */
  delete(sourceId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/sources/${sourceId}`));
  }

  storage(): Promise<StorageReport> {
    return firstValueFrom(this.http.get<StorageReport>(`${API_BASE}/storage`));
  }

  /** Deletes the leftovers of earlier analyses and clip edits. */
  tidy(sourceId: string): Promise<{ freed: number }> {
    return firstValueFrom(this.http.post<{ freed: number }>(`${API_BASE}/sources/${sourceId}/tidy`, {}));
  }

  upload(projectId: string, file: File): Promise<SourceAsset> {
    const form = new FormData();
    form.append('file', file, file.name);
    return firstValueFrom(this.http.post<SourceAsset>(`${API_BASE}/projects/${projectId}/sources`, form));
  }

  /** Splits the clip containing `atMs` in two; the worker re-renders both
   * halves' OM images. Returns the queued AnalysisRun to poll. */
  splitClip(sourceId: string, atMs: number): Promise<AnalysisRun> {
    return firstValueFrom(this.http.post<AnalysisRun>(`${API_BASE}/sources/${sourceId}/clips/split`, { at_ms: atMs }));
  }

  /** Joins the two clips meeting exactly at `atMs` into one. */
  joinClips(sourceId: string, atMs: number): Promise<AnalysisRun> {
    return firstValueFrom(this.http.post<AnalysisRun>(`${API_BASE}/sources/${sourceId}/clips/join`, { at_ms: atMs }));
  }

  /** A <video>/<img> element can't send an Authorization header, so the
   * token rides along as a query param -- the same mechanism GET /events
   * already needs for EventSource, accepted by the same JWT config. */
  fileUrl(sourceId: string): string {
    return `${API_BASE}/sources/${sourceId}/file?token=${encodeURIComponent(this.auth.token() ?? '')}`;
  }

  /** `displayHeight`: the device pixels an image is shown at -- the API
   * then sends a copy that high (one of SCALED_HEIGHTS) instead of the
   * full-size OM image (up to 40 000 x 618 px for ~40 px on screen). */
  derivativeUrl(sourceId: string, derivativeId: string, displayHeight?: number): string {
    const base = `${API_BASE}/sources/${sourceId}/derivatives/${derivativeId}/file?token=${encodeURIComponent(this.auth.token() ?? '')}`;
    const height = displayHeight ? scaledHeight(displayHeight) : null;
    return height ? `${base}&h=${height}` : base;
  }
}

/** The heights the API keeps scaled image copies in (api storage.py
 * SCALED_HEIGHTS). Asking for exactly one of them keeps the URLs -- and
 * so the browser cache -- to a handful per image across zoom levels. */
export const SCALED_HEIGHTS = [48, 96, 192, 384];

/** The stored height for a display height in device pixels, or null
 * when only the original is large enough. */
export function scaledHeight(displayHeight: number): number | null {
  return SCALED_HEIGHTS.find((h) => h >= displayHeight) ?? null;
}
