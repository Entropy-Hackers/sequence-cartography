import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatMenuModule } from '@angular/material/menu';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { AdminService } from '../../core/admin.service';
import { AuthService } from '../../core/auth.service';
import { Account } from '../../core/models';
import { DialogsService } from '../../shared/dialogs';

/** A password nobody has to think up: 14 letters and digits, no look-alikes. */
export function suggestPassword(random: (n: number) => number = (n) => crypto.getRandomValues(new Uint32Array(1))[0] % n): string {
  const letters = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  return Array.from({ length: 14 }, () => letters[random(letters.length)]).join('');
}

/** Accounts, for administrators: create, make admin, set a password, remove. */
@Component({
  selector: 'app-users',
  standalone: true,
  imports: [DatePipe, FormsModule, MatButtonModule, MatCheckboxModule, MatFormFieldModule, MatIconModule, MatInputModule, MatMenuModule, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './users.component.html',
  styleUrl: './users.component.scss',
})
export class UsersComponent {
  private readonly admin = inject(AdminService);
  private readonly auth = inject(AuthService);
  private readonly dialogs = inject(DialogsService);
  private readonly snack = inject(MatSnackBar);

  protected readonly accounts = signal<Account[] | null>(null);
  protected readonly forbidden = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly busy = signal(false);
  protected readonly filter = signal('');
  protected readonly myId = computed(() => this.auth.user()?.id ?? null);
  protected readonly admins = computed(() => (this.accounts() ?? []).filter((a) => a.is_admin).length);
  protected readonly shown = computed(() => {
    const q = this.filter().trim().toLowerCase();
    return (this.accounts() ?? []).filter((a) => !q || a.email.includes(q));
  });

  // the form for a new account
  protected readonly creating = signal(false);
  protected readonly email = signal('');
  protected readonly password = signal('');
  protected readonly makeAdmin = signal(false);
  /** The account just made and its password, to pass on once. */
  protected readonly made = signal<{ email: string; password: string } | null>(null);

  constructor() {
    void this.load();
  }

  protected async load(): Promise<void> {
    try {
      this.accounts.set(await this.admin.users());
      this.forbidden.set(false);
    } catch (e) {
      if (e instanceof HttpErrorResponse && e.status === 403) {
        this.forbidden.set(true);
      } else {
        this.error.set('Die Konten konnten nicht geladen werden.');
      }
    }
  }

  protected startCreating(): void {
    this.creating.set(true);
    this.made.set(null);
    this.email.set('');
    this.password.set(suggestPassword());
    this.makeAdmin.set(false);
    this.error.set(null);
  }

  protected newPassword(): void {
    this.password.set(suggestPassword());
  }

  protected async create(): Promise<void> {
    const email = this.email().trim().toLowerCase();
    const password = this.password();
    await this.run(async () => {
      const account = await this.admin.create(email, password, this.makeAdmin());
      this.accounts.update((all) => [...(all ?? []), account].sort((a, b) => a.email.localeCompare(b.email)));
      this.made.set({ email, password });
      this.creating.set(false);
    }, 'Anlegen');
  }

  protected async copyMade(): Promise<void> {
    const made = this.made();
    if (!made) {
      return;
    }
    try {
      await navigator.clipboard.writeText(`${made.email}\n${made.password}`);
      this.snack.open('Kopiert', undefined, { duration: 1500 });
    } catch {
      this.snack.open('Kopieren geht hier nicht -- bitte abschreiben', undefined, { duration: 3000 });
    }
  }

  protected async setAdmin(account: Account, isAdmin: boolean): Promise<void> {
    await this.run(async () => this.replace(await this.admin.update(account.id, { is_admin: isAdmin })), 'Ändern');
    if (account.id === this.myId()) {
      await this.auth.refreshUser();
    }
  }

  protected async setPassword(account: Account): Promise<void> {
    const password = await this.dialogs.text({ title: `Neues Passwort für ${account.email}`, label: 'Passwort (mindestens 8 Zeichen)', value: suggestPassword(), action: 'Setzen' });
    if (password === null) {
      return;
    }
    if (password.length < 8) {
      this.error.set('Das Passwort braucht mindestens 8 Zeichen.');
      return;
    }
    await this.run(async () => {
      this.replace(await this.admin.update(account.id, { password }));
      this.snack.open(`Passwort für ${account.email} gesetzt`, undefined, { duration: 2500 });
    }, 'Passwort setzen');
  }

  protected async remove(account: Account): Promise<void> {
    const ok = await this.dialogs.confirm({
      title: 'Konto entfernen?',
      message: `${account.email} kann sich danach nicht mehr anmelden und verschwindet aus ${account.projects === 1 ? 'seinem Projekt' : `seinen ${account.projects} Projekten`}. Die Projekte selbst bleiben.`,
      action: 'Entfernen',
    });
    if (!ok) {
      return;
    }
    await this.run(async () => {
      await this.admin.remove(account.id);
      this.accounts.update((all) => (all ?? []).filter((a) => a.id !== account.id));
    }, 'Entfernen');
  }

  private replace(account: Account): void {
    this.accounts.update((all) => (all ?? []).map((a) => (a.id === account.id ? account : a)));
  }

  private async run(action: () => Promise<void>, what: string): Promise<void> {
    this.busy.set(true);
    this.error.set(null);
    try {
      await action();
    } catch (e) {
      this.error.set(said(what, e));
    } finally {
      this.busy.set(false);
    }
  }
}

function said(what: string, e: unknown): string {
  if (e instanceof HttpErrorResponse) {
    const projects = e.error?.projects;
    if (e.status === 409 && Array.isArray(projects)) {
      return `${what}: das Konto ist einziger Projekt-Admin von ${projects.map((p: string) => `„${p}“`).join(', ')}. Mach dort zuerst jemand anderen zum Projekt-Admin.`;
    }
    if (e.status === 409 && what === 'Anlegen') {
      return 'Ein Konto mit dieser E-Mail gibt es schon.';
    }
    if (e.status === 409 && what === 'Entfernen') {
      return 'Das eigene Konto lässt sich nicht entfernen.';
    }
    if (e.status === 409) {
      return 'Mindestens ein Admin bleibt.';
    }
    if (e.status === 400) {
      return `${what}: bitte eine gültige E-Mail und ein Passwort mit mindestens 8 Zeichen.`;
    }
    if (e.status === 403) {
      return `${what}: nur für Admins.`;
    }
  }
  return `${what} ist fehlgeschlagen.`;
}
