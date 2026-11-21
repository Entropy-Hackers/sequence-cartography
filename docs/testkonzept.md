# Testkonzept: Unit-Tests

Stand: 2026-11-21 · Bezug: [Bauauftrag](spec/Bauprompt_Sequenzrolle_und_Leseseite.md) Abschnitte 9 und 10, [Architektur](architecture.md), [Code-Review](review/2026-11-21/README.md)

Der Bauauftrag verlangt zwei Dinge, die dieses Konzept trägt:

- Abschnitt 9: „Medien- und Geometriefunktionen sollen unabhängig von UI und Datentransport testbar sein.“
- Abschnitt 10: eine „kleine reproduzierbare Testsammlung für den Tag-Algorithmus, die geometrische Positionstreue, den Umbruch, die Schnittoperationen, mehrstimmige Ereignisse und die Rollenprüfung“.

Dieses Dokument regelt die **Unit-Tests**. End-to-End-Tests im Browser werden hier nur abgegrenzt (Abschnitt 7).

## 1. Ist-Stand

| Paket | Werkzeug | Tests | Lücke |
|---|---|---|---|
| `core/` | pytest | 57 (Hierarchie, Platzierungen, Gliederung, Textläufe; Gliederung und Textläufe gegen gemeinsame Vektoren) | keine Eigenschaftstests; Schnittoperationen und Gleichzeitigkeit fehlen noch im Code |
| `api/` | pytest, Flask-Testclient, SQLite im Speicher | 89 (Routen; Textläufe gegen gemeinsame Vektoren) | läuft nur gegen SQLite, Produktion ist PostgreSQL (JSON-Spalten, Enums, `ON DELETE`-Verhalten unterscheiden sich, siehe Kommentar in `delete_style`); keine Migrationstests; Rollen nur stichprobenartig geprüft |
| `workers/video/` | pytest | 43 (nur Icon-Geometrie gegen gemeinsame Vektoren) | Szenenerkennung, OM-Planung, Zeitumrechnung, Clip teilen/verbinden ungetestet |
| `src/seqcarto` (Altpaket) + `tests/` | pytest | 8 | wird mit dem Umzug in `workers/video` hinfällig |
| `web/` | Vitest + jsdom (seit Schritt 1, vorher Karma + Jasmine) | 6 Dateien, 120 Fälle (davon 58 aus gemeinsamen Vektoren) | die reinen Module `text-runs`, `undo-history`, `spiral`, `models` und das Gliederungs-Panel; die Editor-Logik steckt noch in einer Komponente mit 5 313 Zeilen und ist so nicht einzeln testbar |
| CI | — | — | es gibt keinen automatischen Lauf |

Der Editor-Code enthält **67 Kommentare** der Art „found live: …“. Das sind Fehler, die erst im Browser aufgefallen sind. Jeder davon ist ein Kandidat für einen Regressionstest, und die meisten wären als Unit-Test billiger zu haben gewesen als im Live-Test.

## 2. Grundsätze

1. **Was ein Unit-Test hier ist:** deterministisch, ohne Netz, ohne Datenbank-Server, ohne Browser-Layout. Einzelne Tests brauchen unter 50 ms, die ganze Unit-Sammlung unter 60 s.
2. **Entscheiden und Messen trennen.** Wo Code den Browser oder die Medien braucht, wird er geteilt in *Messen* (dünner Adapter: DOM-Boxen lesen, Frames dekodieren), *Entscheiden* (reine Funktion über Daten) und *Anwenden* (Adapter). Unit-getestet wird das Entscheiden. Das ist dieselbe Regel wie „Kernlogik ohne UI und Transport“ in der Architektur, angewandt auch auf den Client.
3. **Gemeinsame Testvektoren** für Python und TypeScript unter `spec/fixtures/`, wie in der Architektur vorgesehen. Wo dieselbe Rechnung in beiden Sprachen existiert, z. B. die Spiralgeometrie in `icon.py` und `spiral.ts`, prüfen beide Seiten gegen dieselben JSON-Dateien. Nur so ist „geometrische Positionstreue“ über die Sprachgrenze nachweisbar.
4. **Eigenschaften statt nur Beispiele** für Invarianten: Hypothesis in Python, fast-check in TypeScript. Beispiele dokumentieren, Eigenschaften finden die Randfälle.
5. **Nur synthetisches Material:** Videos aus `ffmpeg -f lavfi`, Audio aus numpy, FASTA, Libretto und MusicXML als kleine Handdateien. Erzeugt wird es zur Testzeit, mit Cache im Build-Verzeichnis. Kommerzielle Filme kommen nicht ins Repo und nicht in Tests.
6. **Ein Befund, ein Test:** Jeder live gefundene Fehler bekommt einen Test auf der niedrigsten Ebene, auf der er sich zeigen lässt, bevor er behoben wird.
7. Testnamen beschreiben Verhalten (`test_tag_past_the_sequence_end_is_rejected_not_stored`). Bezüge auf den Bauauftrag stehen im Docstring, wie bisher.

## 3. Python

### 3.1 `core/`: das formatneutrale Modell

Bestehende Beispieltests bleiben. Dazu kommen Eigenschaftstests (Hypothesis):

| Funktion | Eigenschaft |
|---|---|
| `insert` | Gesamtlänge = alte Länge + Cliplänge; jede Position vor `at` zeigt auf dieselbe Quellstelle wie vorher; jede Position danach auf die vorher um die Cliplänge frühere; keine Platzierung mit Länge 0 |
| `resolve_position` | für jede Position in `[0, Länge)` liegt die Quellposition im Bereich der gefundenen Platzierung; Hin- und Rückweg ergeben die Ausgangsposition |
| `build_hierarchy` | jeder Abschnitt liegt in seinem Elternabschnitt; Geschwister überlappen nicht; Ebene des Kindes > Ebene des Elternteils; Reihenfolge = Reihenfolge der Tags nach `(at, ordinal)` |
| `build_outline` | Adressen eindeutig, lexikographisch nach Leseordnung, Präfix = Adresse des Elternteils; unabhängig davon, in welcher Reihenfolge die Tags übergeben werden |

Mit M5 und M6 kommen hinzu (Tests vor dem Code): Ausschnitt kopieren über eine Platzierungsgrenze, Einfügen mitten in eine Platzierung (Beispiel aus Bauauftrag §8 als fester Fall), Clip teilen/verbinden auf Platzierungsebene, Austauschformat hin und zurück, mehrstimmige Ereignisse (gleiche Achsenposition, über Zeilengrenzen gehaltene Note, gleiche Einsatzabstände nach dem Kopieren).

### 3.2 `api/`

Drei Schichten:

1. **Reine Hilfsfunktionen ohne Flask**: `_merge_page`, `_merge_level_names`, `_parse_runs` (UTF-16-Längen), `_effective_outline_level`. Sie werden dafür aus `blueprints/sequences.py` in ein Modul `seqcarto_api/rules.py` gezogen und dort tabellengetrieben getestet.
2. **Routentests** (heute schon vorhanden) laufen weiter standardmäßig gegen SQLite. Eine Fixture-Variable `SEQCARTO_TEST_DATABASE_URL` schaltet auf PostgreSQL um, jeder Test in einer eigenen Transaktion mit Rollback. In CI laufen beide Varianten.
3. **Rollenmatrix** (Bauauftrag §10 „Rollenprüfung“): Ein einziger parametrisierter Test erzeugt aus `app.url_map` **alle** Routen und prüft jede gegen Eigentümer, Bearbeiter, Leser, Nichtmitglied und anonym. Erwartet wird, dass Leser nur lesen, Nichtmitglieder nichts sehen (auch keine Derivat- und Quelldateien) und fremde Projekt-IDs keinen Zugriff verleihen. Eine neue Route ohne Eintrag in der Erwartungstabelle lässt den Test scheitern; so kann keine Route ungeprüft dazukommen.

Dazu **Migrationstests** gegen PostgreSQL: `upgrade head` auf leerer Datenbank, `downgrade -1` und wieder `upgrade`. Datenmigrationen bekommen einen eigenen Test mit vorbereiteten Zeilen, z. B. `c9d0e1f2a3b4`: H1–H4 erhalten ihre Ebene, ein vorhandener eigener Wert bleibt.

### 3.3 `workers/video/`

`tasks.py` mischt Datenbank, Dateien und Rechnung. Zuerst wird die Rechnung herausgezogen: `plan_derivatives(scenes, fps, frame_times) -> list[DerivativePlan]`, `frames_to_interval(s, e, frame_times)`. Dann:

| Test | Material | Prüfung |
|---|---|---|
| Szenenerkennung | Testclip mit den ffmpeg-Parametern aus `deploy/revival/scripts/make-testclip.sh`, aber mit lokalem ffmpeg statt des Altstack-Images (Schnitte bei Frame 150, 300, 450) | genau diese Schnitte, keine weiteren |
| Zeitumrechnung | Tabellen | halboffene Intervalle, letzter Frame endet am Medienende; konstante fps gegenüber echten Frame-Zeitstempeln (VFR-Clip aus lavfi mit `setpts`) |
| `plan_scene` / `Geometry` | Zahlen | Keyframes alle ~5 s, 5 Thumbnails pro Keyframe, Breite = Spalten × 500 px, Bildhöhe aus Seitenverhältnis |
| Clip teilen/verbinden | Planung | Grenze auf Frame gerastert, beide Hälften ≥ `MIN_CLIP_MS`, Verbinden nur bei lückenlosen Nachbarn |
| Atlas-Icon | `spec/fixtures/spiral.json` | Pixel bei Bruchteil `t` liegt dort, wo `spiral.ts` ihn auch zeichnet |

Tests, die ffmpeg oder OpenCV brauchen, bekommen den Marker `@pytest.mark.media` und laufen in CI in einem eigenen Job. Lokal bleiben sie schnell, weil die Clips nur 6–30 s lang und gecacht sind.

## 4. TypeScript: `web/`

### 4.1 Werkzeug: Vitest statt Karma

Karma braucht einen Chrome, den der Server nicht hat, und Jasmine bringt keine Eigenschaftstests mit. Angular bringt mit `@angular/build:unit-test` einen Vitest-Runner mit; der Builder ist im Projekt bereits installiert. Nötig sind `vitest` und `jsdom` als Dev-Abhängigkeiten, der `test`-Builder in `angular.json` und `npm test` → `ng test`. Reine Module laufen in Node ohne DOM, Komponententests in jsdom. Jasmine und Karma fallen weg.

### 4.2 Sofort testbar (vorhandene reine Module)

| Modul | Fälle |
|---|---|
| `text-runs.ts` | `normalizeRuns` ist idempotent und lückenlos; `sliceRuns` + `removeRange` zusammen ergeben den Ausgangstext; `applyRunPatch` formatiert genau `[from, to)`; Emoji-Offsets in UTF-16 (gemeinsamer Vektor mit `_parse_runs`) |
| `undo-history.ts` | Tippen wird nur bei gleichem Text, innerhalb von 8 s und lückenloser Revisionskette zusammengefasst; neue Aktion leert Redo; ein Schritt gilt nur bei passender aktueller Revision; Redo nach Undo erwartet die Revert-Revision |
| `spiral.ts` | Hin- und Rückweg `t → Punkt → t` exakt; Start oben in der Mitte, im Uhrzeigersinn; gemeinsamer Vektor mit `icon.py` |
| `models.ts` | Vorrang in `effectiveTextStyle`: Zeichenstil < Absatzstil < eigene Formatierung; `omTilesFromDerivatives` sortiert und zählt Spalten |
| `outline-panel.component.ts` | Tiefe und „hat Vorgänger“ aus `parent_index`; aktive Kette; Klick auf die Rolle ergibt die Position (über `spiralFraction`) |

### 4.3 Aus dem Editor herauslösen, mit Tests vorweg

Die Komponente wird schrittweise zerlegt. Vor jedem Herauslösen kommt ein **Charakterisierungstest**, der das heutige Verhalten festhält; danach wird verschoben, und der Test bleibt grün.

| neues Modul | Inhalt (heute in `sequence-viewer.component.ts`) | Beispielfälle |
|---|---|---|
| `flow-model.ts` | Gruppierung Tags + Clips → Absätze (`flowParagraphs`), `tagKey`, Ordinal für einen neuen Absatz an einer Lücke, Absatz zum Cursor (`paragraphTag`), Abschnitt zum Absatz (`sectionTagIdAt`), Ziel beim Verschieben einer Grenze, gültige Teil- und Verbindungsstellen | mehrere leere Absätze an einer Position; Absatz am Sequenzende; Grenze nicht über den Nachbarabsatz hinaus; Text in der Lücke bleibt beim Absatz davor |
| `text-render.ts` | `keepSpaces`, `textHtml`, `runsHtml` | geschützte Leerzeichen an Anfang, Ende, Tab und `\n`; **`<script>` und `"` im Titel werden escaped** (das HTML geht ungeprüft in `innerHTML`); nur erlaubte Farben und Schriften |
| `pagination.ts` | Entscheidungsteil von `paginate`: Eingabe sind Zeilenboxen `{top, bottom, paragraphStart, continuation, forcedBreak}` und Seitengeometrie, Ausgabe sind die Verschiebungen | Zeile über den unteren Rand → nächste Seite; erzwungener Umbruch nur, wenn nicht schon Seitenanfang; Zeile höher als eine Seite bleibt; Fortsetzungszeile eines Texts bricht im Text; Seitenzahl |
| `justify.ts` | Blocksatz: Lücken am Zeilenrand ohne Breite, Restbreite auf innere Lücken verteilt | letzte Zeile nicht gesperrt; nie ein Wort in die nächste Zeile schieben |
| `book-geometry.ts` | Spalten, Slots, Zeilen, Seite einer Box in der Buchansicht | Seite 1 allein rechts; gerade Slotzahl; WebKit-Reservespalte |
| `feature-diff.ts` | Planung von `restoreFeatures` | Zuordnung nach Typ und Bereich statt ID; Löschen, Ändern, Neuanlegen; Doppelte |
| `keymap.ts` | Tastenereignis → Befehl | Strg+Alt+Ziffer über `code` (Mac: Alt ändert `key`); Cmd vs. Strg; Shift+Enter vs. Strg/Cmd+Enter; Alt+Shift+Pfeile |

Die DOM-Teile (Caret, `contenteditable`, echter Zeilenumbruch des Browsers) bleiben in der Komponente und werden durch E2E-Tests abgesichert, nicht durch Unit-Tests mit nachgebautem DOM.

### 4.4 Komponenten- und Servicetests

Sparsam. `SequencesService` mit `HttpTestingController`: Jede Methode sendet genau den erwarteten Body (`expected_revision_id`, nur gesetzte Felder, `style` nur wenn nicht leer). Für das Gliederungs-Panel: Aktionen werden mit dem richtigen Abschnitt gemeldet, deaktivierte Knöpfe an den Rändern (Ebene 1, kein Vorgänger).

## 5. Bauauftrag §10 → Tests

| geforderte Testsammlung | wo |
|---|---|
| Tag-Algorithmus | `core` Hierarchie und Gliederung (Beispiele + Eigenschaften), Vektoren `spec/fixtures/outline.json`, gegen dieselben Vektoren `flow-model.ts` |
| geometrische Positionstreue | `spec/fixtures/spiral.json` gegen `spiral.ts` und `icon.py`; Zeitumrechnung im Worker; `resolve_position` Hin und Rück |
| Umbruch | `pagination.ts`, `justify.ts`; Zeilen- und Seitenumbruch als Absatzattribut in den API-Tests |
| Schnittoperationen | `core.placement` (insert, später split/join/copy) mit Eigenschaften; Worker-Planung |
| mehrstimmige Ereignisse | mit M6: `core`-Modell für Ereignisse an gleicher Position, MusicXML-Importer mit Akkord, zwei Stimmen, übergebundener Note |
| Rollenprüfung | Rollenmatrix über alle Routen (§3.2) |

## 6. Gemeinsame Testvektoren

Eine Datei pro Thema, ein Fall pro Eintrag, sprachneutral:

```json
{
  "name": "act and scene at one position, later a second act",
  "length": 100,
  "headings": [
    {"id": "akt1", "at": 0, "ordinal": 0, "rank": 1, "title": "Akt I"},
    {"id": "sz1", "at": 0, "ordinal": 1, "rank": 2, "title": "Szene 1"},
    {"id": "akt2", "at": 70, "ordinal": 0, "rank": 1, "title": "Akt II"}
  ],
  "expect": [
    {"id": "akt1", "start": 0, "end": 70, "address": "1"},
    {"id": "sz1", "start": 0, "end": 70, "address": "1.1"},
    {"id": "akt2", "start": 70, "end": 100, "address": "2"}
  ]
}
```

Vorhanden (Schritt 2): `outline.json`, `runs-utf16.json`, `spiral.json`, siehe `spec/fixtures/README.md`. Weitere Themen: `placement.json`, `frames-to-ms.json`. Python liest sie mit `pytest.mark.parametrize`, TypeScript mit `it.each`.

## 7. Abgrenzung: was keine Unit-Tests sind

- **E2E im Browser** (Caret, Tippen, Auswahl, Buchansicht, Undo-Tastatur, Konflikt zweier Tabs): Playwright mit Firefox, WebKit (Safari-Fehler waren häufig) und Chromium. Ein eigenes Testprojekt pro Lauf wird über die API angelegt. Die Live-Prüfungen aus M4 (Selenium, 35 Fälle) werden dorthin übertragen.
- **Performance** (Bauauftrag §9 „viele tausend Tags“, „langer Medienfall“): als eigener, nicht blockierender Job mit den synthetischen 10- und 50-Minuten-Videos und festen Budgets aus dem Code-Review (Tastendruck bis Frame, erstes Layout, Schreiblatenz).

## 8. Infrastruktur

| Befehl | Inhalt |
|---|---|
| `cd core && uv run pytest` | core |
| `cd api && uv run pytest` | API gegen SQLite; mit `SEQCARTO_TEST_DATABASE_URL` gegen PostgreSQL |
| `cd workers/video && uv run pytest -m "not media"` / `-m media` | Worker rein / mit ffmpeg |
| `cd web && npm test` | Vitest |

**CI (GitHub Actions)**, bei jedem Push und Pull Request:

1. `python`: Matrix über `core`, `api`, `workers/video`, Python 3.12 (wie die Images), `uv sync --frozen`, sobald `uv.lock` committet ist.
2. `api-postgres`: PostgreSQL 16 als Service-Container, Routentests und Migrationstests.
3. `media`: ffmpeg per apt, Worker-Tests mit Marker `media`.
4. `web`: `npm ci`, `ng test`, `ng build`.

**Abdeckung als Richtwert, nicht als Tor:** `core` ≥ 95 % Zweige, reine Web-Module ≥ 90 %, `api` ≥ 85 %. Komponenten werden nicht gemessen; dort zählen die E2E-Fälle.

## 9. Fahrplan

| Schritt | Inhalt | Aufwand |
|---|---|---|
| 1 | ✔ Vitest einrichten, Tests für `text-runs`, `undo-history`, `spiral`, `models`, `outline-panel`; Karma entfernen | ½ Tag |
| 2 | ✔ `spec/fixtures/` mit `outline`, `runs-utf16`, `spiral`; Python- und TS-Seite lesen sie | ½ Tag |
| 3 | Rollenmatrix aus `url_map`, API-Hilfsfunktionen in `rules.py`, PostgreSQL-Variante, Migrationstests | 1 Tag |
| 4 | Worker: Rechnung aus `tasks.py` lösen, Tests mit dem synthetischen Clip | 1 Tag |
| 5 | CI-Workflow mit den vier Jobs | ½ Tag |
| 6 | Editor zerlegen, Modul für Modul mit Charakterisierungstests: `text-render`, `keymap`, `flow-model`, `feature-diff`, `book-geometry`, `pagination`, `justify` | fortlaufend, je ½–1 Tag |
| 7 | Hypothesis/fast-check-Eigenschaften für `core` und `flow-model` | ½ Tag |

Schritte 1–5 liefern in rund vier Tagen eine Sammlung, die Bauauftrag §10 weitgehend abdeckt (ohne mehrstimmige Ereignisse, die erst mit M6 Code haben). Schritt 6 ist zugleich die Zerlegung, die das Code-Review für die Performance empfiehlt: Das Herauslösen von `pagination.ts` ist die Voraussetzung für das inkrementelle Layout.
