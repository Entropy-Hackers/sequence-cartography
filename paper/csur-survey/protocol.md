# Research protocol (draft 0.1, 25 Nov 2026)

Working title: *The Structure of Information: Representation, Navigation and Understanding* (scope B of `assessment.pdf`).
Freeze version 1.0 and register it (OSF or similar) before screening starts; later changes go into a log with date and reason.

## Questions

1. **Preservation.** What does a representation keep of a structure, for which questions?
2. **Joint sufficiency.** When does a family of representations determine what no member does? Minimal families, conflict.
3. **Movement.** What does it take to go from one representation to another: mapping, interaction, translation?
4. **Understanding.** What do people integrate, at what cost, and when do more representations hurt?

Reworded from the original central question, which has no content until admissible maps and questions are fixed.

## Phase 1: survey of surveys

* Unit: a review, survey, meta-analysis, handbook chapter or monograph that reviews; peer reviewed or a book.
* Include if it treats at least one of the four questions. Exclude reviews of one application or product; purely machine-learned representations (kept in a separate list for the delimiting paragraph).
* Target 40 to 80. Two coders, independently, on `survey-of-surveys.csv`: fields, four questions (0 none, 1 in part, 2 main subject), formal or empirical, method reported, corpus size, stated gaps.
* Overlap: share of primary works cited in common, pairwise (corrected covered area when both have a list of included studies).
* **Search for refutation:** for every claimed gap (G1 to G5) two people search independently for one hour for a work that closes it; the searches are logged even without result.

## Phase 2: systematic mapping

Databases: ACM DL, IEEE Xplore, Scopus, Web of Science, zbMATH, PsycINFO, ERIC, PhilPapers, DBLP; OpenAlex for counts and snowballing. Licensed databases need an institutional login and were **not** searched so far. Record for each: database, interface, date, exact string, filters, hits, exported file.

| Stratum | Core string (adapt to syntax; title, abstract, keywords) | OpenAlex 25 Nov 2026 |
|---|---|---|
| databases, determinacy | `"query determinacy" OR "view determinacy" OR "views and queries: determinacy"` | 24 |
| databases, back and forth | `"bidirectional transformation" OR "view update problem"` (exclude metallurgy) | 699 |
| databases, lossless | `"lossless decomposition" OR "lossless join" OR ("information capacity" AND schema)` | 223 |
| observations compared | `"Blackwell order" OR "comparison of experiments"` | 689 |
| information decomposition | `"partial information decomposition"` | 344 |
| local to global | `sheaf AND ("data fusion" OR "data integration" OR contextuality)` | 164 |
| reconstruction | `"discrete tomography" OR ("reconstruction from projections" AND uniqueness)` | 571 |
| several views, identifiability | `"multi-view" AND identifiability` | 60 |
| visualization theory | `("theory of visualization" OR "visualization theory" OR "theoretical foundations") AND "information visualization"` | 71 |
| multiple views | `"multiple views" AND visualization AND (coordinated OR composite)` | 200 |
| modelling with viewpoints | `("multi-view modelling" OR "multi-view modeling" OR viewpoints) AND consistency AND (survey OR review)` | 694 |
| external representations | `"external representations" AND ("problem solving" OR learning)` | 640 |
| multiple representations | `"multiple representations" AND learning AND (review OR "meta-analysis")` | 196 |
| distributed cognition | `"distributed cognition" AND review` | 310 |
| information seeking | `("exploratory search" OR "information foraging" OR sensemaking) AND (survey OR review)` | 2403 |
| theory of maps | `"cartographic theory" OR "theory of maps" OR "spatialization of information"` | 238 |
| scientific representation | `"scientific representation" AND (structural OR inferential)` | 129 |
| signs | `semiotics AND (visualization OR diagrams) AND theory` | 863 |

Counts are a first orientation: relevance was not judged and several strings are visibly noisy (clinical and managerial works under *sensemaking*, *distributed cognition*, *viewpoints*). Before use each string is tested against ten known works (recall) and fifty random hits (precision). Lesson already learned: an OR-string with one everyday word returned 311,033 hits; run `tools/harvest.py` after every change. It is reproducible; results with date in `data-harvest-*.json`.

Snowballing backward and forward from the twelve works of the reading list (Wohlin 2014), stop after two rounds without new inclusion.

## Phase 3: corpus

Include: defines, proves, models or measures one of the four questions for representations used or usable by people, or gives a formal result that applies to several. Exclude: GUI techniques without a statement on representation; machine representations not read by people; duplicates (keep the fullest); no full text; not English, German or French (log them).
Screening: titles and abstracts by two people on a 20 % sample, then one person with a 10 % check; full text by two. Expected order of magnitude 300 to 500 (a guess). PRISMA 2020 flow chart; reasons for exclusion at full text.

## Phase 4: extraction

`extraction-schema.md`, one row per publication in `extraction-template.csv`. Every statement carries its kind: **P** proven, **E** empirical, **F** framework, **A** philosophical argument, **D** design experience. A page number for every coded statement.

## Phase 5: taxonomy

After Nickerson et al. 2013, from both ends (concepts and papers). Pilot 40 papers, 10 per question, two coders, Cohen's kappa per dimension; below .6 the dimension is redefined or dropped. The four levels of the original plan are one candidate, the field-by-field division is the competing one; the better-agreeing is kept.

## Phase 6: synthesis

Correspondence table (same notion, special case, analogy only), collection of negative results, gap matrix with refutation log. No pooled effect sizes of our own.

## Bias and limits to be reported

Authors' own work on maps of sequences; English bias; the coders' field; vocabulary differences that hide works. Automatic tools may help to search and to count, not to decide inclusion or code; whatever is used is reported according to the journal's policy (to be read).
