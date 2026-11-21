# Code-Review Sequence Cartography — 21.11.2026

Stand: Branch `integrate/video-score` nach Abschluss von M4. Zwei Blickrichtungen:

- **A. Performance** — gemessen, nicht geschätzt. Die Messwerte stehen jeweils dabei.
- **B. Verallgemeinerung auf weitere Sequenzformate**, am Beispiel einer reinen Audio-Sequenz. Dazu gehört ein lauffähiger Prototyp für ein „Melodiebild“, das Audio-Gegenstück zum OM-Bild ([`am_image_prototype.py`](am_image_prototype.py)).

Am Ende folgen weitere Befunde zu Korrektheit, Reproduzierbarkeit und Wartbarkeit (C) und eine Reihenfolge für die Umsetzung (D).

## Kurzfassung

| # | Befund | Wirkung | Aufwand |
|---|---|---|---|
| A1 | Jede Schreiboperation kopiert alle Tags und Platzierungen in eine neue Revision. Tippen speichert alle 600 ms. | Speicher und Latenz wachsen mit Dokumentgröße × Bearbeitungen. Eine Sequenz hat 842 Revisionen mit 18 870 Tag-Zeilen für 28 lebende Tags. | mittel |
| A2 | Keine Indizes auf Fremdschlüsseln (`structure_tags.revision_id` u. a.) | Jede Revisionsabfrage durchsucht die ganze Tabelle; das wächst linear mit der Historie. | **klein**, sofort |
| A3 | Jede Schreibantwort enthält die ganze Sequenz | 53 KB und ~100 ms pro gespeichertem Tippen bei 200 Absätzen | klein–mittel |
| A4 | Kachelbilder ohne Detailstufen. Der Bild-Endpunkt lädt alle Derivate der Quelle. | Pro Kachel 47 KB bei 618 px Höhe, angezeigt mit ~56 px; 20 ms Serverzeit pro Bild | mittel |
| A5 | Das Layout misst bei jeder Änderung das ganze Dokument, die Paginierung pro Seite erneut | Tastendruck bis Frame: 34 ms bei 300 Clips, **666 ms** bei 1 500 Clips (Seitenbreite). 5× mehr Clips kosten 20× mehr Zeit. | mittel–groß |
| B1 | Ein Clip ist ein **Derivat der Quelle** (OM-Kachel), keine Platzierung der Sequenz. „Clip teilen“ ändert die Quelle. | Verhindert Montage (M5) und verändert alle Sequenzen derselben Quelle mit | groß, aber zentral |
| B2 | Der Editor ist an Video gebunden: `placements[0]`, `<video>`, Millisekunden, OM-Kacheln | Jedes weitere Format bräuchte heute einen eigenen Editor | mittel |
| B3 | Der Kern (`core/`) ist bereits formatneutral | Gute Basis: Profile, Renderer und Player fehlen, nicht das Modell | — |
| C1 | `api` und `workers/video` ließen sich frisch nicht bauen (fehlende `__init__.py`, falscher Modulname), kein `uv.lock` | Reproduzierbarer Start war nicht gegeben (in dieser Runde behoben, Lockfiles fehlen noch) | klein |

Die wichtigste Einzelentscheidung ist **B1**. Bevor M5 (Montage) beginnt, sollte ein Clip zum Ausschnitt einer Platzierung werden. Die Darstellung kommt dann aus einem Renderer, der beliebige Quellbereiche zeichnen kann.

---

## 0. Was in dieser Runde gebaut wurde (M4)

| Abnahme | Umsetzung | Prüfung |
|---|---|---|
| **4** Struktur aus Tags | Überschrift = Absatz mit **Gliederungsebene** (`outlineLevel`, wie in Word). Die Styles H1–H4 setzen sie, eine direkte Formatierung überschreibt sie. Der Server baut daraus die Abschnitte mit Adressen (1, 1.2, …) und Ebenennamen (`hierarchy_profile`: Akt, Szene, …). Mehrere Ränge an derselben Position sind möglich (Reihenfolge über `ordinal`). | `core/tests/test_outline.py`, `api/tests/test_outline_and_undo.py`, live |
| Rolle, Inhaltsverzeichnis und Seite zeigen dieselbe Verschachtelung | Panel „Gliederung“: Spirale (gleiche Geometrie wie das Atlas-Icon) mit farbigen Abschnitten, Grenzpunkten, Anfang und Ende und Positionsring; darunter das Inhaltsverzeichnis. Ein Klick öffnet die Stelle auf der Seite und im Player. | live |
| **6** Umbruch und Gliederung editieren | Zeilenumbruch mit Shift+Enter (`\n` im Text). Seitenumbruch mit Strg/Cmd+Enter oder im Absatz-Panel (`pageBreakBefore`), in Einzel- und Doppelseitenansicht. Kapitel einfügen per Enter und Strg+Alt+1…4. Ebene höher/tiefer mit Alt+Shift+←/→, Grenze verschieben mit Alt+Shift+↑/↓ oder im Inhaltsverzeichnis, Abschnitte zusammenführen | live, 25/25 Prüfungen |
| Fensterbreite ändern | Umbrüche und Adressen bleiben gleich (feste Seitenbreite, Adressen nur aus Tags) | live |
| Rückgängig | Undo/Redo (Strg/Cmd+Z, Strg/Cmd+Shift+Z, Strg+Y, Menü Bearbeiten). Serverseitig `POST /sequences/<id>/revert`: Der Inhalt einer früheren Revision wird zur **neuen** Revision, die Historie bleibt. Tippen wird zu einem Schritt pro Text zusammengefasst. Clip-Format und Seite werden als Momentaufnahme wiederhergestellt, Clip teilen/verbinden über Umkehroperationen. Ist die Sequenz inzwischen anderswo geändert worden, wird der Schritt **verweigert** statt fremde Arbeit zu überschreiben. | API-Tests, live 10/10 |

Die Datenmigration `c9d0e1f2a3b4` setzt die Gliederungsebene für die bestehenden H1–H4-Styles. Offen bleibt: Style-Definitionen selbst (Style-Editor) sind nicht rückgängig zu machen. Sie liegen außerhalb der Revisionen (siehe C3).

![M4: Seite, Rolle und Inhaltsverzeichnis](img/m4-gliederung.png)

---

## A. Performance

### Messungen

Lokale Dev-Umgebung (Flask-Dev-Server, PostgreSQL 16, Firefox 158 headless). Testmaterial ist selbst erzeugt: Videos mit einem harten Schnitt alle 2 s.

| Messung | Wert |
|---|---|
| Tags-Abfrage einer Revision, 22 000 Zeilen in `structure_tags`, ohne Index | 5,3 ms, Seq Scan, 21 931 Zeilen verworfen |
| Absatz anlegen (Fork) bei 10 / 50 / 100 / 200 Tags | 32 / 40 / 48 / 59 ms |
| Titel speichern (Tippen) bei 200 Tags | **102 ms** Median, Antwort **53 KB**, **+200 Zeilen** |
| `GET /sequences/<id>` bei 200 Tags | 33 ms |
| Ein Kachelbild ausliefern (Quelle mit 311 Derivaten) | 18–20 ms, 47 KB |
| Videoanalyse 10 min, 480×270, 300 Szenen | 18 s (≈ 33× Echtzeit) |
| Videoanalyse 50 min, 320×180, 1 500 Szenen | 66 s (≈ 45× Echtzeit) |
| Editor, 300 Clips + 60 Überschriften: Clips sichtbar / Layout fertig | 1,3 s / 1,5 s |
| ebenso, Tastendruck bis zum nächsten Frame (Median / p90) | Seitenbreite 34 / 113 ms · Doppelseiten 70 / 103 ms |
| Editor, 1 500 Clips + 300 Überschriften (25 Seiten): Clips sichtbar / Layout fertig | Seitenbreite 3,4 s / **10,4 s** · Doppelseiten 2,7 s / 4,0 s |
| ebenso, Tastendruck bis zum nächsten Frame (Median / p90) | Seitenbreite **666 / 1 274 ms** · Doppelseiten **326 / 684 ms** |
| DOM bei 1 500 Clips | 11 735 Knoten, 1 500 Bilder (Doppelseiten: 17 190 Knoten, 3 000 Bilder) |

Ein abendfüllender Film mit 1 500–3 000 Schnitten ist damit heute schon zu träge zum Tippen: bei 1 500 Clips gut eine halbe Sekunde pro Tastendruck in der Seitenbreite, und das erste Layout braucht 10 s. Die Doppelseiten-Ansicht ist schneller, weil der Browser dort selbst umbricht und die Paginierungsschleife entfällt. Das spricht dafür, dass `paginate` der Haupttreiber ist. Der Server-Pfad trägt pro gespeichertem Tippen ~100 ms bei 200 Absätzen bei. Er wächst linear mit den Absätzen und mit der Historie (Abschnitt A2).

### A1 — Revisionen als Vollkopie

`_fork_revision` legt für **jede** Änderung eine neue Revision an und kopiert alle Platzierungen und Tags. Das Tippen speichert nach 600 ms Pause, also entsteht pro Satz eine Revision. Folgen:

- Speicher ~ Bearbeitungen × Dokumentgröße (Dev-DB: 842 Revisionen, 18 870 Tag-Zeilen für 28 lebende Tags).
- Jeder Tag bekommt bei jedem Fork eine **neue ID**, auch unveränderte. Der Client muss deshalb mit dem Ersatzschlüssel `at:ordinal:level` arbeiten (`tagKey`). Viele Kommentare im Editor erzählen von Fehlern, die genau daraus entstanden sind.

Empfehlung, in dieser Reihenfolge:

1. **Stabile Tag-IDs**: beim Fork die ID (oder eine separate `tag_uid`) mitkopieren. Dann trägt der Client nach IDs, und `tagKey` verschwindet.
2. **Revision als ein JSONB-Dokument** (Tags und Platzierungen) statt N Zeilen. Ein Fork ist dann ein Insert. Abfragen über Tags (z. B. Suche) gehen weiter mit JSONB-Indizes.
3. **Tippen verdichten**: Ein Folge-Save desselben Clients auf dieselbe Revision innerhalb weniger Sekunden aktualisiert eine „offene“ Revision, statt eine neue zu forken. Das Undo-Gruppieren im Client tut dasselbe schon für die Bedienung.
4. **Historie ausdünnen**: Ältere Zwischenstände werden zu Checkpoints zusammengefasst. Undo braucht nur die jüngste Strecke, Revisionen für Export und Austausch nur die benannten.

### A2 — Fehlende Indizes

Nur Primärschlüssel und zwei Unique-Constraints sind indiziert. Es fehlen u. a. `structure_tags(revision_id)`, `placements(revision_id, order_index)`, `sequence_revisions(sequence_id)`, `source_derivatives(source_id, kind)`, `features(sequence_id)`, `paragraph_styles(sequence_id)`, `analysis_runs(source_id)`, `suggestions(analysis_run_id)`, `sequences(project_id)`, `source_assets(project_id)`. Eine Migration mit diesen Indizes ist der günstigste Gewinn in diesem Review.

### A3 — Antwortgröße und Zustandsersatz

Jeder Schreib-Endpunkt antwortet mit der ganzen Sequenz (Styles, Features, alle Tags, Hierarchie). Der Client ersetzt damit den ganzen Zustand und berechnet `flowParagraphs`, `sortedTags`, `tileParagraphTag` usw. neu. Empfehlung: Schreibantworten liefern nur Revision-ID, geänderte Tags und Hierarchie. Mit stabilen IDs (A1) kann der Client gezielt einarbeiten. `GET` bekommt ein `ETag`.

### A4 — Kachelbilder

- `get_derivative_file` lädt `g.current_source.derivatives` (alle, z. B. 311) und sucht linear. Bei 300 Bildern pro Seitenaufruf sind das 300 × (Rechteprüfung + volle Derivatliste). Besser: gezielte Abfrage `(id, source_id)`. Noch besser wäre eine signierte, zeitlich begrenzte URL mit Auslieferung durch nginx (`X-Accel-Redirect`, wie in der Architektur vorgesehen) und `Cache-Control: immutable`, denn Derivate ändern sich nie, sie werden ersetzt.
- Ein OM-Bild (JPEG, 500 px pro Spalte) ist bei 480×270-Material 618 px hoch (Keyframe 281 + Thumbnails 56 + Slit-Scan 281), wird bei Clipgröße 42 pt aber ~56 px hoch gezeigt. Das ist rund 11-fach zu viel in der Höhe und über 100-fach zu viel in Pixeln. Die in der Architektur genannten **Detailstufen** (L0 Atlas, L1 Rolle/Leseseite, L2 Detail) fehlen noch. Vorschlag: pro Kachel zwei Stufen (z. B. 96 px und Original) als WebP. Der Client wählt nach `clipSize × zoom × devicePixelRatio`.
- `send_file` über Flask für das Video ist nur für die Entwicklung tauglich (Range wird bedient, aber jede Anfrage belegt einen Worker).

### A5 — Layout im Editor

`layoutPass` läuft nach jeder Mutation, die das Layout betrifft, also bei jedem Tastendruck: `resetPageBreaks`, `justifyParagraphs`, `markClipBreaks`, `paginate`, danach die Kopien der Buchansicht. `paginate` ruft pro Seite `measureLines` über **das ganze Dokument** auf und erzwingt nach jedem Verschieben ein Reflow. Die Messung zeigt das überlineare Wachstum: 5× mehr Clips (und Seiten) kosten 20× mehr Zeit pro Tastendruck (34 → 666 ms). In der Doppelseiten-Ansicht ohne diese Schleife sind es 70 → 326 ms.

Empfehlungen:

1. **Inkrementell**: ab dem geänderten Absatz neu umbrechen. Seiten davor sind unverändert, wenn sich die Höhe des Absatzes nicht ändert. Zeilenmessungen pro Absatz zwischenspeichern.
2. **Nur Sichtbares voll rendern**: `content-visibility: auto` mit `contain-intrinsic-size` pro Absatz, Bilder mit `loading="lazy"` auch bei geteilten Clips (heute nur bei ungeteilten).
3. **Buchansicht ohne DOM-Kopien**: Statt die ganze Seite pro Zeile zu klonen (Doppelseiten: 3 000 statt 1 500 Bilder), die Spalten-Ansicht als feste Viewports auf einen einzigen Fluss legen, oder nur die sichtbaren Zeilen als Kopie halten. Letzteres ist im Ansatz schon da, die Kopie ist aber immer die ganze Seite.
4. **Rechenarbeit aus dem Template holen**: `ChangeDetectionStrategy.Eager` und Template-Aufrufe wie `effectiveStyle(tag)` (7 direkte Bindungen pro Titel, dazu indirekt über `titleFontPx`, `displayIndent`, `textDecorationFor` …) laufen bei jeder Change Detection. Ein `computed` pro Absatz mit fertigem View-Modell (Stil, Maße, HTML) und `OnPush` macht das zu einer Berechnung pro Änderung.
5. Zerlegung der Komponente (`sequence-viewer.component.ts` hat jetzt 5 313 Zeilen): Layout-Engine, Caret/Selection, Formatierung, Clip-Darstellung und Speichern/Undo als eigene Klassen. Das erleichtert Messen und Optimieren.

### A6 — Worker

Die Analyse läuft mit 33–45× Echtzeit bei kleinen Auflösungen (ein sequentieller Decode-Durchgang, gut). Zwei Punkte:

- Positionen werden aus Frame-Nummer × konstanter fps berechnet (`_frame_to_ms`). Für Material mit variabler Framerate stimmen die Grenzen dann nicht. Die Derivat-Art `FRAME_TIMESTAMPS` existiert, wird aber nicht erzeugt. Vorschlag: einmal `ffprobe -show_frames` (pts) und daraus die Positionen.
- Clip teilen/verbinden rendert die betroffenen OM-Bilder neu und ersetzt Derivate der Quelle. Wie B1 zeigt, ist das auch inhaltlich der falsche Ort.

---

## B. Verallgemeinerung auf weitere Sequenzformate

### B1 — Ist-Zustand

**Formatneutral und gut:** `core/` rechnet mit ganzzahligen Positionen in der Einheit des Profils, halboffenen Intervallen, Platzierungen, Tags und Features. `build_hierarchy`/`build_outline` und `resolve_position`/`insert` kennen kein Video. Das ist die richtige Grundlage.

**An Video gebunden** sind API-Modell und vor allem der Editor:

| Stelle | Bindung |
|---|---|
| `SourceProfile` | nur `VIDEO` |
| `SequenceViewerComponent.load()` | lädt nur die Quelle von `placements[0]` |
| `omTiles` / `FlowItem.clip` | Clips = OM-Kacheln = **Derivate der Quelle** (Szenen), nicht Platzierungen |
| `seekTo`/`onTimeUpdate` | `<video>`, `placements[0].source_start`, Millisekunden |
| `MIN_CLIP_MS`, Zeitformat, `positionMs` | Einheit ms fest |
| „Clip teilen/verbinden“ | AnalysisRun auf der **Quelle**: schreibt Derivate neu |
| `clipViews` | `om` real, `motion`/`sonogram` als Platzhalter |

Der kritische Punkt ist die dritte Zeile. Weil ein Clip ein Derivat der Quelle ist, sehen alle Sequenzen derselben Quelle dieselben Clips. Teilt jemand in Sequenz A einen Clip, ist er auch in B geteilt. Der Bauauftrag verlangt das Gegenteil („Trenne die Adresse in der Quelle von der Adresse in der bearbeiteten Sequenz“). Für Montage (Abnahme 7: eine Zeile über eine Platzierungsgrenze kopieren und mitten in eine Platzierung einfügen) muss ein Clip ein **Ausschnitt einer Platzierung** sein.

### B2 — Zielbild: Profil, Clip, Renderer, Player

```
Quelle (SourceAsset, unveränderlich)
  └─ Analyse (AnalysisRun, versioniert): Segmentgrenzen, Spalten, Merkmale
  └─ Derivate, adressiert nach (Quellbereich [start,end), Art, Detailstufe)

Sequenz-Revision
  └─ Platzierungen [Quelle, start, end)          ← Montage, Teilen, Verbinden
       └─ Clips = Platzierung ∩ Segmentgrenzen    ← berechnet, nicht gespeichert
  └─ Tags (Absätze, Überschriften, Text)

Profil (Registry, serverseitig, eins pro Materialart)
  Einheit · Adressformat · Importer · Analysen · Renderer (ClipViews) · Player-Art
```

1. **Profil-Registry in der API**: `video` als erster Eintrag. Ein Profil nennt Einheit (ms, Base, Wort, Tick), Adressformat, Importer, Analyse-Tasks (Queue), Derivat-Arten und Player-Art. `SourceProfile` wird aus der Registry befüllt, nicht aus einer Enum-Liste im Code.
2. **Clips aus Platzierungen**: Der Editor erhält `clips(revision) = für jede Platzierung die Segmentgrenzen der Quelle darin`. „Clip teilen“ teilt die Platzierung in der Revision (`core.placement.insert` hat die Mechanik). „Verbinden“ verbindet zwei benachbarte Platzierungen derselben Quelle mit lückenlosem Bereich. Beides ist eine normale Revision und damit undo-fähig, ohne Worker.
3. **Renderer mit Bereichsadressierung**: Ein Clip `[a, b)` wird aus den Spalten-Bildern gezeichnet, die ihn überdecken. Das gibt es halb schon: OM-Bilder sind spaltenweise aufgebaut, der Editor schneidet sie per `margin-left` in Spalten. Werden die Spalten (Keyframe-Spalten, Takte, Zehnerblöcke von Basen) als eigene Derivate abgelegt, kann jeder beliebige Ausschnitt ohne Neuberechnung gezeichnet werden. Eine Detailstufe (A4) gibt es pro Spalte.
4. **Client-Schnittstellen**: `ClipRenderer` (Spalten eines Bereichs, Bild-URL je Detailstufe, Seitenverhältnis), `Player` (video, audio oder keiner; `seek`, Positionssignal), `UnitFormat` (Anzeige von Positionen). Die Komponente fragt nur diese Schnittstellen. `clipView` (OM, Melodiebild, Sonogramm …) wählt den Renderer.

### B3 — Beispiel Audio: das Melodiebild

Gefragt war eine Darstellung für reine Audio-Sequenzen, gleichwertig zum OM-Bild, und möglichst so, dass man den **Melodiefluss** erkennt. Der Prototyp [`am_image_prototype.py`](am_image_prototype.py) setzt die Zuordnung um. Er erzeugt reproduzierbares, frei verwendbares Testmaterial selbst: die gemeinfreie „Ode an die Freude“ über Bass und Fläche, dazu eine frei gleitende, gesungene Phrase. Er läuft aber auch mit jeder Audiodatei.

| OM-Bild (Video) | Melodiebild (Audio) |
|---|---|
| Szenenschnitt → Clip | **Phrase** zwischen Atempausen/Energietälern → Clip (für pausenlose Musik ergänzt um eine Novelty-Kurve) |
| Keyframe-Spalte (alle ~5 s), Umbruchstelle | **Taktspalte** aus dem Beat-Tracker, Umbruchstelle wie eine Silbe |
| Keyframe-Band | **Melodieband**: Tonhöhenlinie (pYIN) als Band über einem blassen Constant-Q-Spektrum. Höhe = Tonhöhe (Oktavlinien C3, C4 …), Breite = Lautstärke, Farbe = Tonklasse (jedes C in jeder Oktave gleich, Gleiter verlaufen farbig). Punkte markieren Notenanfänge. |
| 5 Thumbnails je Keyframe | **5 Harmonie-Rosetten je Spalte**: Chroma auf dem Quintenzirkel, verwandte Tonarten liegen nebeneinander |
| Slit-Scan-Streifen (Mittelspalte jedes Frames) | **Spektralstreifen**: eine Spektrums-Spalte pro Analyseschritt. Das ist der Slit-Scan des Klangs, jedes Band in der Farbe seiner Tonklasse. |
| Spirale mit Slit-Scan im Atlas | **Melodie-Spirale**: die Melodielinie auf der Rolle, nach außen ausgelenkt, wenn sie steigt; dunkle Punkte an den Phrasengrenzen |

Ein Clip (erste Phrase, 5 Taktspalten): Man liest E E F G G F E D C C D E E D D direkt als Kontur, das Vibrato als feine Welle.

![Melodiebild, Phrase 1](img/melodiebild-1.png)

Die frei gleitende Phrase: Hier zeigt sich der „Fluss“. Die Farbe verläuft mit der Tonhöhe, die Punkte sitzen nur auf gehaltenen Tönen.

![Melodiebild, Melisma](img/melodiebild-4.png)

Auf der Leseseite verhalten sich die Melodiebilder wie OM-Bilder: Clips als Wörter, Umbruch an Taktspalten mit Trennstrich.

![Leseseite mit Melodiebildern](img/leseseite-audio.png)

Die Atlas-Karte:

![Melodie-Spirale](img/melodie-spirale.png)

**Was der Prototyp über einen echten `worker-audio` lehrt:**

- **Tonhöhe**: pYIN macht Oktavfehler, vor allem wenn der Bass gleichzeitig einen Grundton der Melodie spielt. Die eingebaute Korrektur gegen den gleitenden Median fängt den Fehler am Anfang ab, aber nicht den am Ende von Phrase 3. Für echte Aufnahmen braucht es einen robusteren Tracker (CREPE oder Basic Pitch, mit Kontinuität per HMM/Viterbi). Für polyphone Musik braucht es Melodie-Extraktion oder mehrere Stimmen. Hier ergibt sich die Brücke zu M6 (mehrere Ereignisse an einer Position).
- **Laufzeit**: pYIN ist der langsame Teil (der ganze Prototyp braucht ~25 s für 37 s Audio auf einem Kern). Für eine Oper (3 h) heißt das: in Abschnitten parallel rechnen, Ergebnisse als Merkmalsspuren (f0, rms, chroma) speichern und **nur das Zeichnen** pro Detailstufe wiederholen.
- **Spalten**: Der Beat-Tracker findet in freiem Rhythmus (Melisma) keine Takte, deshalb hat diese Phrase nur eine Spalte. Ein Fallback auf feste Spaltenbreite (wie die ~5 s beim OM-Bild) ist nötig.
- **Speicherung**: Merkmalsspuren gehören als Derivate (`f0_track`, `chroma_track`, `cqt_tile`) zur Quelle, das gezeichnete Melodiebild als Spalten-Kacheln (B2.3). Dann kann der Client die Spur auch live zeichnen, etwa als SVG mit Hover auf Tonnamen.
- **Synergie**: Dieselbe Darstellung ist die fehlende Clip-Ansicht „Sonogramm“ für die **Tonspur von Videos**. Der Worker-Code ist derselbe, nur der Eingang (`ffmpeg -vn`) unterscheidet sich.

### B4 — Die anderen Profile im selben Raster

| Profil | Einheit | Clip | Spalte (Umbruchstelle) | Glyphe |
|---|---|---|---|---|
| Video | ms | Szene | Keyframe (~5 s) | OM-Bild |
| Audio | ms | Phrase | Takt / feste Breite | Melodiebild |
| RNA/DNA (FASTA) | Base | annotierter Bereich / feste Länge | 10er-Block | Basenbuchstaben, farbige Basenbalken, Sekundärstruktur als Bogen |
| Libretto | Wort | Satz / Replik | Wort | der Text selbst, Rolle als Farbe |
| Partitur (MusicXML) | Tick | Phrase / Abschnitt | Takt | gesetzter Takt (z. B. Verovio-SVG), Stimmen übereinander |
| Token-Folgen | Token | Nachricht | Token | Token-Text, Logprob als Unterstreichung |

Die Partitur bringt als einziges Profil echte **Gleichzeitigkeit** in der Sequenz (Akkorde, Stimmen). Das Modell braucht dafür neben Platzierungen „Spuren“ an derselben Position. `Feature` deckt das heute nur für Merkmale ab, nicht für den Inhalt. Diese Entscheidung sollte vor M6 fallen.

---

## C. Weitere Befunde

1. **Reproduzierbarkeit** (behoben): `api/src/seqcarto_api/__init__.py` und `blueprints/__init__.py` fehlten im Repo, und `workers/video` hatte einen falschen Modulnamen für `uv_build`. Damit scheiterten sowohl `uv sync` als auch die Docker-Images. **Offen**: `uv.lock` committen und in den Dockerfiles `uv sync --frozen` verwenden (der Kommentar in `deploy/api.Dockerfile` sagt das schon). Achtung: Lokal wählt `uv` sonst Python 3.15, die Images verwenden 3.12. Am besten `.python-version` auf 3.12 setzen.
2. **Fehler in `server/app/celerytasks/document_generator.py`** (Altcode, noch nicht committet): Beim letzten Ausschnitt eines Films wurde `n` aus dem vorletzten übernommen; ohne Schnitte gab es einen `NameError`. Die Korrektur liegt im Arbeitsbaum.
3. **Styles und Clip-Features liegen außerhalb der Revisionen.** Das ist für „Style ändern wirkt überall“ gewollt, aber Undo, Konfliktprüfung und künftiger Export/Import müssen sie gesondert behandeln. Das Undo tut das jetzt für Features und Seite, nicht für Style-Definitionen.
4. **Keine Live-Aktualisierung im Editor**: SSE gibt es nur im Atlas. Änderungen aus einem anderen Tab werden erst beim nächsten eigenen Schreiben bemerkt (409 → neu laden). Für „parallele Änderungen“ (Abnahme 11) sollte der Editor `sequence.updated`-Ereignisse abonnieren.
5. **Firefox kennt keine erzwungenen Spaltenumbrüche** (`break-before: column` wird nicht einmal geparst). Die Buchansicht schiebt deshalb selbst. Außerdem hat der CSS-Build eine Regel mit `-webkit-column-break-before` komplett geleert. Das sollte man bei weiteren Präfix-Regeln im Kopf behalten.
6. **Rote Build-Markierung** im Editor (`buildMarker`) ist als temporär gekennzeichnet und kann vor einer Demo weg.
7. **Tests**: Python-Seite gut abgedeckt (core 26, api 88). Für den Editor gibt es keine automatisierten Tests im Repo. Die Live-Prüfungen dieser Runde (Selenium, Firefox) sollten als `web/e2e/` mit eigenem Testprojekt einziehen. Abschnitt 10 des Bauauftrags verlangt das ohnehin.

---

## D. Vorgeschlagene Reihenfolge

1. **Sofort, klein**: Index-Migration (A2), gezielte Derivat-Abfrage (A4, erster Punkt), `uv.lock` + `.python-version` (C1), Altcode-Fix committen (C2).
2. **Vor M5**: stabile Tag-IDs (A1.1), Clips aus Platzierungen, Teilen/Verbinden als Revision (B2.2). Damit werden Montage und Undo einfach.
3. **Mit M5**: Revision als JSONB-Dokument und Verdichten des Tippens (A1.2/3), schlanke Schreibantworten (A3).
4. **Parallel**: Profil-Registry und Client-Schnittstellen `ClipRenderer`/`Player`/`UnitFormat` (B2.1/4), dabei den Editor zerlegen (A5.5).
5. **Dann Audio** als zweites Profil auf dieser Grundlage: `worker-audio` aus dem Prototyp, Melodiebild als Spalten-Kacheln mit Detailstufen, auch als Clip-Ansicht für die Tonspur von Videos.
6. **Layout-Performance** (A5.1–3), sobald Dokumente mit über 1 000 Clips regulär vorkommen.
