import { HttpErrorResponse } from '@angular/common/http';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { AdminService } from '../../core/admin.service';
import { AuthService } from '../../core/auth.service';
import { Account } from '../../core/models';
import { DialogsService } from '../../shared/dialogs';
import { suggestPassword, UsersComponent } from './users.component';

const account = (email: string, over: Partial<Account> = {}): Account => ({
  id: email[0], email, is_admin: false, created_at: '2026-11-20T10:00:00+00:00', projects: 0, owns: [], ...over,
});

describe('suggestPassword', () => {
  it('is 14 characters with no look-alikes', () => {
    const password = suggestPassword();
    expect(password).toMatch(/^[a-km-np-zA-HJ-NP-Z2-9]{14}$/);
    expect(suggestPassword(() => 0)).toBe('aaaaaaaaaaaaaa');
  });
});

describe('UsersComponent', () => {
  const admin = { users: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() };
  const dialogs = { text: vi.fn(), confirm: vi.fn() };
  let fixture: ComponentFixture<UsersComponent>;
  let el: HTMLElement;

  async function open(accounts: Account[] | HttpErrorResponse): Promise<void> {
    if (accounts instanceof HttpErrorResponse) {
      admin.users.mockRejectedValue(accounts);
    } else {
      admin.users.mockResolvedValue(accounts);
    }
    await TestBed.configureTestingModule({
      imports: [UsersComponent],
      providers: [
        provideRouter([]),
        { provide: AdminService, useValue: admin },
        { provide: DialogsService, useValue: dialogs },
        { provide: MatSnackBar, useValue: { open: vi.fn() } },
        { provide: AuthService, useValue: { user: signal({ id: 'a', email: 'ana@example.com', is_admin: true }), refreshUser: vi.fn() } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(UsersComponent);
    el = fixture.nativeElement as HTMLElement;
    await fixture.whenStable();
    fixture.detectChanges();
  }

  beforeEach(() => vi.resetAllMocks());

  it('lists the accounts, the admins marked, and what each owns', async () => {
    await open([account('ana@example.com', { is_admin: true }), account('bo@example.com', { projects: 4, owns: ['A', 'B', 'C'] })]);
    expect(el.querySelector('.count')!.textContent).toContain('2 Konten · 1 Admin');
    expect(el.querySelectorAll('.admin-chip')).toHaveLength(1);
    expect(el.querySelectorAll('.account')[1].querySelector('.details')!.textContent).toContain('in 4 Projekten');
    expect(el.querySelectorAll('.account')[1].querySelector('.details')!.textContent).toContain('Projekt-Admin von A, B und 1 weiteren');
  });

  it('says it is for admins only', async () => {
    await open(new HttpErrorResponse({ status: 403 }));
    expect(el.querySelector('.notice')!.textContent).toContain('nur für Admins');
    expect(el.querySelector('.list')).toBeNull();
  });

  it('makes an account and shows its password once', async () => {
    await open([account('ana@example.com', { is_admin: true })]);
    (el.querySelector('.page-header button') as HTMLButtonElement).click();
    fixture.detectChanges();
    const component = fixture.componentInstance as unknown as { email: { set(v: string): void }; password(): string; create(): Promise<void> };
    expect(component.password()).toHaveLength(14);
    component.email.set('neu@example.com');
    admin.create.mockResolvedValue(account('neu@example.com'));
    await component.create();
    fixture.detectChanges();
    expect(admin.create).toHaveBeenCalledWith('neu@example.com', component.password(), false);
    expect(el.querySelector('.made code')!.textContent).toBe(component.password());
    expect(el.querySelector('form.create')).toBeNull();
    expect(el.querySelectorAll('.account')).toHaveLength(2);
  });

  it('names the projects an account is the only admin of when it cannot go', async () => {
    await open([account('ana@example.com', { is_admin: true }), account('bo@example.com')]);
    dialogs.confirm.mockResolvedValue(true);
    admin.remove.mockRejectedValue(new HttpErrorResponse({ status: 409, error: { projects: ['Film'] } }));
    const component = fixture.componentInstance as unknown as { remove(a: Account): Promise<void> };
    await component.remove(account('bo@example.com'));
    fixture.detectChanges();
    expect(el.querySelector('.error')!.textContent).toContain('einziger Projekt-Admin von „Film“');
    expect(el.querySelectorAll('.account')).toHaveLength(2);
  });
});
