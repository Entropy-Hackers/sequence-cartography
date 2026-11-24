import { HttpErrorResponse } from '@angular/common/http';
import { failure, freeTitle } from './dialogs';

describe('freeTitle', () => {
  it.each([
    ['film.mp4', [], 'film'],
    ['film.mp4', ['Film'], 'film 2'],
    ['film.mp4', ['film', 'FILM 2'], 'film 3'],
    ['Panzer.Kreuzer.1925.mkv', [], 'Panzer.Kreuzer.1925'],
    ['ohne endung', [], 'ohne endung'],
    ['.mp4', [], '.mp4'],
  ])('%s with %j -> %s', (file, taken, title) => expect(freeTitle(file, taken)).toBe(title));
});

describe('failure', () => {
  const error = (status: number, body: unknown = null) => new HttpErrorResponse({ status, error: body });

  it.each([
    [error(409, { documents: [{ title: 'A' }, { title: 'B' }] }), 'Löschen: wird noch verwendet in „A“, „B“'],
    [error(409, { documents: 2, raw_sequences: 1 }), 'Löschen: das Projekt ist nicht leer'],
    [error(409, { error: 'running' }), 'Löschen: wird gerade verarbeitet'],
    [error(403), 'Löschen: dafür fehlt dir das Recht'],
    [error(0), 'Löschen: der Server antwortet nicht'],
    [error(502), 'Löschen: der Server antwortet nicht'],
    [error(500), 'Löschen ist fehlgeschlagen'],
    [new Error('x'), 'Löschen ist fehlgeschlagen'],
  ])('%#', (e, text) => expect(failure('Löschen', e)).toBe(text));
});
