# Shared test vectors

One JSON file per topic, read by the Python and the TypeScript tests
alike. A vector is the specification: when code and vector disagree, the
code is wrong unless the change to the vector is deliberate and both
sides are changed with it.

| file | what | read by |
|---|---|---|
| `clips.json` | the clips of a sequence from its placements and their cuts | `core/tests/test_clips.py`, `web/src/app/shared/clips.spec.ts` |
| `outline.json` | outline from heading paragraphs: nesting, section ranges, addresses, rejected input | `core/tests/test_outline.py` (later also the editor's `flow-model.ts`) |
| `runs-utf16.json` | formatting runs of a text: UTF-16 offsets, normalized form | `core/tests/test_runs.py`, `api/tests/test_shared_vectors.py` (through the endpoint), `web/.../text-runs.spec.ts` |
| `spiral.json` | geometry of the roll and the precomputed spiral picture: point at t, t of a point | `workers/video/tests/test_icon_geometry.py`, `web/src/app/shared/spiral.spec.ts` |

Each file has a `description` that states the rule in words. Cases are
named so a failure says what broke. Python reads them with
`pytest.mark.parametrize`, TypeScript imports the JSON and uses `it.each`.

Comparisons that must keep `true` and `1` apart (style values) compare
canonical JSON, not `==` (Python) or `toEqual` (Vitest).
