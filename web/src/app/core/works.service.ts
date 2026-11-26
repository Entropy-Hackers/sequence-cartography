import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';

/** The results of `tools/werkstatt/export.py`, on the dev server only
 * (deploy/compose.dev.yaml, proxy.compose.json). */
const BASE = '/werkstatt-daten';

/** A sequence of other data than film, as a project lists it. */
export interface WorkEntry {
  id: string;
  kind: string;
  short: string;
  title: string;
  subtitle: string;
  unit: string;
  length: number;
  version: number;
  chapters: number;
  words: number;
}

@Injectable({ providedIn: 'root' })
export class WorksService {
  private readonly http = inject(HttpClient);

  /** All of them, or of one kind. */
  async list(kind?: string): Promise<WorkEntry[]> {
    const all = await firstValueFrom(this.http.get<WorkEntry[]>(`${BASE}/index.json?t=${Date.now()}`));
    return kind ? all.filter((w) => w.kind === kind) : all;
  }

  get<T>(id: string): Promise<T> {
    return firstValueFrom(this.http.get<T>(`${BASE}/${id}/manifest.json?t=${Date.now()}`));
  }

  /** Drawn anew, never an older picture from the browser's cache. */
  url(work: { id: string; version: number }, file: string): string {
    return `${BASE}/${work.id}/${file}?v=${work.version}`;
  }

  /** Its spiral as a small picture. */
  icon(work: { id: string; version: number }): string {
    return this.url(work, 'icon.webp');
  }
}
