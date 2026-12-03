"""o49_direct.jsonl 요약: 항목마다 |E| 중앙/최대 %(O-27·O-27f는 굽힘·압축 카드 E), 테이블 중앙/최대 %, J/J(참값) 최대,
|Δμ| 중앙/최대, 평가 수 중앙. 사용: python o49_summ.py [o49_direct.jsonl] (기본: 이 파일 옆)."""
import os
import json, sys
import numpy as np
for line in open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "o49_direct.jsonl"), encoding="utf-8"):
    d = json.loads(line); rows = d["rows"]; it = d["item"]
    def mm(key, f=lambda r, k: r.get(k)):
        v = np.abs([f(r, key) for r in rows if f(r, key) is not None])
        return f"{np.median(v)*100:.2f}/{v.max()*100:.2f}" if len(v) else "-"
    parts = []
    if rows and "Ek" in rows[0]:
        for k in ("flexural", "compressive"):
            v = np.abs([r["Ek"][k] for r in rows]); parts.append(f"E_{k[:4]} {np.median(v)*100:.2f}/{v.max()*100:.2f}")
    else:
        parts.append("E " + mm("E"))
    if rows and rows[0].get("tab") is not None:
        parts.append("tab " + mm("tab"))
    if rows and rows[0].get("ratio") is not None:
        parts.append(f"ratio≤{max(r['ratio'] for r in rows):.3f}")
    if rows and "dmu" in rows[0]:
        v = [r["dmu"] for r in rows]; parts.append(f"dmu {np.median(v):.4f}/{max(v):.4f}")
    if rows and "ev" in rows[0]:
        parts.append(f"ev {np.median([r['ev'] for r in rows]):.0f}")
    print(f"{it:28s} " + " | ".join(parts))
