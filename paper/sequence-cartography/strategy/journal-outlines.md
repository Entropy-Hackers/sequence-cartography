# Three journal outlines

All three draw on the foundation manuscript; each has its own main result, so that none repeats another.

## I  Nature Computational Science (ambitious)
*Sequence Cartography: A Computational Framework for Mapping Ordered Information into Multidimensional Knowledge Spaces*

**One-sentence result wanted:** how much of a relational structure over an order can a low-dimensional map show, with matching bounds and an algorithm.

1. The problem across sciences: genome, film, score, record (half a page, one figure)
2. Maps as folded chains: balance and budget, link to lattice models (have; known facts, transferred)
3. Impossibility: parity, degree, planarity (have); bound on relations shown in terms of crossing structure (**open**)
4. Tearing number: hardness, parametrised algorithm, approximation (**open**)
5. Optimal and approximate layouts, scaling to 10⁶ elements (lines: have; general shapes: **open**)
6. Corpus study over at least four disciplines (**open**)

**Go** only if 3 or 4 yields a theorem whose statement does not mention visualization. **No-go** today.

## II  ACM TOIS
*Beyond Linear Information: A Three-Space Theory of Information Representation, Exploration and Navigation*

1. Access inside one long object: what retrieval leaves open
2. Itineraries; closure; coverage, redundancy, continuity; context price (have)
3. Search and navigation integrated: a query returns a grounding, a grounding is a map selection
4. Walking distances with headings and relations (have for three works)
5. Controlled experiment against search box, timeline, outline, hypertext (**open**: protocol exists)
6. Offline measures that predict it (**open**)

**Go** only with the experiment. Typical length 25–30 pages according to the author guidelines.

## III  Patterns (primary)
*Sequence Cartography: A Domain-Agnostic Framework for Semantically Structured Sequential Data*

1. The data problem: every domain has its own annotated sequence
2. Model in plain language; balance as the one theorem
3. Data model and serialisation (specification exists, see `reference-implementation-spec.md`)
4. Operator and projection library (**open**)
5. Benchmark: text, genome, film, music, ECG, clinical (synthetic) with relations (**open**; music have)
6. Same code on all; measures per domain; ablations
7. Limits: partial orders, spatial references, products of choices

**Go** when four domains run through the same library and the benchmark is archived with a DOI (required by the journal's data policy).

## Separation
| Content | IV 2027 | NCS | TOIS | Patterns |
|---|---|---|---|---|
| Model, informal | ● | ○ | ○ | ● |
| System, demonstrators | ● | – | ○ | ● |
| Semantic lines, one table | ● | ○ | – | ○ |
| Balance, parity, planarity | – | ● | – | ○ (one theorem, cited) |
| Navigation theory | – | – | ● | – |
| Library, format, benchmark | – | – | – | ● |

At most two of the three journal papers should appear; NCS and Patterns overlap in the theorem and only one of them may claim it first.
