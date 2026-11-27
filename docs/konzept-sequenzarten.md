# Konzept: Sequenzarten

Stand 26.11.2026. Plan für den Umbau; Entscheidungen in Abschnitt 7. Erledigt (26.11.): alle Stufen 0 bis 6. Clip-Attribute je Art (Musik: Noten, Harmonie), Dokumente mit Clips mehrerer Arten („Rohsequenz einfügen“), Spirale nach Länge (5 bis 20 Windungen), Inhaltsverzeichnis aus den H1-Überschriften, Kopieren, Ausschneiden und Einfügen von Ausschnitten zwischen Dokumenten, auch über Projekte und Arten (konzept-rohsequenzen.md §5). Erledigt (27.11.): Tiefe des Inhaltsverzeichnisses je Dokument einstellbar; Arten als Plugins (Abschnitt 2, „Gebaut“).

## 1. Grundsatz

Ein Dokument ist für jede Art von Sequenz dasselbe: Text, Clips und Formatierung. Ein Clip ist ein Bereich einer Rohsequenz, eine Clipgrenze ist eine Clipgrenze. Der Editor bleibt, wie er ist. Ob Film, Musik oder Genom: Er bearbeitet Text, Absätze, Überschriften, Stile und Clipgrenzen gleich (teilen, verbinden, verschieben, kopieren, in andere Dokumente einfügen).

Was sich je Art unterscheidet, steckt in drei Dingen:

1. **Einlesen und Analysieren:** wie aus Dateien eine Rohsequenz wird und wo die Analyse Schnitte, Absätze und Kapitel vorschlägt.
2. **Zeichnen eines Clips:** wie das Bild für einen beliebigen Bereich aussieht, in den drei Bändern großes Bild, kleine Bilder, Streifen.
3. **Clip-Attribute:** was man an einem Clip einstellen kann. Beim Film heißt das heute „Ansicht“ und „Größe“, bei Musik zum Beispiel „Noten“ (nur Noten / Noten und Stimmen) und „Harmonie“. Die Namen dürfen je Art anders sein.

Die Werkstatt mit ihrer Buchansicht entfällt. Ihre Zeichenfunktionen werden die Renderer der Arten.

### Struktur entsteht im Arbeiten, und Sequenzen lassen sich mischen

Wichtig (26.11.): Die Struktur einer Sequenz ist kein Ergebnis einer Analyse, sondern entsteht und ändert sich, während Menschen damit arbeiten. Die Analyse liefert nur Vorschläge für den Anfang: Schnitte, Absätze, Kapitel. Danach wird geteilt, verbunden, umbenannt, umgestellt, kommentiert, und jede Änderung bleibt im Verlauf (Rückgängig, Revisionen). Zwei Menschen können dieselbe Rohsequenz verschieden gliedern.

Und ein Dokument ist nicht an eine Rohsequenz gebunden. Es kann Clips aus mehreren Rohsequenzen enthalten, auch verschiedener Art: eine Szene einer Oper neben den Takten der Partitur, eine Herzkurve neben dem Film der Untersuchung, zwei Genome Gen für Gen nebeneinander. Das Datenmodell trägt das schon (jede Platzierung nennt ihre Rohsequenz). Dafür muss der Editor

- jeden Clip nach der Art seiner eigenen Rohsequenz zeichnen und abspielen, nicht nach der des Dokuments;
- Clips aus Rohsequenzen anderer Projekte einfügen können (Kopieren und Einfügen zwischen Dokumenten gibt es schon, siehe konzept-rohsequenzen.md, Abschnitt 5);
- die Position im Dokument von der Position in der Rohsequenz trennen, wie heute: Im Dokument zählt die Reihenfolge, die Einheiten gehören zu den Clips.

Das Projekt nach Art ist nur die Ordnung, in der man Rohsequenzen ablegt und findet.

### Inhaltsverzeichnis

Für alle Arten gleich (26.11.): Das Inhaltsverzeichnis zeigt die Überschriften H1 des Dokuments, mit Seitenzahl und Stelle in der Sequenz, wie in der Buchansicht der Gravitationswellen. Nichts daran hängt an der Art. Später soll man festlegen können, welche Ebenen und Stile es zeigt.

## 2. Sequenzarten als Konfiguration

Eine Sequenzart wird beschrieben, nicht programmiert, soweit das geht. Programmiert sind nur die Renderer und Analysen. Die Konfiguration wählt sie aus und gibt ihnen Werte mit.

```yaml
# kinds/music.yaml
id: music
name: Music                    # Name des Projekts zu Beginn
one: Musikstück
many: Musikstücke
unit: { base: ms, show: time } # Positionen ganzzahlig in ms, angezeigt als 12:05
playback: audio                # video | audio | none
import:
  files: [mp3, flac, wav, musicxml, mxl, mid, ly]
  analysis: music.listen       # Takte, Noten, Instrumente, Tonart
suggest:                       # was das Standard-Dokument bekommt
  cuts: bars:4                 # alle vier Takte ein Clip
  paragraphs: phrases
  headings: score              # aus Partitur oder Literatur, wo vorhanden
render:
  renderer: music.bars
  bands: [Noten, Rhythmus, Streifen]
  breaks: bar_lines            # wo ein Clip am Zeilenende geteilt werden darf
attributes:                    # erscheinen im Editor unter „Clip“
  - { id: notes, label: Noten, options: [nur Noten, Noten und Stimmen] }
  - { id: harmony, label: Harmonie, options: [Quintenkreis, Quintenkreis mit Tonart, aus] }
  - { id: size, label: Größe, type: number, default: 42 }
spiral: { per_turn: 120000 }   # 2 min Musik je Windung, siehe Abschnitt 5
```

Ebenso `movie.yaml` (`playback: video`, Analyse = Schnitterkennung, Renderer = OM-Image), `genetics.yaml` (Einheit Base, keine Wiedergabe, Schnitte an Genen, Teilstellen alle 30 Codons), `ecg.yaml`, `gravitational_wave.yaml`, `star.yaml` (Einheit tausendstel Umlauf), `particles.yaml` (Einheit Ereignis, Ordnung nach Masse).

**Wo die Konfiguration liegt:** zuerst als Dateien im Repository (`kinds/*.yaml`). Die API liest sie beim Start und gibt sie unter `/api/kinds` aus, damit Web und Worker dieselbe Liste haben. Die drei heutigen Kopien der Liste fallen weg (models/project.py, core/kinds.ts, export.py). Später kann eine Tabelle `sequence_kinds` daraus werden, wenn Arten in der App angelegt werden sollen. Ein neuer Renderer braucht aber immer Code.

**Was „dynamisch“ heißt:** Eine neue Art, die vorhandene Renderer und Analysen nur anders zusammensetzt, ist eine neue Datei ohne Code, zum Beispiel ein weiteres EKG-Format oder eine Lichtkurve eines anderen Teleskops. Eine Art, die anders gezeichnet werden muss, braucht dazu einen Renderer im Worker, der sich unter seinem Namen registriert.

**Gebaut (27.11.2026):** Jede Art ist eine TOML-Datei (TOML statt YAML: Python liest es ohne Zusatzpaket). Die sieben eingebauten liegen in `core/src/seqcarto_core/kind_definitions/`, mit den Feldern aus `kinds.py` (`id`, `order`, `name`, `one`, `many`, `icon`, `playback`, `shortest`, `longest`, `clip_size`, `min_clip`, `step`, `[unit]`, `[[attributes]]`). Plugins kommen auf zwei Wegen dazu:

- **Dateien:** jede `*.toml` in den Ordnern, die `SEQCARTO_KIND_DIRS` nennt (getrennt wie bei `PATH`). Das reicht für eine Art, deren Bilder mit den vorhandenen Werkzeugen gerechnet und über den Import (`python -m seqcarto_api.importer`) eingelesen werden.
- **Pakete:** ein Entry Point der Gruppe `seqcarto.kinds`, der eine `Kind`, eine Tabelle wie in der Datei oder eine Liste davon liefert (oder eine Funktion, die das tut). Für eine Art mit eigener Analyse.

Die Liste wird einmal beim Start gelesen; API, Worker und Werkzeuge müssen dieselben Plugins sehen. Ein Plugin, das fehlerhaft ist oder eine schon vergebene `id` nimmt, wird mit einer Warnung ausgelassen; eingebaute Arten lassen sich nicht überschreiben. Die Reihenfolge (`order`, eingebaute 10 bis 70, Plugins sonst 1000) ordnet die Projekte. Noch nicht gebaut: Renderer im Worker, die sich unter ihrem Namen registrieren (bisher zeichnet der Worker nur Filme selbst, andere Arten bringen ihre Bilder mit), und Arten, die in der App angelegt werden.

## 3. Datenmodell

| Heute | Danach |
|---|---|
| `projects.kind` (seit 25.11.) | bleibt; verweist auf eine Art |
| `source_assets.profile` = `video` | `source_assets.kind` = Id der Art; `profile` geht darin auf |
| `length` in ms | `length` in der Basiseinheit der Art (ms, Base, Ereignis, …), immer ganzzahlig |
| eine Datei je Rohsequenz | eine Rohsequenz aus mehreren Teilen: die vier Sätze der Eroica, acht Stücke Influenza, zwei Teile American Harvest. Neue Tabelle `source_parts` (Datei, Anfang, Ende) |
| `OM_TILE` mit `keyframes_ms` | Clipbild mit `start`, `end` und `breaks` (Teilstellen in Bildkoordinaten). Beim Film sind das die Schlüsselbildspalten wie bisher, bei Musik die Taktstriche |
| Clipstil `clipView`, `clipSize` | Clipstil mit den Attributen der Art (`attributes` oben); `clipView` ist das Attribut „Ansicht“ des Films |
| `workshop_forms` | entfällt; die von Hand gesetzten Überschriften werden Überschriften in den Dokumenten |

Positionen bleiben ganze Zahlen. Nur ihre Bedeutung und Anzeige hängt an der Art.

## 4. Abläufe

**Einlesen.** Hochladen wie heute, oder ein Ordner aus `data/sequenzen/<id>` (Dateien in `roh/`, Partituren in `noten/`, Texte in `texte/`). Der Worker führt die Analyse der Art aus und legt an:
- Schnittvorschläge, Absatz- und Kapitelvorschläge;
- die Clipbilder für die vorgeschlagenen Schnitte;
- den Streifen für die Spirale und das Icon;
- für Musik und Gravitationswellen eine Tonspur.

**Standard-Dokument.** Wie beim Film: ein Clip je vorgeschlagenem Schnitt. Neu ist, dass Kapitel als Überschriften H1 und Absätze als Absätze hineinkommen, wo die Analyse sie vorschlägt.

**Neue Clipgrenze.** Wie heute beim Film: Der Editor fragt nach Bildern für Bereiche, die noch keines haben. Der Worker ruft den Renderer der Art für genau diesen Bereich auf. Musik, EKG und Genom zeichnen ihn neu, das geht schnell. Wo Zeichnen teuer ist, setzt der Renderer das Bild aus gespeicherten Stücken zusammen.

**Clip-Attribute.** Der Renderer liefert je Attributwert ein Bild oder ein Band (Musik heute: „Noten“ und „Noten und Stimmen“ als zwei Bilder des Notenbands). Der Editor zeigt das Bild, das zum Stil des Clips passt. Er weiß nicht, was die Werte bedeuten.

**Abspielen.** Video wie heute. Audio mit demselben Abspielkopf, aber ohne Bild. Ohne Wiedergabe (Genom, Teilchen) springt der Abspielkopf nur, er läuft nicht.

## 5. Spirale: Länge statt Streckung

Bisher hatte jede Spirale sechs Windungen, gleich wie lang die Sequenz war. Entschieden am 26.11.:

- **Der Radius bleibt immer gleich.** Die Zahl der Windungen hängt von der Länge ab: **mindestens 5, höchstens 20.**
- Jede Art legt eine **kürzeste** und eine **längste** Länge fest (`shortest`, `longest` in `seqcarto_core/kinds.py`): Film 1 min bis 3 h, Musik 1 bis 90 min, EKG 1 bis 60 min, Gravitationswelle 1 bis 64 s, Genom 1 000 bis 200 000 Basen, Lichtkurve 10 bis 1 000 Umläufe, Teilchen 100 bis 100 000 Ereignisse.
- Dazwischen wächst die Zahl der Windungen gleichmäßig mit der Länge von 5 auf 20, und die Spirale füllt den Kreis; je mehr Windungen, desto enger liegen sie.
- Kürzer als die kürzeste Länge: Die Windungen liegen so weit auseinander wie bei 5, die Spur endet früher, innen bleibt es leer.
- Länger als die längste: 20 Windungen.
- Icons, Karten und die Rolle im Editor zeigen dieselbe Spirale; ein Klick trifft die Stelle.

## 6. Stufen

| | Was | Fertig, wenn |
|---|---|---|
| 0 | `kinds/*.yaml`, `/api/kinds`; Web, API und Worker lesen dieselben Arten | die drei Kopien der Liste sind weg, Tests grün |
| 1 | Datenmodell: `source_assets.kind`, Einheiten, `source_parts`, Clipbilder mit `breaks`; Migration der bestehenden Filme | alle Filme gehen wie vorher; Tests der Migration auf PostgreSQL |
| 2 | Editor allgemein: Teilstellen aus `breaks`, Einheit, Clip-Attribute und Abspielen je Clip nach der Art seiner Rohsequenz; Dokumente mit Clips mehrerer Arten | ein Film sieht genau aus wie vorher (Vergleich der Positionen aller Clips), Live-Test in drei Browsern |
| 3 | Worker: Renderer-Register; Musik und Genom als erste Arten (aus `tools/werkstatt` übernommen); Einlesen aus `data/sequenzen` | Goldberg und Mitochondrium als Rohsequenzen, Standard-Dokumente, Clipgrenzen verschiebbar, neue Bilder entstehen |
| 4 | EKG, Gravitationswelle, Lichtkurve, Teilchen | alle 40 Beispiele als Dokumente |
| 5 | Spirale nach Länge (Abschnitt 5), auch für Filme | gleicher Radius, Windungen nach Länge; Klick auf die Rolle trifft die Stelle |
| 6 | Werkstatt entfernen: Buchansicht, `/werkstatt-daten`, `workshop_forms` (vorher in Dokumente übernommen) | nichts verweist mehr darauf |

Stufen 0 bis 2 ändern nichts Sichtbares an den Filmen. Das ist Absicht: Erst wenn der Film über den allgemeinen Weg läuft, kommt die zweite Art dazu.

## 7. Entschieden (26.11.2026)

1. **Mehrteilige Werke** wie die Eroica sind **eine** Rohsequenz aus mehreren Teilen.
2. **Teilchen:** Die Ordnung nach Masse gehört zur Rohsequenz.
3. **Spirale:** gleicher Radius, die Zahl der Windungen wächst mit der Länge; Maßstab je Art wie in Abschnitt 5.
4. **Noten und Aufnahme** gehören fest zusammen: eine Rohsequenz. Die Noten sind eine Information vorab für die Analyse (Takte, Stimmen, Tonart), keine eigene Rohsequenz.
5. **Die Arten waren zuerst statisch** im Programm festgelegt (seit 27.11. als Dateien und Plugins, Abschnitt 2). Dynamisch (Plugins, Anlegen in der App) kommt später, wenn es gebraucht wird; jetzt nicht. Abschnitt 2 beschreibt das Ziel, gebaut wird zunächst nur die feste Liste an einer Stelle.
