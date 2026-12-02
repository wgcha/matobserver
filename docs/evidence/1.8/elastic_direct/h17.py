"""계약 1.7 초안 H1(직선성 가드·탐색 영역 축소)·H2(σ̂ 보정) 후보 규칙 몽키패치 — plan17/ident17.py 'new' 모드와 같은 배선.
금속형·LTTB 곡선에서 1.6 max_slope가 깨지므로(설계 검토 H1) 그 경로의 비교는 이 패치를 켠 상태에서 한다."""
import sys

sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17")
from matobserver.engine import alignment as AL  # noqa: E402
import rule  # noqa: E402

_ON = {"v": False}


def install():
    if _ON["v"]:
        return
    rule.PARAMS["sigma"] = "scaled"
    REG, CUR, LASTINFO = {}, {"limit": None}, {}
    _prep, _asim = AL.prepare_test, AL.align_sim

    def msf(x, y, F_peak, cfg, *, w_abs=None):
        if w_abs is None:
            fit, info = rule.fit17(x, y, F_peak, cfg)
            LASTINFO.clear()
            LASTINFO.update(info)
            return fit
        fit, _ = rule.fit17(x, y, F_peak, cfg, w_abs=w_abs, x_limit=CUR["limit"])
        return fit

    def prep(x, y, response, cfg, **kw):
        LASTINFO.clear()
        at = _prep(x, y, response, cfg, **kw)
        if LASTINFO.get("n_reduce", 0) > 0:
            x_end = LASTINFO["x_end"]
            REG[id(at)] = (at, x_end - at.x0 + max(at.x0, 0.0))
        return at

    def asim(test, sim, cfg, **kw):
        ent = REG.get(id(test))
        CUR["limit"] = ent[1] if ent else None
        try:
            return _asim(test, sim, cfg, **kw)
        finally:
            CUR["limit"] = None

    AL.max_slope_fit, AL.prepare_test, AL.align_sim = msf, prep, asim
    # context.py는 `AL.prepare_test`를 모듈 속성으로 부르므로 위 교체로 충분
    _ON["v"] = True
