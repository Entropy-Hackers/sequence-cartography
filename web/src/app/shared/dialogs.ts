import { ChangeDetectionStrategy, Component, inject, Injectable, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { SourceAsset } from '../core/models';
import { MembersDialogComponent, MembersQuestion } from './members-dialog.component';

interface TextQuestion {
  title: string;
  label: string;
  value: string;
  action: string;
}

@Component({
  selector: 'app-text-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatInputModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <form (ngSubmit)="done()">
      <mat-dialog-content>
        <mat-form-field appearance="outline" style="width: 100%; padding-top: 6px">
          <mat-label>{{ data.label }}</mat-label>
          <input matInput cdkFocusInitial name="text" maxlength="255" [ngModel]="text()" (ngModelChange)="text.set($event)" (focus)="$any($event.target).select()" />
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Abbrechen</button>
        <button mat-flat-button type="submit" [disabled]="!text().trim()">{{ data.action }}</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class TextDialogComponent {
  protected readonly data = inject<TextQuestion>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<TextDialogComponent, string>>(MatDialogRef);
  protected readonly text = signal(this.data.value);

  protected done(): void {
    const text = this.text().trim();
    if (text) {
      this.ref.close(text);
    }
  }
}

interface Confirmation {
  title: string;
  message: string;
  action: string;
}

@Component({
  selector: 'app-confirm-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  // the safe button has the focus: Return alone deletes nothing
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <mat-dialog-content>{{ data.message }}</mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" cdkFocusInitial mat-dialog-close>Abbrechen</button>
      <button mat-flat-button type="button" class="danger" [mat-dialog-close]="true">{{ data.action }}</button>
    </mat-dialog-actions>
  `,
  styles: `
    .danger {
      --mat-button-filled-container-color: var(--mat-sys-error);
      --mat-button-filled-label-text-color: var(--mat-sys-on-error);
    }
  `,
})
export class ConfirmDialogComponent {
  protected readonly data = inject<Confirmation>(MAT_DIALOG_DATA);
}

export interface NewDocument {
  title: string;
  sourceId: string;
}

interface NewDocumentQuestion {
  sources: SourceAsset[];
  sourceId: string | null;
  taken: string[];
}

/** "film.mp4" -> "film", or "film 2" if there is one already. */
export function freeTitle(filename: string, taken: string[]): string {
  const base = filename.replace(/\.[a-z0-9]{2,4}$/i, '').trim() || filename;
  const used = new Set(taken.map((t) => t.toLowerCase()));
  let title = base;
  for (let n = 2; used.has(title.toLowerCase()); n++) {
    title = `${base} ${n}`;
  }
  return title;
}

@Component({
  selector: 'app-new-document-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatInputModule, MatSelectModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 mat-dialog-title>Neues Dokument</h2>
    <form (ngSubmit)="done()">
      <mat-dialog-content>
        <mat-form-field appearance="outline" style="width: 100%; padding-top: 6px">
          <mat-label>Rohsequenz</mat-label>
          <mat-select name="source" [ngModel]="sourceId()" (ngModelChange)="choose($event)">
            @for (source of data.sources; track source.id) {
              <mat-option [value]="source.id">{{ source.original_filename }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline" style="width: 100%">
          <mat-label>Titel</mat-label>
          <input matInput cdkFocusInitial name="title" maxlength="255" [ngModel]="title()" (ngModelChange)="typed($event)" (focus)="$any($event.target).select()" />
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Abbrechen</button>
        <button mat-flat-button type="submit" [disabled]="!title().trim() || !sourceId()">Anlegen</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class NewDocumentDialogComponent {
  protected readonly data = inject<NewDocumentQuestion>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<NewDocumentDialogComponent, NewDocument>>(MatDialogRef);
  protected readonly sourceId = signal<string | null>(this.data.sourceId ?? this.data.sources[0]?.id ?? null);
  protected readonly title = signal(this.suggestion(this.sourceId()));
  private ownTitle = false;

  private suggestion(sourceId: string | null): string {
    const source = this.data.sources.find((s) => s.id === sourceId);
    return source ? freeTitle(source.original_filename, this.data.taken) : '';
  }

  /** The title follows the raw sequence until one is typed. */
  protected choose(sourceId: string): void {
    this.sourceId.set(sourceId);
    if (!this.ownTitle) {
      this.title.set(this.suggestion(sourceId));
    }
  }

  protected typed(title: string): void {
    this.ownTitle = true;
    this.title.set(title);
  }

  protected done(): void {
    const title = this.title().trim();
    const sourceId = this.sourceId();
    if (title && sourceId) {
      this.ref.close({ title, sourceId });
    }
  }
}

/** Raw sequences to choose from, by project. */
export interface RawChoice {
  project: string;
  icon: string;
  sources: { id: string; name: string }[];
}

@Component({
  selector: 'app-raw-choice-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 mat-dialog-title>Rohsequenz einfügen</h2>
    <mat-dialog-content>
      <p class="hint">Sie kommt als eigener Absatz an die Stelle des Cursors, geschnitten wie ihre Analyse vorschlägt. Dort lässt sie sich bearbeiten wie alles andere.</p>
      @for (group of data; track group.project) {
        <h3>{{ group.project }}</h3>
        <div class="choices">
          @for (source of group.sources; track source.id) {
            <button mat-stroked-button type="button" [mat-dialog-close]="source.id">{{ source.name }}</button>
          }
        </div>
      } @empty {
        <p>Keine Rohsequenzen da.</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" cdkFocusInitial mat-dialog-close>Abbrechen</button>
    </mat-dialog-actions>
  `,
  styles: `
    .hint { margin: 0 0 8px; color: var(--mat-sys-on-surface-variant); font-size: 13px; }
    h3 { margin: 14px 0 6px; font-size: 14px; }
    .choices { display: flex; flex-wrap: wrap; gap: 6px; }
  `,
})
export class RawChoiceDialogComponent {
  protected readonly data = inject<RawChoice[]>(MAT_DIALOG_DATA);
}

@Injectable({ providedIn: 'root' })
export class DialogsService {
  private readonly dialog = inject(MatDialog);

  /** The text, trimmed and not empty; null if cancelled. */
  async text(data: TextQuestion): Promise<string | null> {
    return (await firstValueFrom(this.dialog.open<TextDialogComponent, TextQuestion, string>(TextDialogComponent, { data, width: '420px' }).afterClosed())) ?? null;
  }

  async confirm(data: Confirmation): Promise<boolean> {
    return (await firstValueFrom(this.dialog.open<ConfirmDialogComponent, Confirmation, boolean>(ConfirmDialogComponent, { data, width: '440px' }).afterClosed())) === true;
  }

  /** The id of the raw sequence chosen, or null. */
  async rawSequence(data: RawChoice[]): Promise<string | null> {
    return (await firstValueFrom(this.dialog.open<RawChoiceDialogComponent, RawChoice[], string>(RawChoiceDialogComponent, { data, width: '560px' }).afterClosed())) ?? null;
  }

  /** Resolves once closed. */
  async members(data: MembersQuestion): Promise<void> {
    await firstValueFrom(this.dialog.open<MembersDialogComponent, MembersQuestion>(MembersDialogComponent, { data, width: '620px', maxWidth: '95vw', autoFocus: false }).afterClosed());
  }

  async newDocument(data: NewDocumentQuestion): Promise<NewDocument | null> {
    return (await firstValueFrom(this.dialog.open<NewDocumentDialogComponent, NewDocumentQuestion, NewDocument>(NewDocumentDialogComponent, { data, width: '440px' }).afterClosed())) ?? null;
  }
}

/** What to tell about a failed request. */
export function failure(what: string, error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    const documents = error.error?.documents;
    if (error.status === 409 && Array.isArray(documents)) {
      return `${what}: wird noch verwendet in ${documents.map((d: { title: string }) => `„${d.title}“`).join(', ')}`;
    }
    if (error.status === 409 && typeof documents === 'number') {
      return `${what}: das Projekt ist nicht leer`;
    }
    if (error.status === 409) {
      return `${what}: wird gerade verarbeitet`;
    }
    if (error.status === 403) {
      return `${what}: dafür fehlt dir das Recht`;
    }
    if (error.status === 0 || error.status >= 502) {
      return `${what}: der Server antwortet nicht`;
    }
  }
  return `${what} ist fehlgeschlagen`;
}
