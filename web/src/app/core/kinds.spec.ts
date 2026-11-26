import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { byKind, kindOf, KindsService, setKinds } from './kinds';
import { TEST_KINDS } from './kinds.testing';

describe('kinds', () => {
  afterEach(() => setKinds([]));

  it('take an unknown one by its id', () => {
    expect(kindOf('weather')).toMatchObject({ id: 'weather', name: 'weather', many: 'Sequenzen' });
  });
  it('order projects as the list does, and by name within one kind', () => {
    setKinds(TEST_KINDS);
    const p = (kind: string, name: string) => ({ kind, name });
    expect(byKind([p('weather', 'A'), p('music', 'Music'), p('movie', 'Test 10'), p('movie', 'Test 9')]).map((x) => x.name)).toEqual(['Test 9', 'Test 10', 'Music', 'A']);
  });
  it('are asked for once, and again after a failure', async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const service = TestBed.inject(KindsService);
    const http = TestBed.inject(HttpTestingController);
    const first = service.load();
    void service.load();
    http.expectOne('/api/kinds').flush('down', { status: 502, statusText: 'Bad Gateway' });
    await first;
    expect(kindOf('music').name).toBe('music');
    const second = service.load();
    http.expectOne('/api/kinds').flush(TEST_KINDS);
    await second;
    expect(kindOf('music').many).toBe('Musikstücke');
    http.verify();
  });
});
