# Research notes

## Search
Date: 25 November 2026. Sources that answered: Crossref (bibliographic queries, single DOIs), OpenAlex (abstracts), Open Library, arXiv API, ACL Anthology, general web search. **Not searched:** DBLP (requires a bot check), IEEE Xplore, ACM Digital Library, Google Scholar (no programmatic access), PubMed. No protocol, no double screening: a structured narrative review.

Queries beyond single references: "sequence cartography"; formal theory of visualization, category theory; Hamiltonian path layout, non-consecutive neighbours, cyclomatic number; closure spaces and finite metric spaces; Galois connection and linked views; optimal numbering of grids; semantic or data-driven space-filling curves 2022–2025; overlapping hierarchies; measure map and performed order; operators for event sequences; timeline shape evaluation; form analyses of the demonstrator pieces.

"Sequence cartography": only hit is this project's own repository.

## What was read how
* **Full text:** Movie Maps (1999). Bird & Liberman (1999, definitions), Vickers et al. (2013, formal part), Hentschel et al. (2026, introduction and model), Skupin & Fabrikant (2003, introduction), Di Bartolomeo et al. (2020, results section searched), Wu et al. (2025, introduction).
* **Abstract:** Müller & Tan (2000), the biomedical publications 2009–2026, Bach et al. (2017), Kindlmann & Scheidegger (2014), Hogräfer et al. (2020), Wattenberg (2005), Zhou et al. (2020), Skupin (2000), Brehmer et al. (2017), Kurzhals et al. (2016), Gotham et al. (2023), Perera et al. (2022), Uray et al. (1998), Mitchison & Durbin (1986), Auber et al. (2013), Dafner et al. (2000), Gleicher et al. (2011), Keim & Oelke (2007), Zinat et al. (2024).
* **Record only (existence and bibliographic data verified, content cited from general knowledge):** everything else, in particular all books of the historical section. Every statement about these must be checked against the text before submission.

## Movie Maps and the SPIE paper
Same first author and co-author; abstracts agree nearly word for word. Treated as two versions of one contribution. To be confirmed on the full text of 10.1117/12.378916.

## The supplied bibliography
The assignment mentions a supplied BibTeX collection; it was not attached, and on request was made here: `own-publications.bib`, from OpenAlex and Crossref.

Left out on purpose after the decision that the framework is independent of AI: the publications on explainability, causability and oversight. They are verified in `references.bib` and not cited.

## Bibliography
`tools/verify.py` queries Crossref and accepts a record if title similarity > 0.86 and author and year agree; exact titles without a year in Crossref are accepted with the year of the venue. `tools/makebib.py` writes `references.bib` with `x-verified`. Open: Bush 1945 (volume and pages), Morton 1966 (not cited), Perec 1978, some publishers and years of books (marked).

## Corrections to the assignment
* The DOI of Movie Maps is 10.1109/IV.1999.781581.
* `(G,L,V,N)` has no reference back to the sequence; added.
* "Topology" is empty for finite sequences (finite T1 spaces are discrete); replaced by closure spaces and one Betti number.
* Not everything ordered is totally ordered; linear extensions are made explicit choices.
* The circular genome has no first base; the cut belongs to the edition.

## Proofs: confidence
All proofs in sections 4–7 were written out and are elementary; the balance was checked numerically on 225 layouts. The circle packing theorem and NP-completeness are cited. The equal-arc statement `u = O(p)` is argued, not proved in detail; it is supported by computation.
