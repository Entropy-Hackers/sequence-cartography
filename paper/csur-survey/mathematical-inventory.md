# Inventory of mathematical concepts

Status: **P** proven theory, **E** estimated from data, **C** contested, **M** metaphor. Keys refer to `references.bib`. Only the existence of the sources has been checked; every sentence must be checked against the text before use.

| Concept | Question it answers | Status | Source | Use in the survey |
|---|---|---|---|---|
| sufficient statistic | does a summary keep everything about a parameter? | P | halmos1949sufficient | definition of "keeps everything, for a purpose" |
| Blackwell order | is one observation at least as good for all decisions? | P, partial order | blackwell1953equivalent | why representations cannot all be ranked |
| unique / redundant / synergistic information | what does each source add? | C | bertschinger2014unique, banerjee2025unique, lyu2025pid | warn; two sources only |
| distributed coding, side information | what must be sent if others know something? | P | slepian1973noiseless, wyner1976rate | cost of a second representation |
| multiple descriptions | several descriptions, each usable, together better | P | elgamal1982multiple | closest information-theoretic model of a family of views |
| algorithmic sufficiency | structure and noise of one object | P, uncomputable | gacs2001algorithmic | "intrinsic" structure without probability |
| lossless join | do the parts give back the relation? | P | aho1979joins | exact joint sufficiency |
| view complement | what must be kept beside a view? | P, not unique | bancilhon1981update, cosmadakis1984updates, lechtenboerger2003computation | exact complementarity, minimality |
| determinacy | do views determine a query? | P, undecidable for CQ | nash2010views, gogacz2015determinacy, gogacz2016redspider | joint sufficiency for a question; limits |
| information capacity | can a schema hold what another holds? | P | hull1986capacity, miller1994schema | equivalence of representation systems |
| data exchange, recovery | what returns after a mapping? | P | fagin2005exchange, arenas2009recovery, fagin2011reverse | loss along a path |
| lenses | consistent going back and forth | P | foster2007lenses, diskin2011lenses | movement |
| reconstruction (graphs) | do parts determine a graph? | P for trees, open in general | kelly1957congruence, bondy1991reconstructor | an open problem of joint sufficiency |
| reconstruction (distances, projections) | same for points, sets, functions | P by case | lemke2003reconstructing, gardner1997discrete, herman1999discrete, natterer2001mathematics | how many views; non-uniqueness |
| delay embedding | does one series determine the state? | P, generic | takens1981strange, sauer1991embedology | counterexample: one view can be enough |
| metric embedding | what distortion is needed? | P | linial1995geometry | loss of a flat picture |
| order dimension | how many lines make a partial order? | P | dushnik1941partially | a family of linear orders that *jointly* give the order: an exact, elementary example |
| intrinsic dimension | how many parameters locally? | E | camastra2016intrinsic | one sense among several |
| persistent homology | which holes persist? | P / E | edelsbrunner2008persistent, carlsson2009topology | structure without coordinates |
| sheaf, global section, cohomology | do local data glue? | P | robinson2017sheaves, hansen2019spectral, abramsky2011sheaf | consistency and its failure |
| classification, channel | information in distributed systems | P / framework | barwise1997flow | families with mappings |
| information algebra | combine and focus pieces | P | kohlas2003algebras | common axioms of joining |
| institution | truth invariant under change of notation | P | goguen1992institutions | translation between languages |
| functorial migration, olog | move data along a schema map | P | spivak2012functorial, spivak2012ologs | movement |
| semiotic morphism | structure kept between sign systems | framework | goguen1999semiotics | quality of a representation |
| concept lattice, rough set | objects through attributes | P | wille1982restructuring, pawlak1982rough | coarse views, approximation |
| measurement scale | which transformations are harmless? | P / debated | stevens1946scales | admissible maps |
| atlas of charts | — | M | — | not used mathematically |

Elementary running example suggested for the article: a partial order and two linear extensions. Each line misleads, both together are exact when the order dimension is two. It needs no probability, can be drawn, and has a minimal family.
