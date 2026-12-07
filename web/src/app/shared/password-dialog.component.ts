import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { AuthService } from '../core/auth.service';

/** One's own password: the current one, then the new one twice. */
@Component({
  selector: 'app-password-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatInputModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    form mat-dialog-content { display: flex; flex-direction: column; gap: 4px; padding-top: 8px; }
    .error { color: var(--mat-sys-error); font-size: 13px; margin: 0; }
  `,
  template: `
    <h2 mat-dialog-title>Passwort ändern</h2>
    <form (ngSubmit)="save()">
      <mat-dialog-content>
        <mat-form-field appearance="outline">
          <mat-label>Jetziges Passwort</mat-label>
          <input matInput cdkFocusInitial type="password" name="current" autocomplete="current-password" [ngModel]="current()" (ngModelChange)="current.set($event)" />
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>Neues Passwort</mat-label>
          <input matInput type="password" name="new" autocomplete="new-password" [ngModel]="next()" (ngModelChange)="next.set($event)" />
          <mat-hint>mindestens 8 Zeichen</mat-hint>
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>Neues Passwort wiederholen</mat-label>
          <input matInput type="password" name="again" autocomplete="new-password" [ngModel]="again()" (ngModelChange)="again.set($event)" />
        </mat-form-field>
        @if (error(); as e) {
          <p class="error" role="alert">{{ e }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Abbrechen</button>
        <button mat-flat-button type="submit" [disabled]="busy() || !current() || next().length < 8">Ändern</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class PasswordDialogComponent {
  private readonly auth = inject(AuthService);
  private readonly ref = inject<MatDialogRef<PasswordDialogComponent, boolean>>(MatDialogRef);
  protected readonly current = signal('');
  protected readonly next = signal('');
  protected readonly again = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  protected async save(): Promise<void> {
    if (this.next() !== this.again()) {
      this.error.set('Die beiden neuen Passwörter sind nicht gleich.');
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    try {
      await this.auth.changePassword(this.current(), this.next());
      this.ref.close(true);
    } catch (e) {
      this.error.set(e instanceof HttpErrorResponse && e.status === 403 ? 'Das jetzige Passwort stimmt nicht.' : 'Das Ändern ist fehlgeschlagen.');
    } finally {
      this.busy.set(false);
    }
  }
}
