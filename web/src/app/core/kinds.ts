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
  /** The lengths (in its unit) between which its spiral has 5 to 20 windings. */
  shortest: number;
  longest: number;
  /** How high a clip is drawn to begin with, px. */
  clip_size: number;
  /** The shortest clip, in its unit. */
  min_clip: number;
  /** One arrow-key step while navigating: a frame of film, else the shortest clip. */
  step: number;
  /** What a clip can be set to; options are [value, label]. */
  attributes: { id: string; label: string; options: [string, string][] }[];
}

const loaded = signal<readonly Kind[]>([]);

/** The kinds known so far; empty until loaded. */
export const kinds = loaded.asReadonly();

/** A kind that isn't known (yet) is shown under its id. */
export function kindOf(id: string): Kind {
  return loaded().find((k) => k.id === id) ?? { id, name: id, one: 'Sequenz', many: 'Sequenzen', icon: 'folder', unit: { base: 'ms', show: 'time', name: '' }, playback: 'none', shortest: 1, longest: 2, clip_size: 42, min_clip: 200, step: 200, attributes: [] };
}

/** A position as its kind writes it: "12:05" or "1:02:05", "Base 3.307",
 * "Umlauf 3,25", "Ereignis 17". `exact`: seconds with hundredths. */
export function formatPosition(kind: Kind, position: number, exact = false): string {
  const { show, name } = kind.unit;
  if (show === 'count') {
    return `${name} ${(Math.floor(position) + 1).toLocaleString('de')}`;
  }
  if (show === 'fraction') {
    return `${name} ${(Math.floor(position / 10) / 100 + 1).toLocaleString('de', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  if (exact) {
    return `${(position / 1000).toLocaleString('de', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} s`;
  }
  const total = Math.max(0, Math.round(position / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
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
