import { HttpErrorResponse } from '@angular/common/http';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA } from '@angular/material/dialog';
import { AuthService } from '../core/auth.service';
import { ProjectMember, ProjectRole } from '../core/models';
import { ProjectsService } from '../core/projects.service';
import { MembersDialogComponent } from './members-dialog.component';

const member = (email: string, role: ProjectRole): ProjectMember => ({ user_id: email[0], email, role });

describe('MembersDialogComponent', () => {
  const projects = { members: vi.fn(), addMember: vi.fn(), setMemberRole: vi.fn(), removeMember: vi.fn() };
  let fixture: ComponentFixture<MembersDialogComponent>;
  let el: HTMLElement;

  async function open(role: ProjectRole, members: ProjectMember[]): Promise<void> {
    projects.members.mockResolvedValue(members);
    await TestBed.configureTestingModule({
      imports: [MembersDialogComponent],
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: { projectId: 'p', projectName: 'Filme', role } },
        { provide: ProjectsService, useValue: projects },
        { provide: AuthService, useValue: { user: signal({ id: 'a', email: 'ana@example.com', is_admin: false }) } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(MembersDialogComponent);
    el = fixture.nativeElement as HTMLElement;
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const emails = () => [...el.querySelectorAll('.member .email')].map((e) => e.textContent!.trim());

  beforeEach(() => vi.resetAllMocks());

  it('lists admins first, and only shows the rights to someone who is not one', async () => {
    await open('reader', [member('zoe@example.com', 'reader'), member('bo@example.com', 'owner'), member('ana@example.com', 'editor')]);
    expect(emails()).toEqual(['bo@example.com', 'ana@example.com', 'zoe@example.com']);
    expect([...el.querySelectorAll('.role-label')].map((r) => r.textContent!.replace(/^[a-z_]+/, ''))).toEqual(['Projekt-Admin', 'Bearbeiter', 'Betrachter']);
    expect(el.querySelector('mat-select')).toBeNull();
    expect(el.querySelector('form.add')).toBeNull();
    expect(el.querySelector('.member .me')!.closest('.member')!.textContent).toContain('ana@example.com');
  });

  it('lets a project admin add someone, and says when there is no such account', async () => {
    await open('owner', [member('ana@example.com', 'owner')]);
    projects.addMember.mockRejectedValueOnce(new HttpErrorResponse({ status: 404 }));
    const component = fixture.componentInstance as unknown as { email: { set(v: string): void }; add(): Promise<void> };
    component.email.set(' Neu@Example.com ');
    await component.add();
    fixture.detectChanges();
    expect(projects.addMember).toHaveBeenCalledWith('p', 'neu@example.com', 'editor');
    expect(el.querySelector('.error')!.textContent).toContain('Kein Konto mit dieser E-Mail');

    projects.addMember.mockResolvedValueOnce(member('neu@example.com', 'editor'));
    await component.add();
    fixture.detectChanges();
    expect(emails()).toEqual(['ana@example.com', 'neu@example.com']);
    expect(el.querySelector('.error')).toBeNull();
  });

  it('keeps the only project admin one', async () => {
    await open('owner', [member('ana@example.com', 'owner'), member('bo@example.com', 'reader')]);
    const removes = [...el.querySelectorAll<HTMLButtonElement>('.member button')];
    expect(removes.map((b) => b.disabled)).toEqual([true, false]);
    removes[1].click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(projects.removeMember).toHaveBeenCalledWith('p', 'b');
    expect(emails()).toEqual(['ana@example.com']);
  });

  it('stops offering changes once one has given up being a project admin', async () => {
    await open('owner', [member('ana@example.com', 'owner'), member('bo@example.com', 'owner')]);
    projects.setMemberRole.mockResolvedValue(member('ana@example.com', 'editor'));
    const component = fixture.componentInstance as unknown as { setRole(m: ProjectMember, r: ProjectRole): Promise<void> };
    await component.setRole(member('ana@example.com', 'owner'), 'editor');
    fixture.detectChanges();
    expect(projects.setMemberRole).toHaveBeenCalledWith('p', 'a', 'editor');
    expect(el.querySelector('mat-select')).toBeNull();
  });
});
