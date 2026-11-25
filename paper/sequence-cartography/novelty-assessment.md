# Novelty assessment

Status 25 November 2026. Basis: the search described in `research-notes.md`; not a systematic review. "Not found" means not found by that search.

| # | Candidate | What already exists | What remains | Verdict |
|---|---|---|---|---|
| A | Three-space theory | Annotation graphs (Bird & Liberman 2001) separate signal and overlapping annotation formally; reference models (Card et al., Chi, Munzner) separate data and view; TimeToAlign! (Hentschel et al. 2026) separates graphical, logical, physical timelines with provenance-carrying match claims; Kindlmann & Scheidegger (2014) and Vickers et al. (2013) formalise data-to-picture | One common type for grounding and reference, the atlas condition, the status of linear extensions and itineraries | Useful specialisation, **not** a new theory. Frame only |
| B | Three neighbourhoods, adjacency balance `f = β1 − (β0 − 1) + t` | Remark that only 2 of 4 neighbours are consecutive (de Jonge et al. 2015); locality theory of space-filling curves; false neighbours in dimensionality reduction | **Textbook:** a tear-free order is a spanning tree, the rest are co-tree edges, their number is the cyclomatic number. Ours is the reading as a budget | Known, transferred. Core of the theory, not a theorem to claim |
| B′ | Parity obstruction | **Known** in the HP model of protein folding: contacts on the square lattice join opposite parities; degree bounds likewise | The consequence for maps: no even-lag recurrence in tear-free square layouts | Known, transferred |
| B″ | Simultaneous realisation iff planar | Circle packing theorem; book embeddings; bi-secondary RNA structures (Haslinger & Stadler 1999) | Application as a test on annotated sequences; three real works are non-planar | Known, transferred; the measurement is new |
| C | Invariants and selection transfer | Galois connections for linked views (Perera et al. 2022) | Exact lossless condition for coverings, classification into three kinds | Small. Part of A |
| D/J | Semantically adaptive layout, optimisation | Data-driven and context-based curves (adapt the curve, not the positions); alignment by sentinel events | Reduction of three weights to one ratio by the balance; exact O(NL²) programme for line breaks; measured effect | **New method (not found)**, moderate difficulty. Core |
| E | Sequence Atlas | Coordinated multiple views | Coordination by construction | Definition, not a contribution |
| F | Navigation as derived sequence | Trails (Bush), scripted documents (Zellweger), view navigation (Furnas), berrypicking (Bates) | Closure of itineraries, context price `c − 1`, measured walking distances | Promising, needs user evidence. Second paper (TOIS) |
| G | Map-score transition | Animated transitions, timeline transitions | Identity by constant (K, ρ, η) | Definition |
| H | AI-made semantics | — | Excluded by decision: the framework is independent of how semantics is obtained | Removed |
| I | Operators, algebra | Space-time cube operations, region algebra, DecisionFlow operators | Types, which sequence an operator belongs to | Typing only; no algebra claimed |

## Correction of 25 November 2026
A first version called the balance and parity "new as stated". Both are known: the balance as the count of co-tree edges of a spanning tree, parity and degree from the hydrophobic-polar lattice model (a useful adjacency is a *contact*, a tear-free map a *conformation*). Maximising useful adjacencies of a tear-free map of free shape, for one class, is the HP folding problem and NP-complete (Crescenzi et al. 1998).

## What remains as a claim
1. The transfer: a theory of maps of ordered information from graph theory and lattice chains. Not found elsewhere.
2. Exact semantic line breaks in O(NL^2). Not found; scheme of Knuth and Plass.
3. Measurements on annotated works, including the unfavourable one for our own spiral; a planarity test for annotated sequences.
4. Open: the tearing number; maximising u - t on a fixed shape; radius r; generalised maps.

The strength of the paper is therefore the synthesis, the algorithm and the evidence, not a theorem. This lowers the chances at Nature Computational Science and leaves Patterns as it was.
