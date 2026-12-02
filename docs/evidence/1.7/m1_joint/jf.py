"""(e) joint 예산 하한 3·(d+1) 영향: 설정 engine.stages.joint.max_evaluations로 동치 재현(모드 A G2 픽스처)."""
import sys, json
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
import numpy as np
import g2_seeds as GB
import cmp_g2 as G

KEY = "engine.stages.joint.max_evaluations"
S = range(1, 14)


def emit(tag, rows):
    E = np.abs([r["E_err"] for r in rows]); tab = np.array([r["tab_err"] for r in rows]); ratio = np.array([r["J"] / r["J_true"] for r in rows])
    out = {"case": tag, "E_med": round(float(np.median(E)), 5), "E_max": round(float(E.max()), 5), "tab_med": round(float(np.median(tab)), 5),
           "tab_max": round(float(tab.max()), 5), "Jr_max": round(float(ratio.max()), 4)}
    if "mu_err" in rows[0]:
        mu = np.array([r["mu_err"] for r in rows]); out.update(mu_med=round(float(np.median(mu)), 5), mu_max=round(float(mu.max()), 5))
    print(json.dumps(out), flush=True)


which = sys.argv[1]
if which == "bend":
    for tag, cfg in (("bend_table_N120_joint24(base)", None), ("bend_table_N120_joint33(floor)", {KEY: 33})):
        emit(tag, [GB.run_one("mat024_table", 0.005, s, cfg=cfg) for s in S])
elif which == "o23":
    for tag, cfg in (("o23_table_hd1.0_N160_joint32(base)", None), ("o23_table_hd1.0_N160_joint33(floor)", {KEY: 33})):
        emit(tag, [G.run_cyl("mat024_table", 0.005, s, hd=1.0, mu_true=0.1, mu_mode="fixed", barrel=False, cfg=cfg) for s in S])
elif which == "o24":
    for tag, cfg in (("o24_table_mu0.15_N160_joint32(base)", None), ("o24_table_mu0.15_N160_joint36(floor)", {KEY: 36})):
        emit(tag, [G.run_cyl("mat024_table", 0.005, s, hd=1.0, mu_true=0.15, mu_mode="identify", barrel=True, cfg=cfg) for s in S])
