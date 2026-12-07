import { HttpClient } from '@angular/common/http';
import { Injectable, computed, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_BASE } from './api-base';
import { CurrentUser } from './models';

const STORAGE_KEY = 'seqcarto_token';

interface LoginResponse {
  access_token: string;
  user: CurrentUser;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly tokenSignal = signal<string | null>(readToken());
  readonly token = this.tokenSignal.asReadonly();
  readonly isAuthenticated = computed(() => this.tokenSignal() !== null);

  /** Who is logged in, once known (after login, or asked on start). */
  private readonly userSignal = signal<CurrentUser | null>(null);
  readonly user = this.userSignal.asReadonly();
  readonly isAdmin = computed(() => this.userSignal()?.is_admin === true);

  constructor(private readonly http: HttpClient) {}

  async register(email: string, password: string): Promise<void> {
    await firstValueFrom(this.http.post(`${API_BASE}/auth/register`, { email, password }));
  }

  async login(email: string, password: string): Promise<void> {
    const response = await firstValueFrom(
      this.http.post<LoginResponse>(`${API_BASE}/auth/login`, { email, password }),
    );
    this.setToken(response.access_token);
    this.userSignal.set(response.user);
  }

  /** Asks the server who the token is (an invalid one logs out, see the
   * interceptor). Not from the constructor: the interceptor needs this
   * service, which would not exist yet. */
  async refreshUser(): Promise<void> {
    try {
      this.userSignal.set(await firstValueFrom(this.http.get<CurrentUser>(`${API_BASE}/auth/me`)));
    } catch {
      // not reachable just now: the menu waits
    }
  }

  async changePassword(current: string, password: string): Promise<void> {
    await firstValueFrom(this.http.post(`${API_BASE}/auth/password`, { current, new: password }));
  }

  logout(): void {
    this.setToken(null);
    this.userSignal.set(null);
  }

  private setToken(token: string | null): void {
    this.tokenSignal.set(token);
    try {
      if (token) {
        localStorage.setItem(STORAGE_KEY, token);
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // private window: logged in for this tab only
    }
  }
}

function readToken(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}
