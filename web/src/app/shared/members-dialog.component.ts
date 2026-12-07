import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { AuthService } from '../core/auth.service';
import { ProjectMember, ProjectRole, ROLE_NAMES } from '../core/models';
import { ProjectsService } from '../core/projects.service';

export interface MembersQuestion {
  projectId: string;
  projectName: string;
  /** One's own role: only project admins change anything. */
  role: ProjectRole;
}

const ROLES: ProjectRole[] = ['owner', 'editor', 'reader'];

/** Who is in a project and with which rights; project admins add, change
 * and remove members. */
@Component({
  selector: 'app-members-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatIconModule, MatInputModule, MatSelectModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    .members { list-style: none; margin: 0 0 8px; padding: 0; }
    .member { display: flex; align-items: center; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--mat-sys-outline-variant); }
    .member:last-child { border-bottom: 0; }
    .avatar { flex: none; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center; font-weight: 500; font-size: 14px; text-transform: uppercase; background: var(--mat-sys-secondary-container); color: var(--mat-sys-on-secondary-container); }
    .who { flex: 1; min-width: 0; display: flex; flex-direction: column; }
    .email { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .me { font-size: 12px; color: var(--mat-sys-on-surface-variant); }
    .role-select { width: 168px; }
    .role-label { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--mat-sys-on-surface-variant); }
    .role-label .mat-icon, .role-option .mat-icon { font-size: 18px; width: 18px; height: 18px; }
    .add { display: grid; grid-template-columns: 1fr 168px auto; gap: 8px; align-items: start; margin-top: 16px; }
    .add button { margin-top: 8px; }
    .error { color: var(--mat-sys-error); font-size: 13px; margin: 4px 0 0; }
    .rights { margin: 16px 0 0; padding: 12px 14px; border-radius: 12px; background: var(--mat-sys-surface-container); font-size: 13px; display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; }
    .rights dt { font-weight: 500; display: inline-flex; align-items: center; gap: 6px; }
    .rights dd { margin: 0; color: var(--mat-sys-on-surface-variant); }
    .rights .mat-icon { font-size: 18px; width: 18px; height: 18px; }
    @media (max-width: 560px) { .add { grid-template-columns: 1fr; } .role-select { width: 132px; } }
  `,
  template: `
    <h2 mat-dialog-title>Mitglieder von „{{ data.projectName }}“</h2>
    <mat-dialog-content>
      <ul class="members">
        @for (m of members(); track m.user_id) {
          <li class="member">
            <span class="avatar" aria-hidden="true">{{ m.email[0] }}</span>
            <span class="who">
              <span class="email" [title]="m.email">{{ m.email }}</span>
              @if (m.email === myEmail()) {
                <span class="me">du</span>
              }
            </span>
            @if (canManage()) {
              <mat-form-field class="role-select" appearance="outline" subscriptSizing="dynamic">
                <mat-select [value]="m.role" [disabled]="busy() || (m.role === 'owner' && owners() === 1)" (selectionChange)="setRole(m, $event.value)" [attr.aria-label]="'Rechte von ' + m.email">
                  @for (r of roles; track r) {
                    <mat-option [value]="r"><span class="role-option">{{ names[r].name }}</span></mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <button mat-icon-button type="button" [disabled]="busy() || (m.role === 'owner' && owners() === 1)" [attr.aria-label]="m.email + ' entfernen'" [title]="m.role === 'owner' && owners() === 1 ? 'Der einzige Projekt-Admin bleibt' : 'Aus dem Projekt entfernen'" (click)="remove(m)">
                <mat-icon>person_remove</mat-icon>
              </button>
            } @else {
              <span class="role-label"><mat-icon>{{ names[m.role].icon }}</mat-icon>{{ names[m.role].name }}</span>
            }
          </li>
        }
      </ul>

      @if (canManage()) {
        <form class="add" (ngSubmit)="add()">
          <mat-form-field appearance="outline" subscriptSizing="dynamic">
            <mat-label>E-Mail eines Kontos</mat-label>
            <input matInput type="email" name="email" autocomplete="off" [ngModel]="email()" (ngModelChange)="email.set($event)" />
          </mat-form-field>
          <mat-form-field appearance="outline" subscriptSizing="dynamic">
            <mat-label>Rechte</mat-label>
            <mat-select name="role" [value]="newRole()" (selectionChange)="newRole.set($event.value)">
              @for (r of roles; track r) {
                <mat-option [value]="r">{{ names[r].name }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <button mat-flat-button type="submit" [disabled]="busy() || !email().includes('@')"><mat-icon>person_add</mat-icon>Hinzufügen</button>
        </form>
      }
      @if (error(); as e) {
        <p class="error" role="alert">{{ e }}</p>
      }

      <dl class="rights">
        @for (r of roles; track r) {
          <dt><mat-icon>{{ names[r].icon }}</mat-icon>{{ names[r].name }}</dt>
          <dd>{{ names[r].hint }}</dd>
        }
      </dl>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>Fertig</button>
    </mat-dialog-actions>
  `,
})
export class MembersDialogComponent {
  protected readonly data = inject<MembersQuestion>(MAT_DIALOG_DATA);
  private readonly projects = inject(ProjectsService);
  private readonly auth = inject(AuthService);
  protected readonly roles = ROLES;
  protected readonly names = ROLE_NAMES;
  protected readonly members = signal<ProjectMember[]>([]);
  protected readonly email = signal('');
  protected readonly newRole = signal<ProjectRole>('editor');
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly myEmail = computed(() => this.auth.user()?.email ?? null);
  /** Changing one's own rights away is allowed while another admin stays. */
  protected readonly canManage = signal(this.data.role === 'owner');
  protected readonly owners = computed(() => this.members().filter((m) => m.role === 'owner').length);

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.members.set(sortMembers(await this.projects.members(this.data.projectId)));
    } catch (e) {
      this.error.set(said('Die Mitglieder konnten nicht geladen werden', e));
    }
  }

  protected async add(): Promise<void> {
    const email = this.email().trim().toLowerCase();
    await this.run(async () => {
      const added = await this.projects.addMember(this.data.projectId, email, this.newRole());
      this.members.update((all) => sortMembers([...all, added]));
      this.email.set('');
    }, 'Hinzufügen');
  }

  protected async setRole(member: ProjectMember, role: ProjectRole): Promise<void> {
    await this.run(async () => {
      const changed = await this.projects.setMemberRole(this.data.projectId, member.user_id, role);
      this.members.update((all) => sortMembers(all.map((m) => (m.user_id === changed.user_id ? changed : m))));
      if (member.email === this.myEmail() && role !== 'owner') {
        this.canManage.set(false); // no longer a project admin
      }
    }, 'Ändern');
  }

  protected async remove(member: ProjectMember): Promise<void> {
    await this.run(async () => {
      await this.projects.removeMember(this.data.projectId, member.user_id);
      this.members.update((all) => all.filter((m) => m.user_id !== member.user_id));
      if (member.email === this.myEmail()) {
        this.canManage.set(false);
      }
    }, 'Entfernen');
  }

  private async run(action: () => Promise<void>, what: string): Promise<void> {
    this.busy.set(true);
    this.error.set(null);
    try {
      await action();
    } catch (e) {
      this.error.set(said(what, e));
      await this.load(); // the select shows what really is
    } finally {
      this.busy.set(false);
    }
  }
}

const RANK: Record<ProjectRole, number> = { owner: 0, editor: 1, reader: 2 };

function sortMembers(members: ProjectMember[]): ProjectMember[] {
  return [...members].sort((a, b) => RANK[a.role] - RANK[b.role] || a.email.localeCompare(b.email));
}

function said(what: string, e: unknown): string {
  if (e instanceof HttpErrorResponse) {
    if (e.status === 404 && what === 'Hinzufügen') {
      return 'Kein Konto mit dieser E-Mail. Ein Admin kann es unter „Benutzer“ anlegen.';
    }
    if (e.status === 409 && what === 'Hinzufügen') {
      return 'Dieses Konto ist schon Mitglied.';
    }
    if (e.status === 409) {
      return 'Ein Projekt behält mindestens einen Projekt-Admin.';
    }
    if (e.status === 403) {
      return `${what}: dafür fehlt dir das Recht.`;
    }
  }
  return `${what} ist fehlgeschlagen.`;
}
