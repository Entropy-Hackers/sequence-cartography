import { Injectable, signal } from '@angular/core';

type ThemeChoice = 'light' | 'dark' | null;

const STORAGE_KEY = 'seqcarto_theme';

@Injectable({ providedIn: 'root' })
export class ThemeService {
  readonly choice = signal<ThemeChoice>((localStorage.getItem(STORAGE_KEY) as ThemeChoice) ?? null);

  constructor() {
    this.apply();
  }

  toggle(): void {
    const current = this.choice() ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
    this.set(current === 'dark' ? 'light' : 'dark');
  }

  private set(value: ThemeChoice): void {
    this.choice.set(value);
    if (value) {
      localStorage.setItem(STORAGE_KEY, value);
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
    this.apply();
  }

  private apply(): void {
    const value = this.choice();
    if (value) {
      document.documentElement.setAttribute('data-theme', value);
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
  }
}
