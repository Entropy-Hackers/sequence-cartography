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
    path: 'projects/:id/works/:work',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/work/work.component').then((m) => m.WorkComponent),
  },
  {
    path: 'storage',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/storage/storage.component').then((m) => m.StorageComponent),
  },
  { path: '**', redirectTo: 'projects' },
];
