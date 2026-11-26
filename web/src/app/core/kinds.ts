import { HttpClient } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';

/** A kind of sequence, as core/src/seqcarto_core/kinds.py defines it
 * (docs/konzept-sequenzarten.md). The list comes from GET /api/kinds. */
export interface Kind {
  id: string;
  /** The project's name to begin with. */
  name: string;
  /** What one of them is called. */
  one: string;
  many: string;
  /** Material icon, while there is no spiral to show. */
  icon: string;
  /** Positions are whole numbers of `base`. */
  unit: { base: string; show: 'time' | 'count' | 'fraction'; name: string };
  playback: 'video' | 'audio' | 'none';
  /** How much goes on one winding of the spiral, in its unit. */
  per_turn: number;
  /** What a clip can be set to; options are [value, label]. */
  attributes: { id: string; label: string; options: [string, string][] }[];
}

const loaded = signal<readonly Kind[]>([]);

/** The kinds known so far; empty until loaded. */
export const kinds = loaded.asReadonly();

/** A kind that isn't known (yet) is shown under its id. */
export function kindOf(id: string): Kind {
  return loaded().find((k) => k.id === id) ?? { id, name: id, one: 'Sequenz', many: 'Sequenzen', icon: 'folder', unit: { base: 'ms', show: 'time', name: '' }, playback: 'none', per_turn: 1, attributes: [] };
}

/** Projects in the order of their kinds, then by name. */
export function byKind<T extends { kind: string; name: string }>(projects: readonly T[]): T[] {
  const place = (p: T) => {
    const i = loaded().findIndex((k) => k.id === p.kind);
    return i < 0 ? Infinity : i;
  };
  return [...projects].sort((a, b) => place(a) - place(b) || a.name.localeCompare(b.name, 'de', { numeric: true }));
}

/** For tests. */
export function setKinds(list: readonly Kind[]): void {
  loaded.set(list);
}

@Injectable({ providedIn: 'root' })
export class KindsService {
  private readonly http = inject(HttpClient);
  private asked: Promise<void> | null = null;

  /** Once; a failure lets the next call ask again. */
  load(): Promise<void> {
    this.asked ??= firstValueFrom(this.http.get<Kind[]>(`${API_BASE}/kinds`)).then(
      (list) => loaded.set(list),
      () => {
        this.asked = null;
      },
    );
    return this.asked;
  }
}
