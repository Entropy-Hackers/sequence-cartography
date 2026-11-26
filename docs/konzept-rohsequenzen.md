# Konzept: Rohsequenzen und Dokumente

Stand 24.11.2026. Ausgangsfrage: Kann man zwischen zwei Dokumenten ausschneiden und einfügen, die in verschiedenen Projekten liegen? **Ja.** Voraussetzung ist, dass Dokumente auf Rohsequenzen nur verweisen. Das Datenmodell ist darauf schon angelegt; vier Dinge fehlten (§2); das erste ist seit Stufe 1 erledigt.

## 1. Begriffe

| Begriff | Bedeutung | heute im Code |
|---|---|---|
| **Rohsequenz** | Das importierte Material (ein Film) mit allem, was daraus berechnet ist. Wird nie bearbeitet. | `SourceAsset`, `SourceDerivative` |
| **Dokument** | Was man schreibt und montiert: Absätze, Texte, Gliederung, Formate und **Verweise** auf Rohsequenzen. | `Sequence`, `SequenceRevision` |
| **Platzierung** | Ein Verweis: „Rohsequenz X von a bis b“. Die Position im Dokument ergibt sich aus den Längen davor. | `Placement` |
| **Clip** | Das Wort auf der Seite: ein Stück einer Platzierung zwischen zwei Schnitten. | `Placement.cuts`, `core/clips.py`, `shared/clips.ts` |
| **Projekt** | Der Ordner für Dokumente, mit Mitgliedern und Rechten. | `Project` |

Ein Dokument enthält damit kein Material. Kopieren, Einfügen und Löschen im Dokument bewegen nur Verweise.

## 2. Was schon stimmt und was fehlt

**Stimmt:** Dokumente verweisen über Platzierungen. Jede Änderung ist eine neue Revision. Der Kern kann einen Ausschnitt an beliebiger Stelle einsetzen (`core.placement.insert`).

**Fehlt:**

| | Heute | Folge |
|---|---|---|
| A | ~~Clipgrenzen gehören der Rohsequenz.~~ **Erledigt (Stufe 1).** | Teilen wirkt nur noch im eigenen Dokument |
| B | **Der Editor kennt nur eine Platzierung** (`placements[0]`). | Ein Dokument kann nicht zwei Filme zeigen |
| C | **Clip-Formate liegen außerhalb der Revision** (`features`, nach Position). | Beim Einfügen verrutschen sie, und Undo erfasst sie nur über einen Umweg |
| D | **Eine Rohsequenz gehört genau einem Projekt.** | Kein Verweis über Projektgrenzen |

## 3. Zielmodell

```
Projekt ──< Dokument ──< Revision ──< Platzierung >── Rohsequenz >──< Projekt
                                      a … b, Schnitte                  (verfügbar in)
```

1. **Schnitte an der Platzierung.** Jede Platzierung bekommt `cuts`: die Schnittstellen in ihrem Ausschnitt, in Koordinaten der Rohsequenz. Beim Anlegen kommen sie aus der Szenenerkennung. Teilen fügt einen Schnitt hinzu, Verbinden nimmt einen weg. Beides ist eine normale Revision, gilt nur für dieses Dokument und ist rückgängig zu machen. Schnitte wandern beim Kopieren mit.
2. **OM-Bilder nach Bereich.** Das Bild eines Clips heißt „Rohsequenz X von a bis b“. Der Worker zeichnet fehlende Bereiche und legt sie einmal ab. Zwei Dokumente mit demselben Ausschnitt teilen sich das Bild.
3. **Clip-Formate in der Revision**, an der Platzierung statt an einer Position.
4. **Rohsequenz in mehreren Projekten.** Eine Zuordnung „verfügbar in“ ersetzt die feste Projektzugehörigkeit. Lesen darf, wer Mitglied in einem dieser Projekte ist.
5. **Spirale je Dokument.** Zeigt ein Dokument mehrere Rohsequenzen, setzt der Worker sein Vorschaubild aus deren Streifen zusammen. Es wird je Platzierungsfolge einmal vorberechnet.

## 4. Löschen

| Was | Wann | Stand |
|---|---|---|
| Dokument | jederzeit, mit Rückfrage; sein Verlauf geht mit, Rohsequenzen bleiben | **gebaut** |
| Rohsequenz | wenn **kein Dokument** mehr auf sie verweist | **gebaut** |
| Projekt | wenn es leer ist | **gebaut** |
| Rohsequenz aus einem Projekt nehmen | wenn dort kein Dokument auf sie verweist; das Material verschwindet erst mit dem letzten Projekt | mit Stufe 6 |

- **Auch ältere Revisionen zählen als Verweis.** Sonst zeigte „Rückgängig“ auf gelöschtes Material.
- **Dateien verschwinden nur, wenn keine Zeile der Datenbank mehr auf ihren Ordner zeigt.** Bei zwei Rohsequenzen mit denselben Dateien nimmt die erste der zweiten nichts weg.
- **Gelöscht wird nie von selbst.** Die Oberfläche zeigt „unbenutzt“ und bietet das Löschen an.

## 5. Ausschneiden und Einfügen zwischen Dokumenten

**Zwischenablage.** Sie enthält nicht den Inhalt, sondern die Adresse: Dokument, Revision, Bereich `[a, b)`. Dazu der Text als normaler Text, damit er sich auch anderswo einfügen lässt. Das funktioniert über Tabs und Projekte hinweg, weil es die Zwischenablage des Systems ist. (Nicht jeder Browser reicht eigene Formate durch; die Adresse reist deshalb zusätzlich unsichtbar im HTML-Teil mit. Das ist vor Stufe 5 in Safari zu prüfen.)

**Einfügen** macht der Server in einem Schritt:

1. Rechte prüfen: lesen im Quelldokument, bearbeiten im Zieldokument.
2. Platzierungen des Bereichs zuschneiden, Schnitte und Formate mitnehmen.
3. An der Cursorstelle einsetzen; liegt sie in einer Platzierung, wird diese geteilt. Alles dahinter wandert nach rechts.
4. Absätze und Texte des Bereichs übernehmen. Formatvorlagen gleichen Namens nehmen die des Ziels, fehlende werden kopiert.
5. Eine neue Revision des Zieldokuments. Rückgängig wie jede andere Änderung.

**Ausschneiden** ist Kopieren und Löschen des Bereichs im Quelldokument. Weil die Zwischenablage auf die **alte** Revision zeigt, bleibt der Inhalt einfügbar, auch wenn er im Quelldokument schon fehlt. Jedes Dokument hat sein eigenes Rückgängig.

**Gebaut (26.11.2026).** Ein Ausschnitt reicht vom ersten bis zum letzten Clip, den die Auswahl berührt; dazu die Texte und Absätze, die sie dort berührt, jeweils ganz. Eine Auswahl ohne Clip bleibt Text wie bisher. `POST /api/sequences/<id>/range/paste` setzt ein (an einer Clipgrenze, nach den Texten dort vor `ordinal`), `POST …/range/delete` nimmt heraus; Texte im Bereich, die nicht genannt sind, bleiben am Anfang des Bereichs stehen. Clip-Formate kommen nur mit, wenn die Adresse auf die aktuelle Revision zeigt (sie hängen noch am Dokument, nicht an der Revision, Stufe 2). Die Rückfrage über Projektgrenzen kommt immer, nicht nur bei weiteren Mitgliedern. Geprüft in Chromium, Firefox und WebKit, mit Strg+C/V über einen Seitenwechsel hinweg; Safari selbst noch nicht.

**Drei Arten einzufügen** (Bauprompt §8): in die Gliederung des Ziels, mit eigener Überschrift, oder als neues Dokument aus der Auswahl.

**Über Projektgrenzen** wird die Rohsequenz beim Einfügen im Zielprojekt verfügbar. Das ist eine Freigabe: Alle Mitglieder dort können dann den **ganzen** Film sehen, nicht nur den Ausschnitt. Hat das Zielprojekt weitere Mitglieder, fragt die Oberfläche vorher.

## 6. Stufen

Jede Stufe ist für sich nutzbar und wird mit Tests begonnen. Die Zeiten sind grobe Schätzungen.

| Stufe | Inhalt | Aufwand |
|---|---|---|
| 0 | ✔ Oberfläche für Projekte, Dokumente, Rohsequenzen; Kopieren; Löschregeln aus §4 | — |
| 1 | ✔ Schnitte an der Platzierung, OM-Bilder nach Bereich (A). Bestehende Dokumente haben ihre Clipgrenzen übernommen. Dazu: Standard-Dokument aus der automatischen Analyse, Nutzungsanteil je Rohsequenz, Speicheransicht | — |
| 2 | Clip-Formate in die Revision (C) | 1–2 Tage |
| 3 | Editor mit mehreren Platzierungen und Rohsequenzen, Player springt an den Grenzen, Spirale je Dokument (B) | 3–4 Tage |
| 4 | ✔ Bereich ausschneiden, löschen, einsetzen: Kern und API | — |
| 5 | ✔ Zwischenablage im Editor, innerhalb eines Projekts | — |
| 6 | ✔ Rohsequenzen in mehreren Projekten (D), Einfügen über Projektgrenzen | — |

Als Nächstes kommt Stufe 2; danach kann ein Dokument mehrere Rohsequenzen zeigen.

## 7. Entschieden (24.11.2026)

| | Frage | Entscheidung |
|---|---|---|
| 1 | Wirkt „Clip teilen“ nur im eigenen Dokument? | ja |
| 2 | Darf Einfügen in ein anderes Projekt dort den ganzen Film sichtbar machen? | ja |
| 3 | Verschwinden unbenutzte Rohsequenzen von selbst? | nein; eine Ansicht zeigt den Speicherverbrauch und lässt aufräumen (gebaut: „Speicher“) |
| 4 | Zählen ältere Fassungen als Verweis? | ja |

Bilder, die nur noch ältere Fassungen zeigen, bleiben deshalb auch erhalten. Bilder, die keine Fassung mehr zeigt, erscheinen unter „Reste“.
