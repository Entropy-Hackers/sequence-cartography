import { Routes } from '@angular/router';
import { authGuard } from './core/auth.guard';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'projects' },
  { path: 'login', loadComponent: () => import('./pages/login/login.component').then((m) => m.LoginComponent) },
  {
    path: 'projects',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/projects/projects.component').then((m) => m.ProjectsComponent),
  },
  {
    path: 'projects/:id',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/atlas/atlas.component').then((m) => m.AtlasComponent),
  },
  {
    path: 'projects/:id/sequences/:sequenceId',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./pages/sequence-viewer/sequence-viewer.component').then((m) => m.SequenceViewerComponent),
  },
  {
    path: 'users',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/users/users.component').then((m) => m.UsersComponent),
  },
  {
    path: 'storage',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/storage/storage.component').then((m) => m.StorageComponent),
  },
  // the workshop and its book view are gone (docs/konzept-sequenzarten.md)
  { path: 'werkstatt', redirectTo: '/projects' },
  { path: 'werkstatt/:id', redirectTo: '/projects' },
  { path: '**', redirectTo: 'projects' },
];
