from common import *
from matobserver.engine.context import cfg_get
with tempfile.TemporaryDirectory() as td:
    h = Harness(td)
    init = dict(h.prep.initial)
    EEL = {"a.E": 2.5e9 * 1.0086, "b.E": 4e9 * (1 - 0.0093)}
    thE = {**init, **EEL}
    # E 편향 크기 스캔(기본 초기값): 어느 편향부터 국소해로 가나
    for s in (0.0, 0.001, 0.002, 0.004, 0.006, 0.009, -0.002, -0.004, -0.009):
        b = {**init, "a.E": 2.5e9 * (1 + s), "b.E": 4e9 * (1 - s)}
        th, sr = h.stage("plastic", b, None, cap=150); rep(f"scan dE=({s:+.3f},{-s:+.3f})", th, sr)
    for sa, sb in ((0.009, 0.009), (-0.009, -0.009), (0.009, 0.0), (0.0, -0.009)):
        b = {**init, "a.E": 2.5e9 * (1 + sa), "b.E": 4e9 * (1 + sb)}
        th, sr = h.stage("plastic", b, None, cap=150); rep(f"scan dE=({sa:+.3f},{sb:+.3f})", th, sr)
    # 초기값 민감도 (E_el 고정)
    for e0 in (0.002, 0.005, 0.02):
        for n in (0.1, 0.2, 0.35):
            if (e0, n) == (0.005, 0.2): continue
            ini = {}
            for s in ("a", "b"):
                ini[f"{s}.eps0"] = e0; ini[f"{s}.n"] = n; ini[f"{s}.K"] = min(max(60.512e6 / e0 ** n, 60.513e6), 1.21e9)
            th, sr = h.stage("plastic", thE, ini, cap=150); rep(f"init eps0={e0} n={n}", th, sr)
