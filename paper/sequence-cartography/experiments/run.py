"""All computational results of the paper. python run.py [music data dir]
Writes results.json and the LaTeX tables in ../tables/generated-*.tex."""
import csv, json, sys
from pathlib import Path
import numpy as np
from breaks import optimal
from layouts import *

HERE = Path(__file__).resolve().parent
out = {}

# 1  the balance f = beta1 - (beta0 - 1) + t, on every layout and size
rows = []
for k in (3, 4, 5, 6, 7):
    m = 2 ** k
    n = m * m
    for name, pos in (("raster", raster(n, m)), ("serpentine", serpentine(n, m)), ("Hilbert", hilbert(k)), ("Morton", morton(k)), ("grid spiral", grid_spiral(m, m))):
        assert len({tuple(p) for p in pos.tolist()}) == n
        r = measure(n, grid_edges(pos))
        assert r["check"]
        rows.append({"layout": name, "m": m, **r})
out["balance"] = rows
# random layouts: the balance does not depend on a good layout
rng = np.random.default_rng(1)
rand = []
for _ in range(200):
    a, b = rng.integers(2, 25, 2)
    n = int(a * b)
    pos = raster(n, int(b))[rng.permutation(n)]
    r = measure(n, grid_edges(pos))
    assert r["check"] and r["beta1"] == (a - 1) * (b - 1)
    rand.append(r["f"] - r["t"])
out["random_layouts_checked"] = len(rand)

# 2  real sequences: Goldberg Variations (score), Eroica (Hauptstimme labels)
def goldberg(data):
    sys.path.insert(0, str(HERE.parents[2] / "tools/werkstatt"))
    import score
    tsv = sorted((data / "goldberg/abgeleitet/noten").glob("*.tsv"))
    tsv = [tsv[0], *tsv[2:], tsv[1]]
    labels, breaks = [], []
    for v, f in enumerate(tsv):
        notes = score.read(f)
        parts = score.halves(notes)
        if v == 31:  # as played: Aria da capo without repeats
            parts = [parts[0], parts[2]]
        breaks.append(len(labels))
        for a, z, letter in parts:
            for slot in range(16):  # a half is 16 bars of the ground, whatever the notation
                labels.append((letter, slot))
    return labels, breaks

def eroica(data, m):
    d = data / "eroica/noten/hauptstimme"
    ann = list(csv.DictReader(open(d / f"Beethoven_Op.55_{m}_annotations.csv")))
    last = max(int(r["measure"]) for r in csv.DictReader(open(d / f"Beethoven_Op.55_{m}.csv")))
    lab, cur, j = [], None, 0
    starts = [(int(r["measure"]), r["label"].strip("'")) for r in ann]
    for b in range(1, last + 1):
        while j < len(starts) and starts[j][0] <= b:
            cur = starts[j][1]
            j += 1
        lab.append(cur)
    brk = [0] + [i for i in range(1, last) if lab[i] != lab[i - 1]]
    return lab, brk

def compare(labels, breaks, exact, turns=None):
    n = len(labels)
    if exact:
        rel = lambda a, b: labels[a] == labels[b]
    else:  # recurrence: the same theme in another run, not simply further on in it
        run = np.zeros(n, int)
        for b in breaks[1:]:
            run[b:] += 1
        rel = lambda a, b: labels[a] == labels[b] and labels[a] is not None and run[a] != run[b]
    side = int(np.ceil(np.sqrt(n)))
    res = []
    def add(name, e, nn=n):
        res.append({"layout": name, **measure(nn, e, rel)})
    add("raster", grid_edges(raster(n, side)))
    add("serpentine", grid_edges(serpentine(n, side)))
    k = int(np.ceil(np.log2(side)))
    add("Hilbert", grid_edges(hilbert(k)[:n]))
    add("Morton", grid_edges(morton(k)[:n]))
    add("grid spiral", grid_edges(grid_spiral(side, side)[:n]))
    add("Archimedean spiral, equal arc", voronoi_edges(spiral_equal_arc(n)))
    if turns:  # the demonstrator's own spiral: as many windings as it gives the recording's length
        add(f"the same, {turns:.1f} windings (demonstrator)", voronoi_edges(spiral_equal_arc(n, turns)))
    lengths = np.diff([*breaks, n])
    add("semantic lines", grid_edges(lines(lengths)))
    best = max(range(4, min(n // 2, 400)), key=lambda b: (lambda r: r["u"] - r["t"])(measure(n, grid_edges(raster(n, b)), rel)))
    add(f"raster, best width ({best})", grid_edges(raster(n, best)))
    L = min(n // 2, 300)
    rowlen, value = optimal(rel, n, L)
    add("optimal line breaks", grid_edges(lines(rowlen)))
    assert abs(res[-1]["u"] - res[-1]["t"] - value) < 1e-6
    res[-1]["rows"] = rowlen
    hb = max(range(4, min(n // 2, 400)), key=lambda p: sum(rel(i, i + p) for i in range(n - p)) / max(1, n - p))
    add(f"equal-angle spiral ({hb} per winding)", helical_edges(n, hb))
    return res

if len(sys.argv) > 1:
    data = Path(sys.argv[1])
    lab, brk = goldberg(data)
    sys.path.insert(0, str(HERE.parents[2] / "core/src"))
    from seqcarto_core.kinds import BY_ID, spiral_turns  # 5 to 20 windings by length (since 2026-11-26)
    seconds = json.loads((data.parent / "beispiele/werkstatt/goldberg/manifest.json").read_text())["length"]
    out["goldberg"] = {"n": len(lab), "classes": len(set(lab)), "rows": compare(lab, brk, True, spiral_turns(BY_ID["music"], round(seconds * 1000)))}
    for m in (1, 2):
        lab, brk = eroica(data, m)
        out[f"eroica{m}"] = {"n": len(lab), "classes": len(set(lab)), "rows": compare(lab, brk, False)}

# 2b  can order and recurrence be neighbours at once (planarity)?  how far is it to walk?
def chain(labels, breaks, positional):
    """Every element and its next occurrence: the same slot (Goldberg), or
    the same place in the next run of the same theme (Eroica)."""
    if not positional:
        last, e = {}, set()
        for i, l in enumerate(labels):
            if l in last:
                e.add((last[l], i))
            last[l] = i
        return e
    e, last = set(), {}
    for a, z in zip(breaks, [*breaks[1:], len(labels)]):
        l = labels[a]
        if l in last:
            p, q = last[l]
            e |= {(p + k, a + k) for k in range(min(q - p, z - a))}
        last[l] = (a, z)
    return e

def walks(n, edges, breaks=None):
    """Mean number of steps between two elements; with headings: element --
    its section -- table of contents."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import shortest_path
    e = list(edges)
    m = n
    if breaks is not None:
        root = n + len(breaks)
        m = root + 1
        for k, (a, z) in enumerate(zip(breaks, [*breaks[1:], n])):
            e += [(i, n + k) for i in range(a, z)] if False else [(a, n + k)]
            e.append((n + k, root))
    r, c = np.array(e).T
    D = shortest_path(coo_matrix((np.ones(len(r)), (r, c)), shape=(m, m)), directed=False, unweighted=True)[:n, :n]
    return float(D.sum() / (n * (n - 1))), int(D.max())

import networkx as nx
def both(labels, breaks, positional):
    n = len(labels)
    P = {(i, i + 1) for i in range(n - 1)}
    R = chain(labels, breaks, positional) - P
    g = nx.Graph()
    g.add_edges_from(P | R)
    planar = nx.check_planarity(g)[0]
    kept = len(R)
    if not planar:  # greedily: a lower bound for what can be shown
        g = nx.Graph()
        g.add_edges_from(P)
        kept = 0
        for a, b in sorted(R, key=lambda x: x[1] - x[0]):
            g.add_edge(a, b)
            if nx.check_planarity(g)[0]:
                kept += 1
            else:
                g.remove_edge(a, b)
    return {"relations": len(R), "limit": 2 * n - 5, "planar": bool(planar), "kept_greedily": kept,
            "steps_order": walks(n, P), "steps_order_and_recurrence": walks(n, P | R), "steps_with_headings": walks(n, P, breaks), "steps_with_both": walks(n, P | R, breaks)}

if len(sys.argv) > 1:
    lab, brk = goldberg(data)
    out["goldberg"]["both"] = both(lab, brk, False)
    for m in (1, 2):
        lab, brk = eroica(data, m)
        out[f"eroica{m}"]["both"] = both(lab, brk, True)
    for k in ("goldberg", "eroica1", "eroica2"):
        print(k, out[k]["both"])

# 3  planted recurrence: how much of it can a layout show
syn = []
for p in (12, 16, 17, 24, 31):
    reps = 24
    n = p * reps
    lab = list(range(p)) * reps
    rel = lambda a, b: lab[a] == lab[b]
    k = int(np.ceil(np.log2(np.sqrt(n))))
    for name, e in (("serpentine, width p", grid_edges(serpentine(n, p))), ("raster, width p", grid_edges(raster(n, p))), ("equal-angle spiral, p per winding", helical_edges(n, p)),
                    ("Hilbert", grid_edges(hilbert(k)[:n])), ("Archimedean spiral, equal arc", voronoi_edges(spiral_equal_arc(n)))):
        syn.append({"p": p, "layout": name, **measure(n, e, rel)})
out["synthetic"] = syn
(HERE / "results.json").write_text(json.dumps(out, indent=1, default=float))

def table(name, rows, cols, head):
    f = HERE.parent / "tables" / f"generated-{name}.tex"
    f.parent.mkdir(exist_ok=True)
    body = "\n".join(" & ".join(c(r) for c in cols) + r" \\" for r in rows)
    f.write_text("% generated by experiments/run.py\n\\begin{tabular}{" + head[0] + "}\n\\toprule\n" + head[1] + " \\\\\n\\midrule\n" + body + "\n\\bottomrule\n\\end{tabular}\n")
i = lambda k: (lambda r: f"{int(r[k])}")
g = lambda k: (lambda r: f"{r[k]:.1f}")
pc = lambda a, b: (lambda r: f"{100 * r[a] / max(1, r[b]):.1f}")
table("balance", [r for r in out["balance"] if r["m"] in (16, 64)], [lambda r: r["layout"], i("m"), i("n"), i("t"), i("f"), i("beta1"), g("mean_lag"), i("max_lag")],
      ("lrrrrrrr", r"Layout & $m$ & $N$ & tears $t$ & $f$ & $\beta_1$ & mean lag & max.\ lag"))
for key in ("goldberg", "eroica1", "eroica2"):
    if key in out:
        table(key, out[key]["rows"], [lambda r: r["layout"], i("t"), i("f"), i("beta1"), i("u"), i("s"), pc("u", "f")], ("lrrrrrr", r"Layout & $t$ & $f$ & $\beta_1$ & useful $u$ & spurious $s$ & $u/f$ (\%)"))
table("synthetic", [r for r in syn if r["p"] in (16, 17)], [i("p"), lambda r: r["layout"], i("t"), i("f"), i("u"), i("s"), pc("u", "f")], ("rlrrrrr", r"$p$ & Layout & $t$ & $f$ & $u$ & $s$ & $u/f$ (\%)"))
if "goldberg" in out:
    names = {"goldberg": "Goldberg Variations", "eroica1": "Eroica, I", "eroica2": "Eroica, II"}
    rows2 = [{"name": names[k], "n": out[k]["n"], **out[k]["both"]} for k in names]
    st = lambda k: (lambda r: f"{r[k][0]:.1f}")
    table("both", rows2, [lambda r: r["name"], i("n"), i("relations"), i("limit"), lambda r: "yes" if r["planar"] else "no", i("kept_greedily"), st("steps_order"), st("steps_with_headings"), st("steps_order_and_recurrence"), st("steps_with_both")],
          ("lrrrlrrrrr", r"Sequence & $N$ & $|R|$ & $2N-5$ & planar & kept & $P$ & $P$+headings & $P\cup R$ & all"))
for k in ("goldberg", "eroica1", "eroica2"):
    if k in out:
        print(k, out[k]["n"], out[k]["classes"])
        for r in out[k]["rows"]:
            print(f"   {r['layout']:40} t {r['t']:4} f {r['f']:5} b1 {r['beta1']:5} b0 {r['beta0']} u {r['u']:5} s {r['s']:5} {r['check']} lag {r['mean_lag']:.0f}")
for r in out["balance"]:
    if r["m"] == 64:
        print(f"{r['layout']:12} t {r['t']} f {r['f']} b1 {r['beta1']} mean lag {r['mean_lag']:.1f} max {r['max_lag']} odd {r['odd_lags']:.2f}")
for r in syn:
    if r["p"] in (16, 17): print(r["p"], r["layout"], r["t"], r["f"], r["u"], r["s"])
print("balance checked on", len(out["balance"]), "layouts and", out["random_layouts_checked"], "random ones")
