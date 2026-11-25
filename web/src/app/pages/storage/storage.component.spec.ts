import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { RawSequenceUsage, StorageReport } from '../../core/models';
import { SourcesService } from '../../core/sources.service';
import { DialogsService } from '../../shared/dialogs';
import { bytes, StorageComponent } from './storage.component';

describe('bytes', () => {
  it.each([[0, '0 B'], [999, '999 B'], [1000, '1 KB'], [1449, '1,4 KB'], [12_400_000, '12 MB'], [999_600, '1 MB'], [1_358_900_000, '1,4 GB'], [5e15, '5.000 TB']])('%i -> %s', (n, text) => expect(bytes(n)).toBe(text));
});

const raw = (id: string, over: Partial<RawSequenceUsage> = {}): RawSequenceUsage => ({
  id, project_id: 'p', filename: `${id}.mp4`, length: 1, status: 'ready', original: 1000, pictures: 100, leftovers: 0, shared: false, documents: [], used_ranges: [], ...over,
});
const used = [{ id: 'd', title: 'Dok', project_id: 'p' }];

describe('StorageComponent', () => {
  const sources = { storage: vi.fn(), tidy: vi.fn(), delete: vi.fn() };
  const dialogs = { confirm: vi.fn() };
  const snackBar = { open: vi.fn() };
  let fixture: ComponentFixture<StorageComponent>;
  let el: HTMLElement;

  const report = (rows: RawSequenceUsage[], over: Partial<StorageReport> = {}): StorageReport => ({
    disk: { total: 10, free: 5 }, total: 5000, documents: [],
    projects: [{ id: 'p', name: 'Filme', role: 'owner' }, { id: 'r', name: 'Fremdes', role: 'reader' }], raw_sequences: rows, ...over,
  });

  async function settle(): Promise<void> {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function show(...rows: RawSequenceUsage[]): Promise<void> {
    sources.storage.mockResolvedValue(report(rows));
    fixture = TestBed.createComponent(StorageComponent);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  }

  const names = () => [...el.querySelectorAll('.name')].map((n) => n.textContent);
  const boxes = () => [...el.querySelectorAll<HTMLInputElement>('.row input[type=checkbox]')];
  const button = (text: string) => [...el.querySelectorAll<HTMLButtonElement>('.summary button')].find((b) => b.textContent!.includes(text));

  beforeEach(() => {
    vi.resetAllMocks();
    TestBed.configureTestingModule({
      imports: [StorageComponent],
      providers: [provideRouter([]), { provide: SourcesService, useValue: sources }, { provide: DialogsService, useValue: dialogs }, { provide: MatSnackBar, useValue: snackBar }],
    });
  });

  it('shows the largest first, and only unused ones of one’s own can be chosen', async () => {
    await show(raw('a'), raw('b', { original: 9000, documents: used }), raw('c', { project_id: 'r', original: 5000 }), raw('d', { original: 0, pictures: 0 }));
    expect(names()).toEqual(['b.mp4', 'c.mp4', 'a.mp4', 'd.mp4']);
    expect(boxes().map((b) => b.disabled)).toEqual([true, true, false, false]);
    expect([...el.querySelectorAll('.row')].map((r) => r.textContent!.includes('Video fehlt'))).toEqual([false, false, false, true]);
  });

  it('filters what can be tidied', async () => {
    await show(raw('a'), raw('b', { documents: used }), raw('c', { documents: used, leftovers: 10 }));
    el.querySelector<HTMLInputElement>('.section-head input')!.click();
    await settle();
    expect(names()).toEqual(['c.mp4', 'a.mp4']);
  });

  it('deletes the chosen ones after asking, going on after a failure', async () => {
    await show(raw('a'), raw('b'), raw('c', { documents: used }));
    boxes()[0].click();
    boxes()[1].click();
    await settle();
    dialogs.confirm.mockResolvedValueOnce(false);
    button('2 Rohsequenzen löschen (2,2 KB)')!.click();
    await settle();
    expect(sources.delete).not.toHaveBeenCalled();
    dialogs.confirm.mockResolvedValueOnce(true);
    sources.delete.mockRejectedValueOnce(new HttpErrorResponse({ status: 409, error: { documents: used } }));
    sources.storage.mockResolvedValue(report([raw('a', { documents: used }), raw('c', { documents: used })]));
    button('Rohsequenzen löschen')!.click();
    await settle();
    await settle();
    expect(sources.delete.mock.calls.map((c) => c[0])).toEqual(['a', 'b']);
    expect(snackBar.open.mock.calls[0][0]).toBe('Löschen von „a.mp4“: wird noch verwendet in „Dok“');
    expect(button('löschen')).toBeUndefined(); // nothing chosen any more
  });

  it('counts nothing as freed for files another one has too', async () => {
    await show(raw('a', { shared: true }));
    boxes()[0].click();
    await settle();
    expect(button('1 Rohsequenz löschen (0 B)')).toBeDefined();
  });

  it('tidies leftovers, only where one may', async () => {
    await show(raw('a', { leftovers: 300, documents: used }), raw('b', { leftovers: 700, project_id: 'r' }));
    dialogs.confirm.mockResolvedValue(true);
    sources.storage.mockResolvedValue(report([raw('a', { documents: used })], { total: 4700 }));
    button('Reste löschen (300 B)')!.click();
    await settle();
    await settle();
    expect(sources.tidy.mock.calls.map((c) => c[0])).toEqual(['a']);
    expect(snackBar.open.mock.calls[0][0]).toBe('300 B frei geworden');
  });

  it('says so when it cannot be loaded', async () => {
    sources.storage.mockRejectedValue(new HttpErrorResponse({ status: 502 }));
    fixture = TestBed.createComponent(StorageComponent);
    el = fixture.nativeElement as HTMLElement;
    await settle();
    expect(el.querySelector('.error')).not.toBeNull();
  });
});
