# Critical review (as for IEEE TVCG)

**Recommendation: major revision.**

### Summary
The manuscript proposes a model with three spaces for maps of ordered information, proves that the number of non-sequential adjacencies of a layout is determined by the shape of the map and the number of breaks, derives obstructions, gives an exact method for semantic line breaks and reports computations on two works of music.

### Is the three-space model novel?
No, and the authors say so. Signal, annotation and view have been separated for decades. What is left is a vocabulary. If the paper were about the vocabulary I would reject it.

### Is the use of topology justified?
Barely, and honestly. One Betti number of one graph. The closure-space language is correct and dispensable: every result can be stated with graphs. Keep one paragraph.

### Does the cartographic metaphor explain anything?
It motivated the question of what is conserved. After that it does no work. The "atlas" is coordinated views with a shared key.

### Strengths
1. The balance is a textbook identity, but its use for layouts is fresh. It ends an argument about which curve has fewer false neighbours. The link to lattice chains is the most interesting idea of the paper and should be pushed further.
2. The parity result has an immediate practical consequence.
3. A negative result about the authors' own system.
4. Reproducible numbers; a clear line between proved, implemented and planned.

### Central weaknesses
1. **No users.** For TVCG this is close to disqualifying. The whole relevance rests on the hypothesis that useful adjacency helps.
2. **The theorems are known.** The authors say so. Then the paper has to live on the transfer, the algorithm and the data, and on consequences for design that lattice biophysics has no reason to draw.
3. **Adjacency only.** Arcs, colour and alignment do most of the work in existing techniques and are outside the theory. The comparison "adjacency versus arcs" is the one practitioners need.
4. **Three pieces of music.** The claim of domain independence is supported by definitions, not by evaluation.
5. **The relation is chosen.** In the Goldberg case it encodes the answer; it is a positive control and should be presented as nothing else.
6. Positional maps only. Real systems show intervals, and the balance for generalised maps is missing.
7. The historical section is an essay. It should be cut to what later sections use, or moved to a companion.

### Covered by existing concepts
Semantic zoom, coordinated views and animated transitions cover contributions E and G. Graph visualization covers following links. The operators are a typed list.

### Claims that need experiments
That semantic lines help to see recurrence; that position finding does not suffer; that selections as positions help orientation; that anything here helps understanding.

### To strengthen
Balance for radius r and for generalised maps; tearing number with bounds on a corpus; approximation for general shapes; a benchmark with at least text, genome, film and music; the user study with even and odd lags as a manipulation, which would test a prediction nobody else makes.

### Remove or postpone
Operators, atlas, map-to-score, most of the history (to a companion paper), planned demonstrators.

### As a reader for other venues
* **Nature Computational Science:** not in this form. A single elementary identity is not enough; hardness and approximation results with consequences beyond visualization would be.
* **TOIS:** the navigation part is two pages without users.
* **Patterns:** the natural home if data model, library and benchmark exist and at least four domains run on the same code.
