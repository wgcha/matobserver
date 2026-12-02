import json, numpy as np, os
S = __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17/"
rows = []
for f in ("ident_metal_new.jsonl", "ident_poly.jsonl", "ident_poly06.jsonl"):
    if os.path.exists(S + f):
        for l in open(S + f):
            if l.startswith("{"):
                rows.append(json.loads(l))
BASE = {"COMPLIANCE_MISSING", "COMPRESSION_E_UNRELIABLE", "RATE_DEPENDENCE_NOT_IDENTIFIED", "TABLE_NODES_BEYOND_VALID_RANGE"}
keys = sorted({(r["mode"], r["mat"], r["st"], r["path"]) for r in rows})
for k in keys:
    rr = [r for r in rows if (r["mode"], r["mat"], r["st"], r["path"]) == k]
    E = np.abs([r["E"] for r in rr]); t = np.array([r["tab"] for r in rr]); j = np.array([r["Jr"] for r in rr])
    print(k, "n", len(rr), "|E| med %.4f max %.4f" % (np.median(E), E.max()), "tab med %.4f max %.4f" % (np.median(t), t.max()),
          "Jr max %.3f" % j.max(), "reduced", rr[-1]["stat"]["reduced"], "/", rr[-1]["stat"]["tests"],
          sorted(set(sum([r["codes"] for r in rr], [])) - BASE))
for mat, st, path in (("polymer", 0.4, "raw"), ("polymer", 0.4, "uniform"), ("polymer", 0.6, "raw")):
    a = {r["seed"]: r for r in rows if (r["mode"], r["mat"], r["st"], r["path"]) == ("new", mat, st, path)}
    b = {r["seed"]: r for r in rows if (r["mode"], r["mat"], r["st"], r["path"]) == ("old", mat, st, path)}
    c = [s for s in a if s in b]
    print(mat, st, path, "identical (J,E,tab):", sum((a[s]["J"], a[s]["E"], a[s]["tab"]) == (b[s]["J"], b[s]["E"], b[s]["tab"]) for s in c), "/", len(c))
if os.path.exists(S + "jf.jsonl"):
    print(open(S + "jf.jsonl").read())
