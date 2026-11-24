import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter, Router } from '@angular/router';
import { Project } from '../../core/models';
import { ProjectsService } from '../../core/projects.service';
import { DialogsService } from '../../shared/dialogs';
import { contentsOf, ProjectsComponent } from './projects.component';

const project = (over: Partial<Project> = {}): Project => ({ id: 'p', name: 'Filme', archived: false, role: 'owner', documents: 0, raw_sequences: 0, ...over });

describe('contentsOf', () => {
  it.each([
    [0, 0, 'leer'],
    [1, 0, '1 Dokument'],
    [0, 1, '1 Rohsequenz'],
    [3, 2, '3 Dokumente · 2 Rohsequenzen'],
  ])('%i, %i -> %s', (documents, raw_sequences, text) => expect(contentsOf(project({ documents, raw_sequences }))).toBe(text));
});

describe('ProjectsComponent', () => {
  const api = { list: vi.fn(), create: vi.fn(), rename: vi.fn(), delete: vi.fn() };
  const dialogs = { text: vi.fn(), confirm: vi.fn() };
  const snackBar = { open: vi.fn() };
  let fixture: ComponentFixture<ProjectsComponent>;
  let el: HTMLElement;

  async function show(...projects: Project[]): Promise<void> {
    api.list.mockResolvedValue(projects);
    fixture = TestBed.createComponent(ProjectsComponent);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  }

  async function settle(): Promise<void> {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function menu(index = 0): Promise<HTMLButtonElement[]> {
    el.querySelectorAll<HTMLButtonElement>('.more')[index].click();
    await settle();
    return [...document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button')];
  }

  beforeEach(() => {
    vi.resetAllMocks();
    TestBed.configureTestingModule({
      imports: [ProjectsComponent],
      providers: [
        provideRouter([]),
        { provide: ProjectsService, useValue: api },
        { provide: DialogsService, useValue: dialogs },
        { provide: MatSnackBar, useValue: snackBar },
      ],
    });
  });

  it('lists projects with what is in them', async () => {
    await show(project(), project({ id: 'q', name: 'Musik', documents: 2, raw_sequences: 1, role: 'reader' }));
    expect([...el.querySelectorAll('.name')].map((n) => n.textContent)).toEqual(['Filme', 'Musik']);
    expect(el.querySelectorAll('.meta')[1].textContent).toBe('2 Dokumente · 1 Rohsequenz · nur lesen');
    expect(el.querySelector('a.project-link')!.getAttribute('href')).toBe('/projects/p');
  });

  it('offers a reader nothing to change', async () => {
    await show(project({ role: 'reader' }));
    expect(el.querySelector('.more')).toBeNull();
  });

  it.each([
    [project(), false, 'Löschen'],
    [project({ documents: 1 }), true, 'Löschen (nicht leer)'],
    [project({ raw_sequences: 1 }), true, 'Löschen (nicht leer)'],
    [project({ role: 'editor' }), true, 'Löschen (nur der Eigentümer)'],
  ])('deletes only an empty project, by its owner (%#)', async (p, disabled, text) => {
    await show(p);
    const [, remove] = await menu();
    expect(remove.disabled).toBe(disabled);
    expect(remove.textContent).toContain(text);
  });

  it('asks before deleting', async () => {
    await show(project());
    dialogs.confirm.mockResolvedValue(false);
    (await menu())[1].click();
    await settle();
    expect(api.delete).not.toHaveBeenCalled();
    dialogs.confirm.mockResolvedValue(true);
    (await menu())[1].click();
    await settle();
    expect(api.delete).toHaveBeenCalledWith('p');
    expect(api.list).toHaveBeenCalledTimes(2);
  });

  it('opens a new project', async () => {
    await show();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    dialogs.text.mockResolvedValue('Neu');
    api.create.mockResolvedValue(project({ id: 'neu' }));
    el.querySelector<HTMLButtonElement>('header button')!.click(); // the only button: "Speicher" is a link
    await settle();
    expect(api.create).toHaveBeenCalledWith('Neu');
    expect(navigate).toHaveBeenCalledWith(['/projects', 'neu']);
  });

  it('tells when something failed, and shows what is there now', async () => {
    await show(project());
    dialogs.text.mockResolvedValue('Anders');
    api.rename.mockRejectedValue(new HttpErrorResponse({ status: 403 }));
    (await menu())[0].click();
    await settle();
    expect(snackBar.open.mock.calls[0][0]).toBe('Umbenennen: dafür fehlt dir das Recht');
    expect(api.list).toHaveBeenCalledTimes(2);
  });

  it('says so when the server is away, instead of showing no projects', async () => {
    api.list.mockRejectedValue(new HttpErrorResponse({ status: 502 }));
    fixture = TestBed.createComponent(ProjectsComponent);
    el = fixture.nativeElement as HTMLElement;
    await settle();
    expect(el.querySelector('.error')!.textContent).toContain('der Server antwortet nicht');
    expect(el.querySelector('.empty-hint')).toBeNull();
    api.list.mockResolvedValue([project()]);
    el.querySelector<HTMLButtonElement>('.error button')!.click();
    await settle();
    expect(el.querySelector('.error')).toBeNull();
    expect(el.querySelectorAll('.project-card')).toHaveLength(1);
  });
});
