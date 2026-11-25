import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';

/** The form of a workshop piece: its headings, as set by hand. */
export interface StoredForm {
  headings: { start: number; style: string; title: string }[];
}

@Injectable({ providedIn: 'root' })
export class WorkshopService {
  private readonly http = inject(HttpClient);
  private readonly url = `${API_BASE}/workshop/form`;

  async form(work: string): Promise<StoredForm | null> {
    return (await firstValueFrom(this.http.get<{ form: StoredForm | null }>(this.url, { params: { work } }))).form;
  }

  async save(work: string, form: StoredForm): Promise<void> {
    await firstValueFrom(this.http.put(this.url, { work, form }));
  }

  async reset(work: string): Promise<void> {
    await firstValueFrom(this.http.delete(this.url, { params: { work } }));
  }
}
