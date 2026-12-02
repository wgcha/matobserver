"""a1_*.jsonl 요약: 구성·점 수·경로별 방법마다 |E| 중앙/최대(%) 와 부호 있는 중앙값."""
import sys, json
from collections import defaultdict
import numpy as np

KEYS = sys.argv[2].split(",") if len(sys.argv) > 2 else None
rows = [json.loads(l) for l in open(sys.argv[1])]
grp = defaultdict(list)
for r in rows:
    grp[(r["cfg"], r.get("n"), r.get("path", ""))].append(r)
meths = KEYS or [k for k, v in rows[0].items() if isinstance(v, float) and k not in ("seed",)]
print("cfg n path | " + " | ".join(meths))
for g, rs in grp.items():
    cells = []
    for k in meths:
        v = np.array([r.get(k, np.nan) for r in rs], dtype=float)
        if k.endswith("over_xy") or k.endswith("over_ey") or k.endswith("_se") or k == "shear_factor":
            cells.append(f"{np.nanmedian(v):.3g}[{np.nanmin(v):.3g},{np.nanmax(v):.3g}]")
        else:
            a = np.abs(v) * 100
            cells.append(f"{np.nanmedian(a):.2f}/{np.nanmax(a):.2f}({np.nanmedian(v)*100:+.2f})")
    print(g, "|", " | ".join(cells))
