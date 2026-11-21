# web

The Sequence Cartography Atlas: Angular 19 standalone + Material M3
(violet/magenta, dark by default). Talks to the `api/` Flask backend
over plain `fetch`/`HttpClient` -- no server-side rendering, no build
step beyond `ng build`.

## Development

Run the API (`api/`) and a worker (`workers/video/`) separately first
(see their READMEs), then:

```bash
ng serve --proxy-config proxy.conf.json
```

`proxy.conf.json` forwards `/auth`, `/projects`, `/sources`,
`/sequences`, `/analysis-runs` and `/events` to the API so the dev
server and the API can run on different ports without CORS.

## Structure

- `src/app/core/` -- auth (JWT in localStorage), the per-resource HTTP
  services, the SSE `EventsService`, and the light/dark `ThemeService`.
- `src/app/shared/spiral-card/` -- the Atlas's one recurring visual: a
  sequence as a single continuous spiral from its start (center) to its
  end (rim), scenes as colored arcs, cuts as tick marks. `spiral-math.ts`
  is framework-free and has its own fast unit tests (`spiral-math.spec.ts`);
  the component itself only turns that geometry into SVG.
- `src/app/pages/` -- login/register, the project list, the Atlas (per
  project: upload a source, watch it analyze live over SSE, spawn a
  sequence from a ready source), and a minimal sequence viewer (spiral
  navigator + `<video>`, click a point on the spiral to seek).

## Testing

```bash
ng build   # also does full template type-checking
ng test    # Vitest in Node + jsdom, no browser needed (same as npm test)
```

Specs sit next to the code (`*.spec.ts`). Pure modules are tested
against a simple model of what they mean, with property tests
(`fast-check`) where an operation has laws (e.g. cutting text and
pasting it back gives the original formatting). Components are tested
sparingly with `TestBed` in jsdom; caret, typing and real line breaking
belong to browser E2E tests, see `docs/testkonzept.md`.

`.npmrc` sets `legacy-peer-deps`: npm 10 cannot resolve vitest's optional
peers otherwise, and `npm ci` has to match how the lock file was made.
