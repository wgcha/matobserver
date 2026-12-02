"""O-41 (c) 경계 재확인: 금속형 공칭 0.4 잡음 0.5% lttb/raw/uniform의 1.7 정렬 k₀ 편차(무잡음 uniform 같은 규칙 대비), 시드 1–5(정렬 픽스처)와 1–13.
H2 보정(σ̂/R, R > 1.5) 포함 = rule.PARAMS sigma 'scaled'. 메인 체크아웃 픽스처 사용."""
import sys
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17")
import numpy as np
import cmp_g2_lttb as L
import rule, m1
rule.PARAMS["sigma"] = sys.argv[1] if len(sys.argv) > 1 else "scaled"
ref = m1.lttb_case("metal", 0.4, 0.0, 0, "uniform")["k_new"]
for path in L.PATHS:
    for seeds in (L.SEEDS, tuple(range(1, 14))):
        kn = np.array([(1 + m1.lttb_case("metal", 0.4, 0.005, s, path)["k_new"]) / (1 + ref) - 1 for s in seeds])
        print(rule.PARAMS["sigma"], path, len(seeds), "med %+.4f%%" % (100 * np.median(kn)), "|med| %.4f%%" % (100 * abs(np.median(kn))),
              "max|| %.4f%%" % (100 * np.abs(kn).max()), [round(100 * v, 3) for v in kn], flush=True)
