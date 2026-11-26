import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { Subject } from 'rxjs';
import { AnalysisService } from '../../core/analysis.service';
import { EventsService } from '../../core/events.service';
import { DocumentSummary, ProjectRole, SourceAsset } from '../../core/models';
import { ProjectsService } from '../../core/projects.service';
import { SequencesService } from '../../core/sequences.service';
import { SourcesService } from '../../core/sources.service';
import { KindsService, setKinds } from '../../core/kinds';
import { TEST_KINDS } from '../../core/kinds.testing';
import { WorksService } from '../../core/works.service';
import { DialogsService } from '../../shared/dialogs';
import { AtlasComponent, duration } from './atlas.component';

const doc = (id: string, over: Partial<DocumentSummary> = {}): DocumentSummary => ({
  id, project_id: 'p', title: `Dokument ${id}`, profile: 'video', length: 60_000, changed_at: `2026-11-0${id}T10:00:00+00:00`, source_ids: ['s'], paragraphs: [0], hierarchy: [], ...over,
});
const raw = (id: string, used: string[] = [], over: Partial<SourceAsset> = {}): SourceAsset => ({
  id, project_id: 'p', profile: 'video', kind: 'movie', status: 'ready', original_filename: `${id}.mp4`, length: 60_000, checksum: null, parts: [], derivatives: [],
  documents: used.map((title) => ({ id: title, title, project_id: 'p' })), used_ranges: used.length ? [[0, 30_000]] : [], ...over,
});

describe('duration', () => {
  it.each([[0, '0:00'], [59_600, '1:00'], [245_000, '4:05'], [3_725_000, '1:02:05']])('%i -> %s', (ms, text) => expect(duration(ms)).toBe(text));
});

describe('AtlasComponent', () => {
  const projects = { get: vi.fn(), rename: vi.fn(), delete: vi.fn() };
  const sources = { list: vi.fn(), delete: vi.fn(), upload: vi.fn(), derivativeUrl: vi.fn() };
  const sequences = { list: vi.fn(), createDefault: vi.fn(), createFromSource: vi.fn(), updateSequence: vi.fn(), copy: vi.fn(), delete: vi.fn() };
  const analysis = { start: vi.fn() };
  const dialogs = { text: vi.fn(), confirm: vi.fn(), newDocument: vi.fn() };
  const snackBar = { open: vi.fn() };
  let events: Subject<Record<string, unknown>>;
  let fixture: ComponentFixture<AtlasComponent>;
  let el: HTMLElement;

  async function settle(): Promise<void> {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const works = { list: vi.fn(), icon: vi.fn() };

  async function show(documents: DocumentSummary[], raws: SourceAsset[], role: ProjectRole = 'owner', kind = 'movie'): Promise<void> {
    projects.get.mockResolvedValue({ id: 'p', name: 'Filme', kind, archived: false, role, documents: documents.length, raw_sequences: raws.length, previews: [] });
    sources.list.mockResolvedValue(raws);
    sequences.list.mockResolvedValue(documents);
    fixture = TestBed.createComponent(AtlasComponent);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  }

  async function menu(selector: string): Promise<(text: string) => HTMLButtonElement> {
    el.querySelector<HTMLButtonElement>(selector)!.click();
    await settle();
    return (text) => [...document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button')].find((b) => b.textContent!.includes(text))!;
  }

  const titles = () => [...el.querySelectorAll('.document-card .title')].map((t) => t.textContent);

  beforeEach(() => {
    vi.resetAllMocks();
    setKinds(TEST_KINDS);
    events = new Subject();
    TestBed.configureTestingModule({
      imports: [AtlasComponent],
      providers: [
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: new Map([['id', 'p']]) } } },
        { provide: ProjectsService, useValue: projects },
        { provide: SourcesService, useValue: sources },
        { provide: SequencesService, useValue: sequences },
        { provide: AnalysisService, useValue: analysis },
        { provide: EventsService, useValue: { events$: events } },
        { provide: DialogsService, useValue: dialogs },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: WorksService, useValue: works },
        { provide: KindsService, useValue: { load: () => Promise.resolve() } },
      ],
    });
  });

  it('shows documents, the last changed first, and how raw sequences are used', async () => {
    await show([doc('1'), doc('3'), doc('2')], [raw('s', ['A', 'B']), raw('t')]);
    expect(titles()).toEqual(['Dokument 3', 'Dokument 2', 'Dokument 1']);
    const meta = [...el.querySelectorAll('.raw .meta')].map((m) => m.textContent!.replace(/\s+/g, ' ').trim());
    expect(meta).toEqual(['1:00 · 50 % verwendet in 2 Dokumenten', '1:00 · unbenutzt']);
    expect([...el.querySelectorAll<HTMLElement>('.used i')].map((i) => [i.style.left, i.style.width])).toEqual([['0%', '50%']]);
    expect(el.querySelector('a.document-link')!.getAttribute('href')).toBe('/projects/p/sequences/3');
  });

  it('finds and sorts', async () => {
    const all = [doc('1', { title: 'Akt 10', length: 1 }), doc('2', { title: 'Akt 9', length: 3 }), ...['3', '4', '5', '6'].map((i) => doc(i, { title: `Rest ${i}`, length: 2 }))];
    await show(all, []);
    const search = el.querySelector<HTMLInputElement>('input[type=search]')!;
    search.value = '  akt ';
    search.dispatchEvent(new Event('input'));
    const sort = el.querySelector<HTMLSelectElement>('select')!;
    sort.value = 'title';
    sort.dispatchEvent(new Event('change'));
    await settle();
    expect(titles()).toEqual(['Akt 9', 'Akt 10']);
    search.value = 'nichts';
    search.dispatchEvent(new Event('input'));
    await settle();
    expect(el.querySelector('.hint')!.textContent).toContain('Kein Dokument passt');
  });

  it('copies, renames', async () => {
    await show([doc('1')], [raw('s', ['1'])]);
    dialogs.text.mockResolvedValueOnce('Zweite').mockResolvedValueOnce('Neu');
    (await menu('.document-card .more'))('Kopieren').click();
    await settle();
    expect(dialogs.text.mock.calls[0][0].value).toBe('Dokument 1 (Kopie)');
    expect(sequences.copy).toHaveBeenCalledWith('1', 'Zweite');
    (await menu('.document-card .more'))('Umbenennen').click();
    await settle();
    expect(sequences.updateSequence).toHaveBeenCalledWith('1', { title: 'Neu' });
  });

  it('asks before deleting a document, and tells which raw sequence is unused then', async () => {
    await show([doc('1')], [raw('s', ['1'])]);
    dialogs.confirm.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    (await menu('.document-card .more'))('Löschen').click();
    await settle();
    expect(sequences.delete).not.toHaveBeenCalled();
    sources.list.mockResolvedValue([raw('s')]);
    sequences.list.mockResolvedValue([]);
    (await menu('.document-card .more'))('Löschen').click();
    await settle();
    expect(sequences.delete).toHaveBeenCalledWith('1');
    expect(snackBar.open.mock.calls[0][0]).toContain('„s.mp4“ wird jetzt von keinem Dokument mehr verwendet');
    expect(titles()).toEqual([]);
  });

  it('deletes a raw sequence only when nothing refers to it', async () => {
    await show([doc('1')], [raw('s', ['1'])]);
    expect((await menu('.raw button[mat-icon-button]'))('Löschen (wird verwendet)').disabled).toBe(true);
  });

  it('deletes an unused raw sequence after asking; a refusal is told', async () => {
    await show([], [raw('s')]);
    dialogs.confirm.mockResolvedValue(true);
    sources.delete.mockRejectedValue(new HttpErrorResponse({ status: 409, error: { documents: [{ title: 'Neues' }] } }));
    (await menu('.raw button[mat-icon-button]'))('Löschen').click();
    await settle();
    expect(sources.delete).toHaveBeenCalledWith('s');
    expect(snackBar.open.mock.calls[0][0]).toBe('Löschen: wird noch verwendet in „Neues“');
  });

  it('makes a new document from a raw sequence', async () => {
    await show([doc('1')], [raw('s', ['1']), raw('t'), raw('u', [], { status: 'uploaded' })]);
    dialogs.newDocument.mockResolvedValue({ title: 'Neu', sourceId: 't' });
    el.querySelectorAll<HTMLButtonElement>('.raw button[mat-icon-button]')[1].click();
    await settle();
    [...document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button')].find((b) => b.textContent!.includes('Neues Dokument'))!.click();
    await settle();
    const asked = dialogs.newDocument.mock.calls[0][0];
    expect([asked.sources.map((s: SourceAsset) => s.id), asked.sourceId, asked.taken]).toEqual([['s', 't'], 't', ['Dokument 1']]);
    expect(sequences.createFromSource).toHaveBeenCalledWith('p', 'Neu', 't');
  });

  it('makes the default document in one click, or after the analysis', async () => {
    await show([], [raw('s'), raw('t', [], { status: 'uploaded', length: null })]);
    sequences.createDefault.mockResolvedValueOnce({ title: 's' }).mockResolvedValueOnce(null);
    const buttons = el.querySelectorAll<HTMLButtonElement>('.raw .default');
    buttons[0].click();
    await settle();
    expect(sequences.createDefault).toHaveBeenLastCalledWith('s');
    expect(snackBar.open.mock.calls[0][0]).toBe('„s“ angelegt');
    buttons[1].click();
    await settle();
    expect(sequences.createDefault).toHaveBeenLastCalledWith('t');
    expect(el.querySelectorAll('.raw .meta')[1].textContent).toContain('wird analysiert');
    // the document is there once the analysis is
    sequences.list.mockResolvedValue([doc('9', { title: 't' })]);
    sources.list.mockResolvedValue([raw('s'), raw('t', ['t'])]);
    events.next({ entityType: 'analysis_run', payload: { source_id: 't', status: 'ready' } });
    await settle();
    await settle();
    expect(titles()).toEqual(['t']);
  });

  it('offers a reader nothing to change', async () => {
    await show([doc('1')], [raw('s')], 'reader');
    expect(el.querySelectorAll('button')).toHaveLength(0);
    expect(el.querySelector('.read-only')!.textContent).toBe('nur lesen');
  });

  it('deletes only an empty project', async () => {
    await show([], [raw('s')]);
    expect((await menu('.actions button[mat-icon-button]'))('Projekt löschen (nicht leer)').disabled).toBe(true);
  });

  it('follows an analysis', async () => {
    await show([], [raw('s', [], { status: 'uploaded', length: null })]);
    events.next({ entityType: 'analysis_run', payload: { source_id: 's', status: 'running', progress: 0.4 } });
    events.next({ entityType: 'analysis_run', payload: { source_id: 'other', status: 'running' } });
    await settle();
    expect(el.querySelector('.raw .meta')!.textContent).toContain('wird analysiert');
    sources.list.mockResolvedValue([raw('s')]);
    events.next({ entityType: 'analysis_run', payload: { source_id: 's', status: 'ready' } });
    await settle();
    await settle();
    expect(el.querySelector('.raw .meta')!.textContent).toContain('unbenutzt');
  });

  it('lists the sequences of another kind, to read and nothing to upload', async () => {
    works.list.mockResolvedValue([{ id: 'goldberg', kind: 'music', short: 'Bach', title: 'Goldberg', subtitle: '', unit: 's', length: 1, version: 1, chapters: 32, words: 9 }]);
    works.icon.mockReturnValue('icon.webp');
    await show([], [], 'owner', 'music');
    expect(works.list).toHaveBeenCalledWith('music');
    expect(el.querySelector('.document-card .title')!.textContent).toBe('Goldberg');
    expect(el.querySelector('a.document-link')!.getAttribute('href')).toBe('/projects/p/works/goldberg');
    expect(el.querySelector('.document-card img')!.getAttribute('src')).toBe('icon.webp');
    expect(el.textContent).not.toContain('Video hochladen');
    expect(el.textContent).not.toContain('Rohsequenzen');
  });
});
