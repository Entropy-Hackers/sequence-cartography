# Reference implementation: specification 0.1 (draft)

## Data model (JSON, UTF-8)
```json
{"format": "seqcarto/0.1",
 "sequence": {"id": "goldberg-ishizaka", "edition": "…", "length": 4866.2, "unit": "s",
              "discrete": false, "charts": [{"id": "bar", "points": [[0.0, 1], [4.6, 2]]}]},
 "channels": [{"id": "score", "length": 32.0, "alignment": [[0.0, 0.0], [4.6, 0.75]]}],
 "itineraries": [{"id": "performance", "over": "score", "steps": [[0, 16], [0, 16], [16, 32], [16, 32]]}],
 "spaces": [{"id": "form", "label": "Form",
   "entities": [{"id": "v1", "type": "heading", "style": "Thema A", "level": 2, "title": "", "grounding": [[0.0, 74.1]], "provenance": "p1"}],
   "relations": [{"from": "v1", "type": "recurs-as", "to": "v2", "provenance": "p1"}]}],
 "provenance": [{"id": "p1", "agent": "person:…|source:…", "activity": "set by hand|copied|computed", "sources": ["…"], "time": "2026-11-25T18:00:00Z", "confidence": null, "replaces": []}]}
```
Half-open intervals `[start, end)`; an empty grounding is `[]`. Every grounding normalised: sorted, disjoint, not touching. A reader must keep unknown fields. Provenance maps to PROV-DM.

## Library
* `sequence`: charts, itineraries (compose, invert where possible, coverage, redundancy, continuity)
* `grounding`: Boolean algebra of interval sets (property tests: laws of proposition 5)
* `space`: entities, relations, laminarity test, common refinement
* `layout`: raster, serpentine, Hilbert, Morton, spirals, semantic lines (`experiments/layouts.py`, `breaks.py`)
* `map`: marks, reference, `extent`, `show_cautious`, `show_generous` (tests: adjunction)
* `measure`: t, f, u, s, lags, Betti numbers, planarity, walking distance (tests: balance on random layouts)
* `io`: the format; importers MusicXML, LilyPond notes, GenBank, EDL/shot lists, plain text with headings, CSV events

Pure Python with NumPy, SciPy, NetworkX; no domain code outside importers. Licence open (to be chosen). Results of the paper must be reproduced by `make results`.

## What exists
`experiments/` (layouts, measures, breaks, run); the web system's own document model (headings with styles and levels at positions, per user), not yet in this format.
