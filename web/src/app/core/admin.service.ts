import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { Account } from './models';

/** Accounts: for administrators only (403 otherwise). */
@Injectable({ providedIn: 'root' })
export class AdminService {
  private readonly http = inject(HttpClient);

  users(): Promise<Account[]> {
    return firstValueFrom(this.http.get<Account[]>(`${API_BASE}/admin/users`));
  }

  create(email: string, password: string, isAdmin: boolean): Promise<Account> {
    return firstValueFrom(this.http.post<Account>(`${API_BASE}/admin/users`, { email, password, is_admin: isAdmin }));
  }

  update(id: string, change: { is_admin?: boolean; password?: string }): Promise<Account> {
    return firstValueFrom(this.http.patch<Account>(`${API_BASE}/admin/users/${id}`, change));
  }

  remove(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${API_BASE}/admin/users/${id}`));
  }
}
