"""결과 확정 단계: 슬롯 카드(result.md §2·§3), 왕복 검사(§4.9), explicit 재현 검사(§4.12), 메타데이터(§4), artifact(§6).

(1.7) result.md §4.1 `window.x_toe_search_hi`(run 평균)·`toe_search_reductions`(run 최대)·`noise_ratio`(run 평균),
`runs[].curve_source`·`curve_fetch`, `cases[].output_steps`; §4.8 단계 세부 필드(`reason_detail`·`optimizer_stats`·
`evaluations_failed/penalized/fallback`·`best_objective_sq`·`phases`·`reserved_evaluations`)와 `budget_recommended`;
§4.10 경고 `SOURCE_FETCH_FALLBACK`(context = `specimen_meta.source_fallback`, run_id 최상위)·`CURVE_DOWNSAMPLED_INPUT`·
`OPTIMIZER_STOP_DEGRADED`.

(1.8) result.md §2 `cards[]`(종류별 카드 — 같은 소성, E만 다름, 주 카드 = 첫 시험 종류 = 1.7 `card_blocks`), §4.1 `friction`
`material_class`·`class_source`·`family`·`recommended_<c>`, §4.4 종류별 E_scaled, §4.8 `per_stage.elastic_direct`·
`e_by_stage[].kind`, §4.10 `FRICTION_RECOMMENDED_USED`·탄성 경고(direct만), §4.11 `matnexus.elastic_results`, §4.14
`metadata.elastic`, §6 카드 artifact `modulus_kind`(카드가 여럿일 때만, 파일 이름 `{slot}_{kind}_…`). `config_hash` 하위집합은
`core.config.in_config_hash`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import shutil
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

import matobserver
from matobserver.core import errors as E
from matobserver.core.config import CONFIG_HASH_KEYS, CONFIG_HASH_PREFIXES, in_config_hash
from matobserver.core.hashing import sha256_digest, sha256_json
from matobserver.core.types import NeutralMaterial, RunOverrides, RunState, TableRow, TestData

from . import alignment as AL
from . import explicit_check as XC
from . import roundtrip as RT
from .context import Prepared, SlotCtx, TestCtx, engine_params_for, geometry_spec, warn
from .evaluate import EvalRecord, Evaluator, materials_for, split_theta

# (1.8) config_hash 하위집합(`CONFIG_HASH_PREFIXES`·`CONFIG_HASH_KEYS`)은 core/config.py 상수 하나를 쓴다(위 import —
# B-43: 설정 키의 해시 포함 여부 `in_config_hash`와 같은 정의, 이 모듈 이름으로도 다시 내보낸다)
#: (1.8) 압축 마찰 보정식 검증 범위의 μ 상한(testspec.md §8.9.4) — `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` `mu_in_range`
MU_IN_RANGE_MAX = 0.2

ASSUMPTION_TEXT = {
    "J2_ISOTROPIC_HARDENING": "J2 등방경화",
    "RATE_INDEPENDENT": "변형률속도 무관(근거: metadata.rate.reference_strain_rate_1_s)",
    "TEMPERATURE_INDEPENDENT": "온도 무관",
    "POISSON_RATIO_INPUT": "푸아송비는 입력값(식별하지 않음)",
    "NO_DAMAGE": "파단·손상 미포함",
    "ISOTROPIC_EQUIVALENT": "등가 등방성(모드 A)",
    "RIGID_JIG": "지그 강체",
    "COMPLIANCE_FROM_RECIPE": "컴플라이언스는 레시피 교정값",
    "ELASTIC_ONLY": "탄성 계수만 식별(취성 재료)",
    "FRICTION_FIXED": "지그–시편 마찰 고정",
    # (1.4) result.md §4.2
    "FRICTION_COULOMB": "압판 마찰을 Coulomb 상수 μ로 모델링",
    "FRICTION_IDENTIFIED": "마찰 계수 μ를 식별함",
    "AXISYMMETRIC_MODEL": "축대칭 2D 해석(시편·하중 축대칭 가정)",
    "SYMMETRY_EIGHTH": "1/8 대칭(상·하 압판 마찰 동일 가정)",
    "BARREL_AFTER_UNLOAD": "배럴링 지름은 제하 후 측정값을 최종 변위 해석값과 비교(탄성 회복 무시)",
}

MEDIA = {".json": "application/json", ".csv": "text/csv", ".k": "text/plain", ".zip": "application/zip"}


def clean(obj: Any) -> Any:
    """JSON 직렬화 가능한 순수 파이썬 값(NaN·inf → None)."""
    if isinstance(obj, Mapping):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [clean(v) for v in obj.tolist()]
    if isinstance(obj, (np.floating,)):
        obj = float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Path):
        return obj.as_posix()
    return obj


# ======================================================================================
# artifact
# ======================================================================================
class Artifacts:
    def __init__(self, services: Any) -> None:
        self.services = services
        self.root = Path(services.workdir("artifacts"))
        self.refs: list[dict[str, Any]] = []

    def add(self, path: Path, kind: str, *, slot: str | None = None, test_key: str | None = None,
            modulus_kind: str | None = None) -> str | None:
        """(1.8) `modulus_kind`: 종류별 카드가 여럿인 잡의 카드 artifact(result.md §6) — 있을 때만 서비스에 넘긴다(1.7 시그니처
        서비스 호환). ArtifactRef 에는 항상 `modulus_kind` 키(그 밖 null)."""
        try:
            if modulus_kind is not None:
                aid = self.services.add_artifact(path, kind, slot=slot, test_key=test_key, modulus_kind=modulus_kind)
            else:
                aid = self.services.add_artifact(path, kind, slot=slot, test_key=test_key)
        except Exception:
            return None
        data = Path(path).read_bytes()
        self.refs.append({"artifact_id": aid, "kind": kind, "media_type": MEDIA.get(Path(path).suffix, "application/octet-stream"),
                          "filename": Path(path).name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                          "slot": slot, "test_key": test_key, "modulus_kind": modulus_kind,
                          "created_at": datetime.now(timezone.utc).isoformat()})
        return aid

    def write_text(self, name: str, text: str) -> Path:
        p = self.root / name
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def write_json(self, name: str, obj: Any) -> Path:
        return self.write_text(name, json.dumps(clean(obj), sort_keys=True, indent=1, ensure_ascii=False))

    def write_csv(self, name: str, header: Sequence[str], rows: Sequence[Sequence[Any]]) -> Path:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None or (isinstance(v, float) and not math.isfinite(v)) else
                        (repr(float(v)) if isinstance(v, (float, np.floating)) else v) for v in r])
        return self.write_text(name, buf.getvalue())

    def zip_dir(self, name: str, src: Path, exclude_suffixes: Sequence[str] = ()) -> Path | None:
        src = Path(src)
        if not src.is_dir():
            return None
        p = self.root / name
        with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(x for x in src.rglob("*") if x.is_file()):
                if any(f.name.endswith(s) for s in exclude_suffixes):
                    continue
                zi = zipfile.ZipInfo(f.relative_to(src).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, f.read_bytes())
        return p


# ======================================================================================
# 카드·유효 범위
# ======================================================================================
def valid_ranges(prep: Prepared, rec: EvalRecord) -> dict[str, dict[str, Any]]:
    """슬롯별 εp_valid = 기여 케이스별 값 중 최대(result.md §3.2). (1.4) 압축 기여분(케이스 OutputRequest.field_percentile
    있음) = min(field_max, 체적 가중 p-백분위), 백분위가 정하면 source = field_percentile (testspec.md §13.13)."""
    out: dict[str, dict[str, Any]] = {}
    pcase = {}
    for tc in prep.tests:
        for cc in tc.cases:
            if cc.sim_case is not None:
                pcase[cc.case_id] = getattr(cc.sim_case.output, "field_percentile", None)
    for cid, co in rec.cases.items():
        if co.extracted is None:
            continue
        fp = getattr(co.extracted, "field_percentile", None) or {}
        for slot, fm in co.extracted.field_max.items():
            v = fm.get("eff_plastic_strain")
            if v is None:
                continue
            v = float(v)
            src = "field_max"
            if pcase.get(cid) is not None and slot in fp and fp[slot].get("value") is not None:
                pv = float(fp[slot]["value"])
                if pv < v:
                    v, src = pv, "field_percentile"
            cur = out.setdefault(slot, {"max_plastic_strain": 0.0, "source": "field_max", "test_keys": []})
            if v > cur["max_plastic_strain"] or not cur["test_keys"]:
                cur["source"] = src if v >= cur["max_plastic_strain"] else cur["source"]
            cur["max_plastic_strain"] = max(cur["max_plastic_strain"], v)
            if co.test_key not in cur["test_keys"]:
                cur["test_keys"].append(co.test_key)
    return out


def _valid_range_record(prep: Prepared, ev: Evaluator, theta: Mapping[str, float], rec: EvalRecord, cfg: Any) -> EvalRecord:
    """유효 범위(result.md §2 valid_range)는 비교 구간 끝 X_u 시점의 field_max 여야 한다. 해석은 overtravel 포함
    mo_dend까지 가므로, 최적 θ를 mo_dend = X_u로 1회 더 풀어(예산 밖, history stage=diagnostics) 그 field_max 를 쓴다."""
    if not any(m.table is not None for m in rec.materials.values()):
        return rec
    from dataclasses import replace as _r

    saved = {}
    try:
        for tc in prep.tests:
            for cc in tc.cases:
                sc = cc.sim_case
                if sc is None or cc.X_u <= 0:
                    continue
                saved[cc.case_id] = (cc, sc)
                eng = {}
                from .context import disp_scale, length_basis_ratio

                target = float(cc.X_u)
                g, ds = length_basis_ratio(tc, cc), disp_scale(tc, cc)
                if g != 1.0 or ds != 1.0:  # (1.4) 모델 좌표 = 전체 변형 × g / disp_scale
                    target = float(cc.X_u) * g / ds
                for mode, ep in sc.engine_params_si.items():
                    ep = dict(ep)
                    f = target / float(ep["mo_dend"])
                    ep["mo_dend"] = target
                    if mode == "explicit":
                        ep["mo_tend"] = float(ep["mo_tend"]) * f
                    ep.update(AL.output_intervals(cc.dx_min, ep["mo_dend"], ep["mo_tend"], cfg))
                    eng[mode] = ep
                cc.sim_case = _r(sc, engine_params_si=eng)
        if not saved:
            return rec
        vr_rec = ev.evaluate(theta, "final", elastic_only=False, history_stage="diagnostics")
        ev.finish(vr_rec, is_best=False)
        ok = all(c.extracted is not None and c.extracted.field_max for c in vr_rec.cases.values())
        return vr_rec if ok else rec
    finally:
        for cc, sc in saved.values():
            cc.sim_case = sc


def _is_coeff(sc: SlotCtx, local: Mapping[str, float]) -> bool:
    try:
        return (sc.model.describe(local).get("hardening") or {}).get("law") is not None
    except Exception:
        return False


def result_card(sc: SlotCtx, local: Mapping[str, float], eps_valid: float | None, services: Any,
                warnings: list[dict[str, Any]]) -> tuple[NeutralMaterial, dict[str, Any] | None]:
    """result.md §3.1·§3.2 테이블 규칙 적용 카드와 extrapolation 객체."""
    cfg = services.config
    base = sc.model.to_neutral(local)
    if base.table is None:
        return base, None
    method = str(cfg.get("result.extrapolation_method"))
    ext_to = cfg.get("result.extrapolate_to_strain")
    first = float(cfg.get("result.table_first_step"))
    ev = float(eps_valid) if eps_valid is not None else float(base.table[-1].plastic_strain)
    coeff = _is_coeff(sc, local)
    if coeff:
        s_max = max(ev, 2.0 * first)
        opts = dict(sc.options)
        opts.update({"max_strain": s_max, "max_strain_auto": False, "table_points": int(cfg.get("result.table_points")),
                     "table_spacing": cfg.get("result.table_spacing"), "table_first_step": first})
        m = type(sc.model)(opts)
        m.bind(sc.reference)
        m.initial_guess(dict(getattr(sc.model, "_hints", {}) or {}))
        card = m.to_neutral(local)
        rows = list(card.table or ())
        first_ex = None
        if ext_to is not None and float(ext_to) > s_max:
            first_ex = len(rows)
            ext_pts = np.linspace(s_max, float(ext_to), 6)[1:]
            if method == "hardening_law":
                opts2 = dict(opts, max_strain=float(ext_to))
                m2 = type(sc.model)(opts2)
                m2.bind(sc.reference)
                full = m2.stress(ext_pts, local) if hasattr(m2, "stress") else None
            else:
                full = None
            if full is None:
                e1, e2 = rows[-2].plastic_strain, rows[-1].plastic_strain
                slope = (rows[-1].true_stress - rows[-2].true_stress) / (e2 - e1)
                full = rows[-1].true_stress + slope * (ext_pts - e2)
            last = rows[-1].true_stress
            for e, s in zip(ext_pts, full):
                last = max(last, float(s))
                rows.append(TableRow(float(e), last))
        card = NeutralMaterial(elastic=card.elastic, table=tuple(rows))
        extrap = {"method": method, "beyond_plastic_strain": ev, "rows_extrapolated_from_index": first_ex}
        return card, extrap
    # 테이블 모드: 노드 그대로, εp_valid 밖 노드는 외삽 표시 + 경고
    rows = list(base.table)
    beyond = [i for i, r in enumerate(rows) if r.plastic_strain > ev * (1 + 1e-9)]
    first_ex = beyond[0] if beyond else None
    if beyond:
        warnings.append(warn(E.TABLE_NODES_BEYOND_VALID_RANGE,
                             f"테이블 노드 {len(beyond)}개가 유효 범위 εp ≤ {ev:.4g} 밖(식별 근거 약함)", slot=sc.name))
    if ext_to is not None and float(ext_to) > rows[-1].plastic_strain:
        e1, e2 = rows[-2].plastic_strain, rows[-1].plastic_strain
        slope = (rows[-1].true_stress - rows[-2].true_stress) / (e2 - e1)
        first_ex = first_ex if first_ex is not None else len(rows)
        for e in np.linspace(e2, float(ext_to), 6)[1:]:
            rows.append(TableRow(float(e), float(rows[-1].true_stress + slope * (e - rows[-1].plastic_strain))))
    card = NeutralMaterial(elastic=base.elastic, table=tuple(rows))
    return card, {"method": "last_slope", "beyond_plastic_strain": ev, "rows_extrapolated_from_index": first_ex}


def _at_bound(p, v: float, tol: float) -> bool:
    if p.scale == "log" and p.lower > 0 and v > 0:
        lo, hi, x = math.log(p.lower), math.log(p.upper), math.log(v)
    else:
        lo, hi, x = p.lower, p.upper, v
    if hi <= lo:
        return False
    u = (x - lo) / (hi - lo)
    return u <= tol or u >= 1.0 - tol


def _param_result(p, v: float, tol: float) -> dict[str, Any]:
    return {"value": float(v), "unit": p.unit, "stage": p.stage, "lower": float(p.lower), "upper": float(p.upper),
            "initial": (float(p.initial) if p.initial is not None else None), "at_bound": _at_bound(p, float(v), tol)}


# ======================================================================================
# 메인
# ======================================================================================
def finalize(*, prep: Prepared, ev: Evaluator, services: Any, results: list, theta: dict[str, float],
             final_rec: EvalRecord, post_fit: list, flags: list, diag_warnings: list, diag_raw: dict, n_budget: int,
             t_start: float, wall: float, created_at: str) -> dict[str, Any]:
    cfg, reg = services.config, services.registry
    spec = prep.spec
    prep._cfg = cfg  # type: ignore[attr-defined]
    prep._theta = dict(theta)  # type: ignore[attr-defined]
    prep._results = list(results)  # type: ignore[attr-defined]  # (1.8) 카드 e_source(used_source)
    warnings: list[dict[str, Any]] = list(prep.warnings) + list(diag_warnings)
    arts = Artifacts(services)
    tol_b = float(cfg.get("result.at_bound_tol"))
    locals_, test_theta = split_theta(prep, theta)

    # ---- best 실행 폴더 사본 ----
    best_dirs: dict[str, Path] = {}
    for cid, co in final_rec.cases.items():
        dst = Path(services.workdir("best", cid))
        if co.workdir.is_dir():
            shutil.copytree(co.workdir, dst, dirs_exist_ok=True)
        best_dirs[cid] = dst

    # ---- 슬롯 결과 ----
    vr = valid_ranges(prep, _valid_range_record(prep, ev, theta, final_rec, cfg))
    slots_out: list[dict[str, Any]] = []
    final_cards: dict[str, NeutralMaterial] = {}
    es = prep.elastic
    E_final = kind_E_final(prep, theta)  # (1.8) 종류별 최종 E (result.md §4.14 value_final)
    kind_cards: dict[str, list[tuple[dict[str, Any], NeutralMaterial]]] = {}
    for sc in prep.slots:
        caps = sc.model.capabilities()
        if sc.identify:
            local = locals_[sc.name]
            per_kind = es is not None and es.active and sc.name == es.slot
            if per_kind:  # (1.8) 주 카드 종류의 최종 E로 카드(종류별 카드는 E만 바꾼다 — result.md §2 cards[])
                local = {**local, "E": float(E_final[es.primary_kind])}
            rng = vr.get(sc.name)
            base = sc.model.to_neutral(local)
            card, extrap = result_card(sc, local, rng["max_plastic_strain"] if (rng and base.table is not None) else None,
                                       services, warnings)
            identified = {}
            if per_kind and es.direct and es.E_param is not None:  # (1.8) testspec.md §8.9.10 identified_params.E = 주 카드 종류
                pr = _param_result(es.E_param, float(E_final[es.primary_kind]), tol_b)
                pr["initial"] = float(es.E_by_kind[es.primary_kind])
                identified["E"] = pr
                if pr["at_bound"]:
                    warnings.append(warn(E.PARAM_AT_BOUND, f"{sc.name}.E 가 경계 근처", slot=sc.name, param="E"))
            for p in sc.space_local.params:
                pr = _param_result(p, local[p.name], tol_b)
                identified[p.name] = pr
                if pr["at_bound"]:
                    warnings.append(warn(E.PARAM_AT_BOUND, f"{sc.name}.{p.name} 가 경계 근처", slot=sc.name, param=p.name))
            fixed = {k: {"value": float(v), "source": "request.params"} for k, v in sc.fixed_values.items()}
            if per_kind and es.external == "matnexus_adopted":  # 외부 E(MatNexus 채택, 요청 elastic.source) — 주 카드 종류 값
                fixed["E"] = {"value": float(E_final[es.primary_kind]), "source": "request.params"}
            desc = dict(sc.model.describe(local))
            hard = desc.get("hardening") or {"law": None, "coefficients": None}
        else:
            card = sc.reference
            assert card is not None
            rng = vr.get(sc.name) if card.table is not None else None
            extrap = None
            identified = {}
            fixed = {}
            hard = {"law": None, "coefficients": None}
        src_ref = "request.reference" if sc.reference is not None else "config.default"
        fixed["poisson_ratio"] = {"value": float(card.elastic.poisson_ratio), "source": src_ref}
        fixed["density"] = {"value": float(card.elastic.density),
                            "source": "config.default" if sc.density_defaulted else src_ref}
        final_cards[sc.name] = card
        kind_cards[sc.name] = slot_cards(prep, sc, card, E_final)
        kw = caps.solver_keyword.get("lsdyna")
        if card.table is None and kw == "MAT_024":
            kw = "MAT_001"
        slots_out.append({
            "slot": sc.name, "role": sc.role, "member_position": sc.member_position,
            "material_model": {"name": sc.model_name, "version": sc.model_version,
                               "options": clean(sc.model.resolved_options() if hasattr(sc.model, "resolved_options")
                                                else sc.options)},
            "regularization": _regularization(sc, locals_.get(sc.name)),
            "card_blocks": card.to_card_blocks(),
            "identified_params": identified, "fixed_params": fixed,
            "valid_range": (clean(rng) if (rng is not None and card.table is not None) else None),
            "extrapolation": extrap, "hardening": clean(hard), "derived": {"lsdyna_keyword": kw},
            "material_family": str(getattr(caps, "family", "j2_plasticity")),
            "cards": [c for c, _m in kind_cards[sc.name]],  # (1.8) result.md §2 CardResult — 주 카드 먼저
        })

    # ---- 왕복 검사 (§4.9) ----
    rt_enabled = bool(cfg.get("verify.roundtrip_enabled"))
    rt = {"enabled": rt_enabled, "per_slot": []}
    if rt_enabled:
        tol = float(cfg.get("verify.roundtrip_tol"))
        for so in slots_out:
            card = final_cards[so["slot"]]
            if card.table is None:
                continue
            smax = cfg.get("verify.roundtrip_strain")
            if smax is None:
                smax = (so["valid_range"] or {}).get("max_plastic_strain") or card.table[-1].plastic_strain
            smax = min(float(smax), float(card.table[-1].plastic_strain)) if smax else float(card.table[-1].plastic_strain)
            if smax <= 0:
                smax = float(card.table[-1].plastic_strain)
            wd = Path(services.workdir("roundtrip", so["slot"]))
            services.progress("finalize", roundtrip_slot=so["slot"])
            res = dict(RT.check(so["slot"], card, ev.adapter, wd, smax, tol, timeout_s=ev.timeout))
            zp = arts.zip_dir(f"roundtrip_{so['slot']}.zip", wd)
            if zp is not None:
                res["artifact_id"] = arts.add(zp, "roundtrip", slot=so["slot"])
            rt["per_slot"].append(res)
            if not res.get("passed"):
                warnings.append(warn(E.ROUNDTRIP_FAILED, f"왕복 검사 실패(max_rel_err={res.get('max_rel_err')})",
                                     slot=so["slot"]))

    # ---- explicit 재현 검사 (§4.12) ----
    xc = _explicit_check(prep, ev, services, final_rec, final_cards, arts, warnings, kind_cards=kind_cards)

    # ---- 경고: 해석 상태 ----
    ke_max = float(cfg.get("solver.explicit.max_ke_ratio"))
    for co in final_rec.cases.values():
        if co.status is not None and co.status.fallback_used:
            warnings.append(warn(E.FALLBACK_EXPLICIT_USED, f"{co.case_id}: implicit 실패 → explicit 사용", test_key=co.test_key))
        if co.extracted is not None and co.extracted.energy.get("ke_ie_ratio_max") is not None:
            if float(co.extracted.energy["ke_ie_ratio_max"]) > ke_max:
                warnings.append(warn(E.KE_RATIO_HIGH, f"{co.case_id}: KE/IE {co.extracted.energy['ke_ie_ratio_max']:.3g}",
                                     test_key=co.test_key))
    warnings.extend(_curve_source_warnings(prep))
    warnings.extend(degraded_warnings(results))
    warnings.extend(friction_recommended_warnings(prep))  # (1.8) result.md §4.10 (탄성 방식과 무관)
    if es is not None and es.direct:  # (1.8) 탄성 경고 — direct 모드(직접 산정 E)에서만
        warnings.extend(friction_corrected_warnings(prep, cfg))
        warnings.extend(friction_identified_warnings(prep, theta, results))
    elapsed = time.monotonic() - t_start
    if any(r.reason == "wall_time" for r in results):
        warnings.append(warn(E.WALL_TIME_REACHED, "budget.max_wall_time_s 도달: 그때까지의 최적점 사용"))
    for f in flags:
        warnings.append(warn(f["code"], f"{f['stage']}: {', '.join(f['params'])} ({f['value']:.3g})",
                             param=",".join(f["params"])))

    # ---- metadata ----
    rate = _rate(prep, warnings)
    meta = {
        "test_types": sorted({tc.spec_name for tc in prep.tests}),
        "matnexus_test_type_keys": sorted({k for tc in prep.tests for k in tc.spec.matnexus_test_type_keys}),
        "tests": [_test_summary(tc, test_theta.get(tc.key, {}), tol_b, prep, cfg) for tc in prep.tests],
        "assumptions": _assumptions(prep, final_cards),
        "residuals": _residuals(results, final_rec),
        "uncertainty": _uncertainty(prep, theta, final_rec),
        "identifiability": {"precheck": prep.precheck, "post_fit": post_fit, "flags": flags,
                            "recommendations": diag_raw.get("recommendations", [])},
        "compliance": [_compliance(tc, test_theta.get(tc.key, {})) for tc in prep.tests],
        "equivalence": _equivalence(prep),
        "termination": _termination(results, elapsed, prep),
        "roundtrip": rt,
        "warnings": [],
        "traceability": _traceability(prep, ev, results, services),
        "explicit_check": xc,
        "rate": rate,
        "elastic": elastic_metadata(prep, theta, results),  # (1.8) result.md §4.14
    }
    if not post_fit and not any(w["code"] == E.DIAGNOSTICS_SKIPPED for w in warnings) and results:
        if not bool(cfg.get("identifiability.post_fit")):
            warnings.append(warn(E.DIAGNOSTICS_SKIPPED, "identifiability.post_fit=false"))

    # ---- artifact ----
    for so in slots_out:
        cards = kind_cards[so["slot"]]
        multi = len(cards) > 1
        for cr, cm in cards:  # (1.8) 카드마다 card_blocks_json·card_lsdyna, 주 카드 먼저(result.md §2·§6)
            mk = cr["kind"] if multi else None
            stem = f"{so['slot']}_{mk}" if mk else so["slot"]
            p = arts.write_json(f"{stem}_card_blocks.json", cr["card_blocks"])
            arts.add(p, "card_blocks_json", slot=so["slot"], modulus_kind=mk)
            _render_card(arts, ev, prep, so, cm, warnings, modulus_kind=mk, e_source=cr.get("e_source"))
    for tc in prep.tests:
        for cc in tc.cases:
            co = final_rec.cases.get(cc.case_id)
            if co is not None and co.extracted is not None:
                for rk, cv in co.extracted.curves.items():
                    p = arts.write_csv(f"curve_raw_{cc.case_id}_{rk}.csv", ["x_m", "f_N"],
                                       list(zip(np.asarray(cv.x).tolist(), np.asarray(cv.y).tolist())))
                    arts.add(p, "curve_raw", test_key=tc.key)
            zp = arts.zip_dir(f"deck_best_{cc.case_id}.zip", best_dirs.get(cc.case_id, Path("/nonexistent")))
            if zp is not None:
                arts.add(zp, "deck_best", test_key=tc.key)
            if cc.mesh is not None and Path(cc.mesh.mesh_path).is_file():
                dst = arts.root / f"mesh_{cc.case_id}.k"
                shutil.copyfile(cc.mesh.mesh_path, dst)
                arts.add(dst, "mesh", test_key=tc.key)
        for i, rc in enumerate(tc.runs):
            for resp in tc.responses:
                pair = final_rec.pairs.get((rc.run.run_id, resp.response_key))
                if pair is None:
                    continue
                rows = [(float(x), float(fe), (float(fs) if math.isfinite(fs) else None),
                         (float(fs - fe) if math.isfinite(fs) else None), str(rg))
                        for x, fe, fs, rg in zip(pair.x, pair.f_exp, pair.f_sim, pair.region)]
                p = arts.write_csv(f"curve_compare_{tc.key}_r{i}_{resp.response_key}.csv",
                                   ["x_m", "f_exp_N", "f_sim_N", "residual_N", "region"], rows)
                arts.add(p, "curve_compare", test_key=tc.key)
    names = list(prep.space.names())
    if es is not None and es.direct:  # (1.8) direct joint가 푼 종류별 E(θ 밖 단계 확정값 — joint 평가에만 있음) 열
        names += [n for n in dict.fromkeys(es.theta_names.values())
                  if n not in names and any(n in h["theta"] for h in ev.history)]
    hist_rows = [[h["eval_index"], h["stage"], h["J"], h["status"]] + [h["theta"].get(n) for n in names] for h in ev.history]
    arts.add(arts.write_csv("history.csv", ["eval_index", "stage", "J", "status"] + names, hist_rows), "history")
    conv = {r.stage: {"best_J": [float(v) for v in r.best_J_history], "evaluations": r.evaluations} for r in results}
    arts.add(arts.write_json("convergence.json", conv), "convergence_plot_data")
    arts.add(arts.write_json("identifiability.json", {"post_fit": post_fit, "flags": flags, "raw": diag_raw,
                                                      "precheck": prep.precheck}), "identifiability_json")

    meta["warnings"] = _dedupe(warnings)
    result = {
        "schema_version": "1.0",
        "job_id": spec.job_id,
        "status": "succeeded",
        "created_at": created_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "units": {"length": "m", "force": "N", "stress": "Pa", "strain": "1", "density": "kg/m^3", "time": "s",
                  "compliance": "m/N"},
        "slots": slots_out,
        "metadata": meta,
        "artifacts": arts.refs,
    }
    return clean(result)


def _render_card(arts: Artifacts, ev: Evaluator, prep: Prepared, so: Mapping[str, Any], card: NeutralMaterial,
                 warnings: list[dict[str, Any]], *, modulus_kind: str | None = None, e_source: str | None = None) -> None:
    """(1.1, result.md §5) card_lsdyna = 결과 NeutralMaterial(절단·외삽 반영)을 SolverAdapter.render_card로 재렌더링.
    어댑터 card_format이 None이면 생략. 최적점 실행 폴더 카드 복사 금지. (1.8) 종류별 카드(`modulus_kind`)면 파일 이름
    `{slot}_{kind}_card.k`·머리 주석에 모듈러스 종류·E 출처, artifact `modulus_kind`(카드 하나면 1.7 그대로)."""
    fmt = getattr(ev.adapter.capabilities(), "card_format", None)
    render = getattr(ev.adapter, "render_card", None)
    if fmt is None or render is None:
        return
    from .context import slot_bindings

    binding = None
    for tc in prep.tests:
        bs = slot_bindings(tc.manifest, [so["slot"]])
        if bs:
            binding = bs[0]
            break
    if binding is None:
        return
    opts = {"title": f"matobserver {prep.spec.job_id} slot {so['slot']}",
            "header_comments": [f"job_id={prep.spec.job_id}", f"slot={so['slot']}",
                                f"material_model={so['material_model']['name']}@{so['material_model']['version']}",
                                "source=result card_blocks (valid-range truncated)", "units=mm-N-s-tonne"]}
    if modulus_kind is not None:
        opts["title"] = f"matobserver {prep.spec.job_id} slot {so['slot']} {modulus_kind}"
        opts["header_comments"] = opts["header_comments"] + [f"modulus_kind={modulus_kind}", f"e_source={e_source}"]
    try:
        text = render(card, binding, opts)
    except NotImplementedError:
        return
    except Exception:  # 2차 산출물 실패는 결과 확정을 막지 않는다(카드 없이 진행)
        return
    ext = ".k" if fmt == "lsdyna_k" else ".txt"
    stem = f"{so['slot']}_{modulus_kind}" if modulus_kind is not None else so["slot"]
    p = arts.write_text(f"{stem}_card{ext}", text)
    arts.add(p, "card_lsdyna" if fmt == "lsdyna_k" else f"card_{fmt}", slot=so["slot"], modulus_kind=modulus_kind)


# ======================================================================================
# (1.8) 탄성 E — 종류별 카드·metadata.elastic·탄성 경고 (result.md §2·§4.10·§4.14, testspec.md §8.9)
# ======================================================================================
def kind_E_final(prep: Prepared, theta: Mapping[str, float]) -> dict[str, float]:
    """모듈러스 종류별 최종 E(카드 E). 엔진이 종류별 E를 쓰는 잡(`active`)은 종류마다(joint가 풀었으면 θ 값), 그 밖(`femu`·
    `params.E.fixed_value`)은 슬롯 E 하나를 모든 종류에."""
    es = prep.elastic
    if es is None or not es.kinds:
        return {}
    if es.active:
        return {k: es.E_for(k, theta) for k in es.kinds}
    locals_, _ = split_theta(prep, theta)
    v = (locals_.get(es.slot) or {}).get("E") if es.slot else None
    return {k: float(v) for k in es.kinds} if v is not None else {}


def used_source(prep: Prepared, kind: str, results: Sequence[Any] = ()) -> str | None:
    """result.md §4.14 `moduli.<k>.used_source`: `user` | `matnexus_adopted` | `fe`(femu) | `direct` | `direct_joint`(joint가
    그 종류 E를 풀고 채택됨)."""
    es = prep.elastic
    if es is None or str(prep.spec.materials.mode).upper() != "A":  # 모드 B: moduli = {}(result.md §4.14) → 카드 e_source null
        return None
    if es.external is not None:
        return es.external
    if es.method != "direct":
        return "fe"
    jr = next((r for r in results if r.stage == "joint"), None)
    if kind in es.joint_kinds and jr is not None and jr.accepted:
        return "direct_joint"
    return "direct"


def slot_cards(prep: Prepared, sc: SlotCtx, card: NeutralMaterial,
               E_final: Mapping[str, float]) -> list[tuple[dict[str, Any], NeutralMaterial]]:
    """result.md §2 `cards[]` + 카드별 NeutralMaterial. direct 다중 종류(엔진이 종류별 E를 씀)면 종류마다(요청 첫 등장 순,
    주 카드 먼저) — 같은 소성 테이블·계수·ν·ρ에 `elastic.youngs_modulus`만 그 종류의 최종 E. 그 밖은 1개(1.7 카드)."""
    es = prep.elastic
    from dataclasses import replace as _r

    kinds = list(es.kinds) if es is not None else []
    tk_all = [tc.key for tc in prep.tests]
    if es is None or not sc.identify or not es.active or sc.name != es.slot or len(kinds) <= 1:
        k0 = es.primary_kind if es is not None else None
        src = used_source(prep, k0, getattr(prep, "_results", ())) if (es is not None and sc.identify and k0) else None
        return [({"kind": k0, "kinds": kinds, "test_keys": tk_all, "primary": True, "e_source": src,
                  "card_blocks": card.to_card_blocks()}, card)]
    out = []
    for k in kinds:
        cm = card if k == es.primary_kind else NeutralMaterial(
            elastic=_r(card.elastic, youngs_modulus=float(E_final[k])), table=card.table)
        out.append(({"kind": k, "kinds": [k], "test_keys": [t for t in tk_all if es.test_kind.get(t) == k],
                     "primary": k == es.primary_kind, "e_source": used_source(prep, k, getattr(prep, "_results", ())),
                     "card_blocks": cm.to_card_blocks()}, cm))
    return out


def friction_recommended_warnings(prep: Prepared) -> list[dict[str, Any]]:
    """`FRICTION_RECOMMENDED_USED`(result.md §4.10 — μ 해석 3번 권장값을 쓴 압축 시험마다, context {mu, material_class,
    class_source, family})."""
    out = []
    for tc in prep.tests:
        fr = dict(tc.friction or {})
        src = str(fr.get("source") or "")
        if not (tc.is_compression and src.startswith("recommended_")):
            continue
        w = warn(E.FRICTION_RECOMMENDED_USED, f"μ가 요청에 없어 재료 종류 {fr.get('material_class')}의 권장값 "
                                              f"{fr.get('value')}을 씀 — 실제 μ와 다르면 테이블·압축 E가 편향됨(아는 μ는 입력)",
                 test_key=tc.key)
        w["context"] = {"mu": fr.get("value"), "material_class": fr.get("material_class"),
                        "class_source": fr.get("class_source"), "family": tc.friction_family}
        out.append(w)
    return out


def _test_conv(t: Any) -> Any:
    r = t.first_ok
    return r.conv if r is not None else None


def friction_corrected_warnings(prep: Prepared, cfg: Any) -> list[dict[str, Any]]:
    """`ELASTIC_FRICTION_CORRECTED`(testspec.md §8.9.4): 압축 직접 산정에 β > `friction_warn_beta`를 적용한 시험마다 — 카드 E를
    만든 β·μ(K1 2회차면 μ̂). context {beta, mu, mu_source, nu, aspect_ratio, in_range}."""
    from .context import cfg_get

    es = prep.elastic
    lim = float(cfg_get(cfg, "engine.elastic_direct.friction_warn_beta", 0.005))
    out = []
    for t in es.tests.values():
        conv = _test_conv(t)
        beta = (conv.corrections or {}).get("friction_beta") if conv is not None else None
        if beta is None or not float(beta) > lim:
            continue
        w = warn(E.ELASTIC_FRICTION_CORRECTED, f"압축 직접 산정에 압판 마찰 보정 β = {float(beta):.4g} 적용(E가 겉보기보다 낮아짐)",
                 test_key=t.test_key)
        w["context"] = {"beta": float(beta), "mu": (conv.corrections or {}).get("mu_used"), "mu_source": t.mu_source,
                        "nu": t.first_ok.nu, "aspect_ratio": t.aspect_ratio, "in_range": bool(conv.in_range)}
        out.append(w)
    return out


def identified_approx_warning(test_key: str, mu_identified: float, mu_initial: float | None, path: str | None,
                              update_status: str) -> dict[str, Any]:
    """`ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 한 건(result.md §4.10) — `mu_in_range` = μ̂ ≤ 0.2(testspec.md §8.9.4)."""
    w = warn(E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE,
             "μ 식별 압축을 다른 종류 시험과 결합한 압축 E — 탄성 마찰이 있는 모델에서 이 경로의 압축 카드 E는 μ 전 구간에서 압축 "
             "기준을 만족하지 못함(측정 기록). μ를 알면 입력(μ 고정)을 권함", test_key=test_key)
    w["context"] = {"mu_identified": float(mu_identified), "mu_initial": (float(mu_initial) if mu_initial is not None else None),
                    "mu_in_range": bool(float(mu_identified) <= MU_IN_RANGE_MAX), "path": path,
                    "update_status": update_status}
    return w


def friction_identified_warnings(prep: Prepared, theta: Mapping[str, float], results: Sequence[Any]) -> list[dict[str, Any]]:
    """testspec.md §8.9.9 「정확도 경고」: 압축 E를 순위 2로 정했고(`friction_update` ≠ null) 운동학 `end_friction = true`
    (상태 ≠ `no_friction_correction`)이면 plastic 뒤 μ가 식별 변수로 남은 압축 시험마다(`share_with` 포함, 체크 고정 제외) 1건."""
    es = prep.elastic
    fu = es.friction_update
    if fu is None or fu.get("status") == "no_friction_correction":
        return []
    out = []
    path = used_source(prep, "compressive", results)
    for t in es.tests.values():
        if t.kind != "compressive" or t.mu_class != "identified" or t.mu_param is None:
            continue
        if t.mu_param in prep.fixed_test_params or t.mu_param not in theta:
            continue
        out.append(identified_approx_warning(t.test_key, float(theta[t.mu_param]), t.mu0, path, str(fu["status"])))
    return out


def _direct_record(prep: Prepared, kind: str) -> dict[str, Any] | None:
    """result.md §4.14 `moduli.<k>.direct`(직접 산정을 계산했을 때만)."""
    es = prep.elastic
    if es is None or not es.computed or kind not in es.combined:
        return None
    c = es.combined[kind]
    per_test = []
    rule = None
    kin = es.kinematics
    kin_d = ({"lateral": kin.lateral, "end_friction": bool(kin.end_friction), "beam_shear": bool(kin.beam_shear)}
             if kin is not None else None)
    for t in es.tests.values():
        if t.kind != kind:
            continue
        rule = rule or t.window_rule
        te = c.per_test.get(t.test_key)
        ok = [r for r in t.runs if r.est.ok]
        r0 = t.first_ok
        conv = r0.conv if r0 is not None else None
        cor = dict(conv.corrections or {}) if conv is not None else {}
        mu_used = cor.get("mu_used")
        per_test.append({
            "test_key": t.test_key, "E": (te.E if te is not None else None),
            "E_app": (float(np.mean([r.est.E_app for r in ok])) if ok else None),
            "se_rel": (te.se / te.E if te is not None and te.E else None),
            "conversion": {"kind": (conv.kind if conv is not None else None), "nu": (r0.nu if r0 is not None else None),
                           "nu_source": (r0.nu_source if r0 is not None else None), "nu_k": cor.get("nu_k"),
                           "nu_declared": next((r.nu_declared for r in t.runs if r.nu_declared is not None), None)},
            "corrections": {"factor": (float(conv.factor) if conv is not None else None),
                            "friction_beta": cor.get("friction_beta"), "mu_used": mu_used,
                            "mu_source": (t.mu_source if mu_used is not None else None),
                            "shear_factor": cor.get("shear_factor"), "kinematics": kin_d,
                            "in_range": (bool(conv.in_range) if conv is not None else None)},
            "runs": [{"run_id": r.run_id, "E": (r.est.E if r.est.ok else None), "E_app": (r.est.E_app if r.est.fit else None),
                      "se_rel": r.est.se_rel, "points": r.est.points, "halves_ratio": r.est.halves_ratio,
                      "window": r.est.window, "sigma_pl": r.est.sigma_pl, "status": r.est.status,
                      "fail_reason": r.est.fail_reason} for r in t.runs]})
    out = {"value": c.value, "window_rule": rule,
           "combine": {"rule": c.rule, "used": list(c.used),
                       "excluded": [{"test_key": x.test_key, "reason": x.reason, "E": x.E} for x in c.excluded]},
           "per_test": per_test}
    if kind == "compressive":
        out["friction_update"] = es.friction_update if es.direct else None
    return out


def _joint_record(prep: Prepared, kind: str, theta: Mapping[str, float], results: Sequence[Any]) -> dict[str, Any]:
    """result.md §4.14 `moduli.<k>.joint` — 사유 우선순위 external_E → elastic_only → mu_input_compression →
    disabled_by_stage_setting → friction_identified → config_on | config_off."""
    from .context import cfg_get

    es = prep.elastic
    cfg = getattr(prep, "_cfg", None)
    jr = next((r for r in results if r.stage == "joint"), None)
    if es.external is not None:
        why = "external_E"
    elif not prep.has_plastic:
        why = "elastic_only"
    elif kind == "compressive" and es.rank == 1:
        why = "mu_input_compression"
    elif cfg is not None and not bool(cfg_get(cfg, "engine.stages.joint.enabled")):
        why = "disabled_by_stage_setting"
    elif es.joint_kinds.get(kind) == "friction_identified":
        why = "friction_identified"
    else:
        on = cfg is not None and str(cfg_get(cfg, "engine.elastic_direct.joint", "off") or "off") == "on"
        why = "config_on" if on else "config_off"
    enabled = kind in es.joint_kinds and jr is not None and es.external is None
    b = es.joint_bounds.get(kind) if enabled else None
    Ef = es.E_for(kind, theta) if enabled else None
    Ed = es.E_by_kind.get(kind)
    return {"enabled": bool(enabled), "reason": why, "bound": (list(b) if b is not None else None), "E_final": Ef,
            "rel_change": (Ef / Ed - 1.0 if (Ef is not None and Ed) else None)}


def _matnexus_record(prep: Prepared, kind: str) -> dict[str, Any] | None:
    """result.md §4.14 `moduli.<k>.matnexus_adopted` — 그 종류 시험 run의 `specimen_meta.matnexus_elastic`(N-E 조회 기록).
    조회 기록이 있는 run이 하나도 없으면 null. 다른 값과 비교·경고하지 않는다(F2)."""
    es = prep.elastic
    keys = ("status", "result_id", "value", "method", "strain_from", "strain_to", "points", "r2", "stale", "strain_source",
            "eligible", "ineligible_reason")
    runs, any_meta = [], False
    for tc in prep.tests:
        if es.test_kind.get(tc.key) != kind:
            continue
        for rc in tc.runs:
            me = (getattr(rc.run, "specimen_meta", None) or {}).get("matnexus_elastic")
            if isinstance(me, Mapping):
                any_meta = True
                runs.append({"run_id": rc.run.run_id, **{k: me.get(k) for k in keys}})
            else:
                runs.append({"run_id": rc.run.run_id, **{k: None for k in keys}, "status": "not_matnexus"})
    if not any_meta:
        return None
    vals = [float(r["value"]) for r in runs if isinstance(r.get("value"), (int, float))]
    return {"value": (float(np.mean(vals)) if vals else None), "runs": runs}


def elastic_metadata(prep: Prepared, theta: Mapping[str, float], results: Sequence[Any]) -> dict[str, Any] | None:
    """result.md §4.14 `metadata.elastic`. 모드 A면 항상(femu여도), 모드 B는 고정 모양."""
    es = prep.elastic
    if es is None:
        return None
    if str(prep.spec.materials.mode).upper() != "A":
        return {"method": "femu", "not_applicable": {"reason": "mode_b", "test_key": None}, "moduli": {}}
    E_final = kind_E_final(prep, theta)
    sc = next((x for x in prep.slots if x.name == es.slot), None)
    fixed_E = (sc.fixed_values.get("E") if sc is not None else None)
    moduli: dict[str, Any] = {}
    for k in es.kinds:
        moduli[k] = {"test_keys": [t for t in (tc.key for tc in prep.tests) if es.test_kind.get(t) == k],
                     "used_source": used_source(prep, k, results), "value_final": E_final.get(k),
                     "direct": _direct_record(prep, k),
                     "joint": (_joint_record(prep, k, theta, results) if es.method == "direct" else None),
                     "matnexus_adopted": _matnexus_record(prep, k),
                     "user": ({"value": float(fixed_E)} if fixed_E is not None else None),
                     "fe": ({"value": E_final.get(k)} if (es.method == "femu" and es.external is None) else None)}
    return {"method": es.method, "method_requested": es.method_requested, "not_applicable": es.not_applicable,
            "fallback": es.fallback, "slot": es.slot, "primary_kind": es.primary_kind, "moduli": moduli}


def _regularization(sc: SlotCtx, local: Mapping[str, float] | None) -> dict[str, Any] | None:
    """result.md §2 (1.2) 슬롯 regularization: {kind, weight, J_reg} — 정칙화 없는 모델·식별 안 하는 슬롯은 null."""
    fn = getattr(sc.model, "regularization_residuals", None)
    if not sc.identify or fn is None or local is None:
        return None
    w = float(getattr(sc.model, "smoothing_weight", 0.0))
    if w <= 0:
        return None
    rr = np.asarray(fn(local), dtype=float)
    return {"kind": "adjacent_slope", "weight": w, "J_reg": float(np.dot(rr, rr))}


def _dedupe(ws: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for w in ws:
        key = json.dumps(clean(w), sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(w)
    return out


def _test_summary(tc: TestCtx, tparams: Mapping[str, float], tol_b: float, prep: Prepared | None = None,
                  cfg: Any = None) -> dict[str, Any]:
    cc0 = tc.cases[0] if tc.cases else None
    ats = [at for rc in tc.runs for at in rc.aligned.values() if at.ok]
    idp = {}
    fixed_t = prep.fixed_test_params if prep is not None else {}
    for p in tc.space.params:
        local = p.name[len(f"_test.{tc.key}."):]
        if local in tparams and p.name not in fixed_t:  # 체크로 고정된 μ는 식별 변수가 아니다
            idp[local] = _param_result(p, tparams[local], tol_b)
    g = cc0.geometry if cc0 is not None else None
    geom = {"kind": (tc.kind if tc.geometry_raw.get("kind") in (None, "auto") else tc.geometry_raw.get("kind")),
            "dimensions": dict(g.dimensions) if g else {},
            **({"layers": [{"region": r, "thickness": t} for r, t in g.layers]} if g and g.layers else {}),
            **({"stack_axis": g.stack_axis} if g and g.kind == "layered_box" else {})}
    if tc.kind_requested is not None and tc.kind_requested != geom["kind"]:
        geom["kind_requested"] = tc.kind_requested
    xfin = {rc.run.run_id: rc.x_final for rc in tc.runs
            if any(r.kind == "scalar" and r.response_key not in rc.scalar_excluded
                   and r.response_key in (rc.data.scalars or {}) for r in tc.responses)}
    cuts = [a.cut_by for a in ats if a.cut_by]
    out = {
        "test_key": tc.key, "test_type": tc.spec_name, "recipe_ref": tc.test.recipe.recipe_ref,
        "recipe_params": dict(cc0.params_si) if cc0 else {},
        "geometry": geom,
        "displacement_channel": tc.x_quantity,
        "runs": [{"run_id": rc.run.run_id, "specimen_id": rc.run.specimen_id, "case_id": rc.case_id,
                  "source_sha256": rc.run.source_sha256, "conditions": dict(rc.run.conditions),
                  **_run_source(rc)} for rc in tc.runs],
        "cases": [{"case_id": c.case_id, "run_ids": c.run_ids,
                   "element_count": (c.mesh.element_count if c.mesh else None),
                   "symmetry": (c.mesh.symmetry if c.mesh else None),
                   "output_steps": c.output_steps} for c in tc.cases],
        "window": {"axis": tc.x_quantity, "x_min": min((a.X_l for a in ats), default=None),
                   "x_max": max((a.X_u for a in ats), default=None),
                   "x_elastic_end": (float(np.mean([a.x_e for a in ats])) if ats else None),
                   "x_toe_fit_hi": (float(np.mean([a.x_toe_fit_hi for a in ats if a.x_toe_fit_hi is not None]))
                                    if any(a.x_toe_fit_hi is not None for a in ats) else None),
                   "x_toe_window_m": (float(np.mean([a.x_toe_window_m for a in ats if a.x_toe_window_m is not None]))
                                      if any(a.x_toe_window_m is not None for a in ats) else None),  # (1.6)
                   **_window_17(ats),
                   "x_final": (xfin or None),
                   "cut_by": (max(set(cuts), key=cuts.count) if cuts else None)},
        "identified_params": idp,
        "friction": _friction_summary(tc, tparams, prep),
        "scalars": {r.response_key: {"runs_with_value": sum(1 for rc in tc.runs if r.response_key in (rc.data.scalars or {})),
                                     "runs_total": len(tc.runs)} for r in tc.responses if r.kind == "scalar"},
        "sign_flipped": {rc.run.run_id: dict((rc.data.meta or {}).get("sign_flipped"))
                         for rc in tc.runs if (rc.data.meta or {}).get("sign_flipped") is not None},
        "dimension_sources": _dimension_sources(tc),
        "weight": tc.weight,
    }
    if cfg is not None:
        from .context import region_weights_applied

        out["region_weights_applied"] = region_weights_applied(tc, cfg)
    return out


def _window_17(ats: Sequence[Any]) -> dict[str, Any]:
    """(1.7, result.md §4.1) max_slope 탐색 영역 끝 x_srch(run 평균)·축소 횟수(run 최대), 잡음 백색성 비 R(run 평균, R 없는 run
    제외). max_slope가 아니면 앞 둘은 null, R이 하나도 없으면 null."""
    ms = [a for a in ats if getattr(a, "toe_method", None) == "max_slope"]
    xs = [float(a.x_toe_search_hi) for a in ms if a.x_toe_search_hi is not None]
    red = [int(a.toe_search_reductions) for a in ms if a.toe_search_reductions is not None]
    nr = [float(a.noise_ratio) for a in ats if a.noise_ratio is not None]
    return {"x_toe_search_hi": (float(np.mean(xs)) if xs else None), "toe_search_reductions": (max(red) if red else None),
            "noise_ratio": (float(np.mean(nr)) if nr else None)}


def _run_source(rc: Any) -> dict[str, Any]:
    """(1.7, result.md §4.1) `runs[].curve_source`(original|downsampled|null)·`curve_fetch`(source|curve, inline은 null)."""
    meta = dict(getattr(rc.run, "specimen_meta", None) or {})
    return {"curve_source": meta.get("curve_source"), "curve_fetch": meta.get("curve_fetch")}


def _curve_source_warnings(prep: Prepared) -> list[dict[str, Any]]:
    """(1.7, result.md §4.10) RunRecord.specimen_meta → 결과 경고. `source_fallback`이 있으면 `SOURCE_FETCH_FALLBACK`
    (context = 그 객체 그대로, test_key·run_id 최상위), `curve_source = downsampled`면 `CURVE_DOWNSAMPLED_INPUT`."""
    out: list[dict[str, Any]] = []
    for tc in prep.tests:
        for rc in tc.runs:
            meta = dict(getattr(rc.run, "specimen_meta", None) or {})
            fb = meta.get("source_fallback")
            if fb:
                ctx = {k: v for k, v in dict(fb).items() if k not in ("test_key", "run_id", "slot", "param")}
                w = warn(E.SOURCE_FETCH_FALLBACK, f"MatNexus 원본 곡선을 쓰지 못해 /curve 축약 곡선으로 대체함 "
                                                  f"(사유 {ctx.get('reason')}, {ctx.get('cause')})",
                         test_key=tc.key, run_id=rc.run.run_id)
                w["context"] = ctx
                out.append(w)
            if meta.get("curve_source") == "downsampled":
                w = warn(E.CURVE_DOWNSAMPLED_INPUT, "입력 곡선이 축약·재표본된 곡선(curve_source = downsampled) — 장비 원본 "
                                                    "곡선 제출 권고", test_key=tc.key, run_id=rc.run.run_id)
                out.append(w)  # 정의된 context 키 없음(result.md §4.10) — E3 응답 경고와 같은 형식
    return out


DEGRADED_KEYS = ("frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials")


def degraded_warnings(results: Sequence[Any]) -> list[dict[str, Any]]:
    """(1.7, testspec.md §8.8) 최적화기 정지로 끝난 단계(converged 또는 예산·정체와 겹친 정지)의 `optimizer_stats.degraded`가
    참이면 `OPTIMIZER_STOP_DEGRADED`(context {stage, reason_detail, frozen_columns, frozen_stalls, scalar_fallbacks,
    rejected_trials}). plastic 2구간은 단계 값(2구간 최적화기)으로 판정."""
    out: list[dict[str, Any]] = []
    for r in results:
        stats = dict(getattr(r, "optimizer_stats", None) or {})
        if not (getattr(r, "opt_stopped", False) and stats.get("degraded") is True):
            continue
        detail = getattr(r, "reason_detail", "") or r.reason
        w = warn(E.OPTIMIZER_STOP_DEGRADED, f"{r.stage}: 최적화기가 오염된 평가 때문에 일부 변수를 움직이지 못한 채 정지"
                                             f"(reason_detail={detail}) — 진짜 정류점이 아닐 수 있음")
        w["context"] = {"stage": r.stage, "reason_detail": detail, **{k: stats.get(k) for k in DEGRADED_KEYS}}
        out.append(w)
    return out


def _dimension_sources(tc: TestCtx) -> dict[str, dict[str, str]]:
    """result.md §4.1 dimension_sources: RunRecord.specimen_meta.dimension_sources(Backend) + 요청 값은 request."""
    out: dict[str, dict[str, str]] = {}
    for rc in tc.runs:
        fn = getattr(tc.spec, "dimension_sources", None)
        if fn is not None:
            try:
                d = dict(fn(tc.kind, rc.run, tc.geometry_raw))
            except Exception:
                d = {}
        else:
            src = dict((getattr(rc.run, "specimen_meta", None) or {}).get("dimension_sources") or {})
            d = {k: str(v) for k, v in src.items()}
        if d:
            out[rc.run.run_id] = d
    return out


def _friction_summary(tc: TestCtx, tparams: Mapping[str, float], prep: Prepared | None) -> dict[str, Any] | None:
    """result.md §4.1 friction: μ를 쓰는 시험만(굽힘은 null)."""
    if not tc.is_compression:
        return None
    check = (prep.friction_checks.get(tc.key) if prep is not None else None)
    fr = dict(tc.friction or {})
    # (1.8) result.md §4.1: material_class·class_source는 μ를 쓰는 시험에 항상(권장값이 아니면 null), family는 유도했을 때만
    cls = {"material_class": fr.get("material_class"), "class_source": fr.get("class_source")}
    if tc.friction_family is not None:
        cls["family"] = tc.friction_family
    if tc.share_from is not None:
        lead = f"_test.{tc.share_from}.mu"
        v = None
        if prep is not None:
            v = prep.fixed_test_params.get(lead, getattr(prep, "_theta", {}).get(lead))
        return {"mode": "shared", "value": v, "source": "shared", "share_with": tc.share_from,
                "check": (prep.friction_checks.get(tc.share_from) if prep is not None else None), **cls}
    if "mu" in tparams and f"_test.{tc.key}.mu" not in (prep.fixed_test_params if prep is not None else {}):
        return {"mode": "identify", "value": float(tparams["mu"]), "source": "identified", "share_with": None,
                "check": check, **cls}
    mname = f"_test.{tc.key}.mu"
    if prep is not None and mname in prep.fixed_test_params:
        src = "fixed_insensitive" if (check or {}).get("decision") == "fixed_insensitive" else "fixed_elastic_only"
        return {"mode": "fixed", "value": float(prep.fixed_test_params[mname]), "source": src, "share_with": None,
                "check": check, **cls}
    v = tc.cases[0].params_si.get("fric") if tc.cases else fr.get("value")
    src = str(fr.get("source") or "fixed_request")  # (1.8) fixed_request | recommended_<c>(testspec.md §13.5)
    return {"mode": "fixed", "value": (float(v) if v is not None else None), "source": src,
            "share_with": None, "check": None, **cls}


def _compliance(tc: TestCtx, tparams: Mapping[str, float]) -> dict[str, Any]:
    ci = dict(tc.compliance_info)
    if tc.compliance_identify and "compliance" in tparams:
        ci["value_m_per_n"] = float(tparams["compliance"])
    return ci


def _assumptions(prep: Prepared, cards: Mapping[str, NeutralMaterial]) -> list[dict[str, str]]:
    codes = ["J2_ISOTROPIC_HARDENING", "RATE_INDEPENDENT", "TEMPERATURE_INDEPENDENT", "POISSON_RATIO_INPUT", "NO_DAMAGE"]
    if str(prep.spec.materials.mode).upper() == "A":
        codes.append("ISOTROPIC_EQUIVALENT")
    if any(tc.manifest.get("kind", "parametric") == "parametric" for tc in prep.tests):
        codes.append("RIGID_JIG")
    if any(tc.compliance_info.get("applied") for tc in prep.tests):
        codes.append("COMPLIANCE_FROM_RECIPE")
    if all(c.table is None for c in cards.values()):
        codes.append("ELASTIC_ONLY")
    comp = [tc for tc in prep.tests if tc.is_compression]
    names = set(prep.space.names())
    mu_ident = [tc for tc in comp if f"_test.{tc.key}.mu" in names and f"_test.{tc.key}.mu" not in prep.fixed_test_params]
    shared_ident = [tc for tc in comp if tc.share_from is not None and any(m.key == tc.share_from for m in mu_ident)]
    fixed_fric = [tc for tc in prep.tests if "fric" in (tc.cases[0].params_si if tc.cases else {})
                  and tc not in mu_ident and tc not in shared_ident]
    if fixed_fric:
        codes.append("FRICTION_FIXED")
    if comp:  # (1.4)
        codes.append("FRICTION_COULOMB")
        if mu_ident:
            codes.append("FRICTION_IDENTIFIED")
        meshes = [cc.mesh for tc in comp for cc in tc.cases if cc.mesh is not None]
        if any(getattr(m, "model_dimension", "3d") == "axisym" or m.symmetry == "axisym" for m in meshes):
            codes.append("AXISYMMETRIC_MODEL")
        if any(m.symmetry == "eighth" for m in meshes):
            codes.append("SYMMETRY_EIGHTH")
        if any(r.kind == "scalar" for tc in comp for r in tc.responses):
            codes.append("BARREL_AFTER_UNLOAD")
    return [{"code": c, "text": ASSUMPTION_TEXT[c]} for c in codes]


def _residuals(results: list, rec: EvalRecord) -> dict[str, Any]:
    per_run: dict[str, dict[str, Any]] = {}
    for m in rec.per_run:
        cur = per_run.setdefault(m["run_id"], {"run_id": m["run_id"], "test_key": m["test_key"], "_J": [], "rmse_N": None,
                                               "max_abs_err_N": None, "nrmse": None, "shortfall": 0.0})
        cur["_J"].append(m["J"])
        if cur["rmse_N"] is None:
            cur.update({"rmse_N": m["rmse_N"], "max_abs_err_N": m["max_abs_err_N"], "nrmse": m["nrmse"]})
        cur["shortfall"] = max(cur["shortfall"], m["shortfall"])
    pr = []
    for v in per_run.values():
        v["J"] = float(np.mean(v.pop("_J")))
        pr.append(v)
    return {"J": float(rec.J),
            "J_stage": {r.stage: (float(r.best.J) if r.best is not None else None) for r in results},
            "per_test": rec.per_test, "per_scalar": list(rec.per_scalar), "per_run": pr}


def _uncertainty(prep: Prepared, theta: Mapping[str, float], rec: EvalRecord) -> dict[str, Any]:
    n_runs = sum(len(tc.runs) for tc in prep.tests)
    ident = [sc for sc in prep.slots if sc.identify]
    mode_b = str(prep.spec.materials.mode).upper() == "B" or len(ident) != 1
    out: dict[str, Any] = {"method": "per_specimen_scaling" if n_runs > 1 else "none", "per_run": [], "statistics": {},
                           "notes": []}
    if mode_b:
        out["notes"].append("MODE_B_SCALING_NA")
    if any(w.get("code") == E.COMPRESSION_E_UNRELIABLE for w in prep.warnings):  # (1.4) testspec.md §8.5
        out["notes"].append(E.COMPRESSION_E_UNRELIABLE)
    sc = ident[0] if ident else None
    Ekey = f"{sc.name}.E" if sc else None
    Estar = None
    if sc is not None:
        Estar = theta.get(Ekey, sc.fixed_values.get("E"))
    es = prep.elastic
    per_kind = es is not None and es.active and sc is not None and sc.name == es.slot
    kvals: dict[str, list[float]] = {}
    vals = []
    for tc in prep.tests:
        if per_kind:  # (1.8) result.md §4.4 — E* = run 시험 종류의 최종 E, statistics 키 = 종류별 θ 이름
            Estar = es.E_for(tc.modulus_kind, theta)
        for rc in tc.runs:
            E_s = None
            Jr = [m["J"] for m in rec.per_run if m["run_id"] == rc.run.run_id]
            if not mode_b and Estar is not None:
                for rk, at in rc.aligned.items():
                    pair = rec.pairs.get((rc.run.run_id, rk))
                    if pair is not None and at.k0 and pair.k0_sim:
                        E_s = float(Estar) * float(at.k0) / float(pair.k0_sim)
                        break
            if E_s is not None:
                vals.append(E_s)
                if per_kind:
                    kvals.setdefault(es.theta_names[tc.modulus_kind], []).append(E_s)
            out["per_run"].append({"run_id": rc.run.run_id, "specimen_id": rc.run.specimen_id,
                                   "J": (float(np.mean(Jr)) if Jr else None), "E_scaled": E_s, "sigma_y_scaled": None})
    groups = kvals if per_kind else ({Ekey: vals} if Ekey is not None else {})
    for key, vv in groups.items():
        if len(vv) >= 2:
            m = float(np.mean(vv))
            sd = float(np.std(vv, ddof=1))
            out["statistics"][key] = {"mean": m, "stdev": sd, "cv": (sd / m if m else None), "n": len(vv)}
    return out


def _equivalence(prep: Prepared) -> dict[str, Any]:
    confs = []
    for tc in prep.tests:
        cc = tc.cases[0] if tc.cases else None
        regions = []
        if cc is not None and cc.mesh is not None:
            pid2slot = {int(m["part_id"]): m["slot"] for m in tc.manifest.get("material_slots") or []}
            for rname, info in sorted(cc.mesh.regions.items()):
                pid = int(info.get("part_id", 0))
                regions.append({"region": rname, "slot": pid2slot.get(pid), "part_id": pid,
                                "volume_m3": float(info.get("volume_m3", 0.0))})
        g = tc.geometry_raw
        if tc.is_compression:  # (1.4) result.md §4.7 압축 구성 원소
            dims = dict(cc.geometry.dimensions) if cc is not None else {}
            mesh = cc.mesh if cc is not None else None
            confs.append({"test_key": tc.key, "geometry_kind": tc.kind,
                          "stack_axis": (g.get("stack_axis", "z") if tc.kind == "layered_box" else None),
                          "regions": regions,
                          "model": ("axisym" if (mesh is not None and (getattr(mesh, "model_dimension", "3d") == "axisym"
                                                                       or mesh.symmetry == "axisym")) else "3d"),
                          "symmetry": (mesh.symmetry if mesh is not None else None),
                          "height_m": dims.get("height"), "aspect_ratio": _aspect(tc.kind, dims),
                          "span_m": None, "orientation": "load_along_height"})
            continue
        confs.append({"test_key": tc.key, "geometry_kind": g.get("kind"),
                      "stack_axis": (g.get("stack_axis", "z") if g.get("kind") == "layered_box" else None),
                      "regions": regions, "span_m": (cc.params_si.get("span") if cc else None),
                      "orientation": "load_along_thickness"})
    lm = [getattr(tc.spec, "load_mode", None) for tc in prep.tests]
    return {"mode": str(prep.spec.materials.mode), "load_mode": lm[0] if len(set(lm)) == 1 else lm,
            "configurations": confs, "note": "등가 물성은 하중 모드·형상에 의존한다"}


def _aspect(kind: str, dims: Mapping[str, float]) -> float | None:
    h = dims.get("height")
    if not h:
        return None
    if kind == "cylinder" and dims.get("diameter"):
        return float(h) / float(dims["diameter"])
    if kind == "frustum" and dims.get("bottom_diameter"):
        return float(h) / float(dims["bottom_diameter"])
    if dims.get("width") and dims.get("thickness"):
        return float(h) / min(float(dims["width"]), float(dims["thickness"]))
    return None


def _stage_phi(rec: Any) -> float | None:
    if rec is None:
        return None
    from .run import phi

    return float(phi(rec))


def _termination(results: list, elapsed: float, prep: Prepared | None = None) -> dict[str, Any]:
    per = {}
    for r in results:
        per[r.stage] = {"reason": r.reason, "evaluations": r.evaluations,
                        "best_eval_index": (r.best.eval_index if r.best is not None else None)}
        if r.stage == "joint":
            per[r.stage]["accepted"] = bool(r.accepted)
        # (1.7) result.md §4.8 단계 세부 필드
        per[r.stage].update({
            "reason_detail": (getattr(r, "reason_detail", "") or r.reason),
            "optimizer_stats": clean(dict(getattr(r, "optimizer_stats", None) or {})),
            "evaluations_failed": int(r.failed), "evaluations_penalized": int(getattr(r, "penalized", 0)),
            "evaluations_fallback": int(getattr(r, "fallback", 0)), "best_objective_sq": _stage_phi(r.best)})
        if getattr(r, "phases", None) is not None:
            per[r.stage]["phases"] = clean(list(r.phases))
        if r.stage == "joint":
            per[r.stage]["reserved_evaluations"] = getattr(r, "reserved_evaluations", None)
    by = {r.stage: r for r in results}
    final_stage = "elastic"
    if "plastic" in by and by["plastic"].best is not None:
        final_stage = "plastic"
    if "joint" in by and by["joint"].accepted:
        final_stage = "joint"
    main = [r for r in results if r.stage != "joint" or r.accepted]
    reason = (by[final_stage].reason if final_stage in by else (results[-1].reason if results else "converged"))
    e_by_stage = []
    es = prep.elastic if prep is not None else None
    if es is not None and es.active:  # (1.8) result.md §4.8 — 모듈러스 종류마다(kind), elastic = plastic = E_d,k
        for k in es.kinds:
            name = es.theta_names[k]
            e1 = float(es.E_by_kind[k])
            jr = by.get("joint")
            e3 = (float(jr.best.theta[name]) if (jr is not None and jr.best is not None and name in jr.best.theta)
                  else None)
            e_by_stage.append({"slot": es.slot, "kind": k, "elastic": e1, "plastic": e1 if "plastic" in by else None,
                               "joint": e3, "rel_change_joint": ((e3 - e1) / e1 if e3 is not None else None)})
    elif prep is not None:
        for sc in prep.slots:
            key = f"{sc.name}.E"
            def _e(st: str):
                r = by.get(st)
                return float(r.best.theta[key]) if (r is not None and r.best is not None and key in r.best.theta) else None
            e1 = _e("elastic")
            if e1 is None:
                continue
            e3 = _e("joint") if ("joint" in by) else None
            e_by_stage.append({"slot": sc.name, "elastic": e1, "plastic": (_e("plastic") or e1) if "plastic" in by else None,
                               "joint": e3, "rel_change_joint": ((e3 - e1) / e1 if e3 is not None else None),
                               "kind": None})  # (1.8) 1.7·femu 는 kind = null
    n_fc = int(prep.friction_check_evals) if prep is not None else 0
    if prep is not None and prep.friction_checks:  # (1.4) result.md §4.8
        per["friction_check"] = {"evaluations": n_fc, "tests": sorted(prep.friction_checks)}
    if es is not None and es.method == "direct":  # (1.8) result.md §4.8 per_stage.elastic_direct (예산 평가 0)
        per["elastic_direct"] = {"evaluations": 0, "record_eval_index": es.record_eval_index, "method": "direct",
                                 "tests": [tc.key for tc in prep.tests]}
    return {"reason": reason, "evaluations": int(sum(r.evaluations for r in results)) + n_fc,
            "evaluations_failed": int(sum(r.failed for r in results)), "wall_time_s": float(elapsed), "per_stage": per,
            "final_stage": final_stage, "e_by_stage": e_by_stage,
            "budget_recommended": (prep.budget_recommended if prep is not None else None)}


def _rate(prep: Prepared, warnings: list[dict[str, Any]]) -> dict[str, Any]:
    per_run, per_test, allv = [], [], []
    for tc in prep.tests:
        vals = []
        for rc in tc.runs:
            cc = next((c for c in tc.cases if c.case_id == rc.case_id), None)
            dims = dict(rc.dims)
            gs = cc.geometry if cc is not None else None
            if gs is not None and "thickness" not in gs.dimensions and cc.mesh is not None:
                from dataclasses import replace as _r
                gs = _r(gs, dimensions={**dict(gs.dimensions), "load_height": cc.mesh.top_z_at_load_m - cc.mesh.bottom_z_m})
            if gs is None:
                from matobserver.core.types import GeometrySpec
                gs = GeometrySpec(kind=str(tc.geometry_raw.get("kind", "box")), dimensions=dims)
            info = tc.spec.reference_strain_rate(rc.data, gs, rc.params_si)
            per_run.append({"run_id": rc.run.run_id, "value": info.value_1_s, "velocity_source": info.velocity_source,
                            "formula": info.formula, "inputs": dict(info.inputs)})
            if info.value_1_s is None:
                warnings.append(warn(E.REFERENCE_RATE_UNKNOWN, "기준 변형률속도 계산 불가(test_speed·time 채널 없음)",
                                     test_key=tc.key, run_id=rc.run.run_id))
            else:
                vals.append(float(info.value_1_s))
                allv.append(float(info.value_1_s))
        if vals:
            per_test.append({"test_key": tc.key, "median": float(np.median(vals)), "min": float(np.min(vals)),
                             "max": float(np.max(vals))})
        else:
            per_test.append({"test_key": tc.key, "median": None, "min": None, "max": None})
    meds = [p["median"] for p in per_test if p["median"]]
    if len(meds) >= 2:  # (1.4) testspec.md §8.5
        thr = float(_cfgv(prep, "engine.multi_test.rate_ratio_warn", 10.0))
        if max(meds) / min(meds) > thr:
            warnings.append(warn(E.REFERENCE_RATE_SPREAD,
                                 f"시험별 기준 변형률속도 비 {max(meds) / min(meds):.3g} > {thr}: 속도 무관 가정 위배 가능"))
    temps = []
    for tc in prep.tests:
        tv = [float(rc.run.conditions["temperature"]) for rc in tc.runs
              if isinstance(rc.run.conditions.get("temperature"), (int, float))]
        if tv:
            temps.append(float(np.median(tv)))
    if len(temps) >= 2:
        tol = float(_cfgv(prep, "engine.multi_test.temperature_tol_k", 5.0))
        if max(temps) - min(temps) > tol:
            warnings.append(warn(E.TEST_CONDITION_MISMATCH, f"시험 간 온도 중앙값 차 {max(temps) - min(temps):.3g} K > {tol} K"))
    msg = ("속도 의존을 식별하지 않았다. 기준 변형률속도보다 크게 빠른 동적(낙하·충격) 해석에 쓰면 응력을 과소평가할 수 있다")
    warnings.append(warn(E.RATE_DEPENDENCE_NOT_IDENTIFIED, msg))
    return {"reference_strain_rate_1_s": {"per_run": per_run, "per_test": per_test,
                                          "overall_range": ([min(allv), max(allv)] if allv else None)},
            "rate_dependence_identified": False, "rate_model": None, "rate_coefficients": None,
            "identified_rate_range_1_s": None,
            "advisory": {"code": E.RATE_DEPENDENCE_NOT_IDENTIFIED, "message": msg}}


def _cfgv(prep: Prepared, key: str, default: Any) -> Any:
    cfg = getattr(prep, "_cfg", None)
    from .context import cfg_get

    return cfg_get(cfg, key, default) if cfg is not None else default


def config_hash(cfg: Any) -> str:
    """traceability.config_hash — 설정 키 중 `core.config.in_config_hash`인 것(result.md §4.11)."""
    sub = {k: cfg.get(k) for k in sorted(cfg.keys()) if in_config_hash(k)}
    return sha256_json(sub)


def _traceability(prep: Prepared, ev: Evaluator, results: list, services: Any) -> dict[str, Any]:
    cfg, reg = services.config, services.registry
    spec = prep.spec
    run_hashes = {rc.run.run_id: rc.run.fetched_hash for tc in prep.tests for rc in tc.runs}
    recipes = []
    for tc in prep.tests:
        r = {"recipe_ref": tc.test.recipe.recipe_ref, "content_hash": tc.test.recipe.content_hash}
        if r not in recipes:
            recipes.append(r)
    stp = []
    for tc in prep.tests:
        for cc in tc.cases:
            p = cc.geometry.stp_path
            if p is not None and Path(p).is_file():
                stp.append(sha256_digest(Path(p).read_bytes()))
    ch = config_hash(cfg)
    resolved = sha256_json({sc.name: clean(sc.model.resolved_options() if hasattr(sc.model, "resolved_options")
                                           else sc.options) for sc in prep.slots})
    parts = [spec.request_hash, resolved] + [run_hashes[k] for k in sorted(run_hashes)] + sorted(r["content_hash"] for r in recipes) \
        + sorted(stp) + [ch]
    input_hash = sha256_digest("\n".join(str(p) for p in parts).encode("utf-8"))
    sname = ev.solver_name
    plugins: dict[str, dict[str, str]] = {"optimizer": {}, "material_model": {}, "geometry_mesher": {}, "test_spec": {},
                                          "solver": {sname: ev.solver_entry.version}}
    for r in results:
        if r.optimizer[0]:
            plugins["optimizer"][r.optimizer[0]] = r.optimizer[1]
    for sc in prep.slots:
        plugins["material_model"][sc.model_name] = sc.model_version
    for tc in prep.tests:
        plugins["test_spec"][tc.spec_name] = tc.spec_version
        kinds = {str(tc.geometry_raw.get("kind", "box"))}
        jig = tc.manifest.get("jig")
        if tc.manifest.get("kind", "parametric") == "parametric" and jig:
            kinds.add(str(jig["generator"]))
        for k in kinds:
            try:
                plugins["geometry_mesher"][k] = reg.entry("geometry_mesher", k).version
            except Exception:
                pass
    sv = ev.solver_versions[-1] if ev.solver_versions else ev.adapter.solver_version()

    def opt(key: str) -> Any:
        k = f"solver.{sname}.{key}"
        return cfg.get(k) if k in cfg else None

    return {
        "input_hash": input_hash,
        "request_hash": spec.request_hash,
        "run_data_hashes": run_hashes,
        "recipes": recipes,
        "solver": {"name": sname, "adapter_version": ev.solver_entry.version, "solver_version": sv,
                   "precision": opt("precision"), "parallel": opt("mode"), "ncpu": opt("ncpu")},
        "plugins": plugins,
        "matobserver_version": getattr(matobserver, "__version__", "0.1.0"),
        "config_hash": ch,
        "seed": int(spec.seed),
        "matnexus": {"source_sha256": {rc.run.run_id: rc.run.source_sha256 for tc in prep.tests for rc in tc.runs},
                     "curve_max_points": cfg.get("matnexus.curve_max_points"),
                     # (1.8) result.md §4.11 — run별 MatNexus 채택 처리 결과 id(채택 없음·조회 안 함은 키 없음)
                     "elastic_results": _elastic_results(prep)},
    }


def _elastic_results(prep: Prepared) -> dict[str, str]:
    out: dict[str, str] = {}
    for tc in prep.tests:
        for rc in tc.runs:
            me = (getattr(rc.run, "specimen_meta", None) or {}).get("matnexus_elastic")
            if isinstance(me, Mapping) and me.get("result_id") is not None:
                out[rc.run.run_id] = str(me["result_id"])
    return out


def _explicit_check(prep: Prepared, ev: Evaluator, services: Any, rec: EvalRecord, cards: Mapping[str, NeutralMaterial],
                    arts: Artifacts, warnings: list[dict[str, Any]], *,
                    kind_cards: Mapping[str, Sequence[tuple[dict[str, Any], NeutralMaterial]]] | None = None) -> dict[str, Any]:
    """(1.8) `kind_cards`: 종류별 카드 — 시험 케이스는 자기 모듈러스 종류 카드로 다시 푼다(plugins.md §3 R13)."""
    cfg = services.config
    # (1.1) 우선순위: CalibrationSpec.explicit_check → services.job_options["explicit_check"] → 설정 verify.explicit_check.*
    from .context import job_option

    req = dict(job_option(prep.spec, services, "explicit_check") or {})
    enabled = bool(req.get("enabled", cfg.get("verify.explicit_check.enabled")))
    if not enabled:
        return {"enabled": False}
    sec_default = dict(req.get("section") or {})
    elform = int(sec_default.get("elform", cfg.get("verify.explicit_check.elform")))
    hg = dict(sec_default.get("hourglass") or {})
    ihq = int(hg.get("ihq", cfg.get("verify.explicit_check.hourglass.ihq")))
    qm = float(hg.get("qm", cfg.get("verify.explicit_check.hourglass.qm")))
    v = float(req.get("loading_velocity") or cfg.get("verify.explicit_check.loading_velocity_m_s"))
    max_ke = float(req.get("max_ke_ratio") or cfg.get("verify.explicit_check.max_ke_ratio"))
    settings = {"elform": elform, "hourglass": {"ihq": ihq, "qm": qm}, "loading_velocity_m_s": v, "max_ke_ratio": max_ke,
                "max_region_error": float(cfg.get("verify.explicit_check.max_region_error")),
                "max_peak_rel_diff": float(cfg.get("verify.explicit_check.max_peak_rel_diff")), "mass_scaling": False}
    targets = req.get("tests")
    per_case = []
    xwarn: list[dict[str, Any]] = []
    tmo = cfg.get("verify.explicit_check.run_timeout_s") or ev.timeout
    for tc in prep.tests:
        if targets and tc.key not in targets:
            continue
        for cc in tc.cases:
            services.progress("explicit_check", case_id=cc.case_id)
            if cc.mesh is not None and (getattr(cc.mesh, "model_dimension", "3d") == "axisym" or cc.mesh.symmetry == "axisym"):
                res = {"test_key": tc.key, "case_id": cc.case_id, "status": "skipped", "run_state": None,
                       "ke_ie_ratio_max": None, "vs_implicit": None, "vs_experiment": None, "within_tolerance": None,
                       "artifact_ids": {}, "skip_reason": "axisymmetric_model"}  # (1.4) result.md §4.12
                per_case.append(res)
                xwarn.append(warn(E.EXPLICIT_CHECK_SKIPPED, f"{cc.case_id}: axisymmetric_model", test_key=tc.key))
                continue
            slot_sec = {}
            for sc in prep.slots:
                s = dict((req.get("slots") or {}).get(sc.name) or {})
                slot_sec[sc.name] = {"elform": int(s.get("elform", elform)),
                                     "hourglass": {"ihq": int((s.get("hourglass") or {}).get("ihq", ihq)),
                                                   "qm": float((s.get("hourglass") or {}).get("qm", qm))}}
            ep = engine_params_for(tc, cc, "explicit", cfg, velocity=v)
            ov = RunOverrides(section_by_slot=slot_sec, forbid_mass_scaling=True, engine_params_si=ep)
            imp = rec.cases[cc.case_id].extracted
            exp = [rc.data for rc in tc.runs if rc.case_id == cc.case_id]
            wd = Path(services.workdir("explicit_check", cc.case_id))
            sink: dict[str, Any] = {}
            cards_t = dict(cards)
            for sl, lst in (kind_cards or {}).items():
                cm = next((m for c, m in lst if c.get("kind") == tc.modulus_kind and c.get("kinds") == [tc.modulus_kind]),
                          None)
                if cm is not None:
                    cards_t[sl] = cm
            try:
                res = dict(XC.run(cc.sim_case, cards_t, imp, exp, ev.adapter, ov, wd, cfg, ncpu=ev.ncpu, timeout_s=float(tmo),
                                  cancel=services.cancel, user_window=tc.test.user_window, has_plastic=prep.has_plastic,
                                  sink=sink))
            except Exception as e:
                res = {"test_key": tc.key, "case_id": cc.case_id, "status": "failed", "run_state": "error",
                       "ke_ie_ratio_max": None, "vs_implicit": None, "vs_experiment": None, "within_tolerance": False,
                       "artifact_ids": {}, "skip_reason": None, "error": f"{type(e).__name__}: {e}"}
            ids = {}
            if res["status"] != "skipped":
                zp = arts.zip_dir(f"explicit_check_{cc.case_id}.zip", wd, exclude_suffixes=("d3plot",))
                if zp is not None:
                    ids["explicit_check"] = arts.add(zp, "explicit_check", test_key=tc.key)
                ids_c = _xc_curves(arts, tc, cc, rec, ev, sink.get("extracted"))
                if ids_c:
                    ids["explicit_check_curves"] = ids_c
            res["artifact_ids"] = ids
            per_case.append(res)
            if res["status"] == "deviation":
                xwarn.append(warn(E.EXPLICIT_CHECK_DEVIATION, f"{cc.case_id}: implicit 대비 차이 임계값 초과", test_key=tc.key))
            elif res["status"] == "failed":
                xwarn.append(warn(E.EXPLICIT_CHECK_FAILED, f"{cc.case_id}: explicit 검사 실행 실패", test_key=tc.key))
            elif res["status"] == "skipped":
                xwarn.append(warn(E.EXPLICIT_CHECK_SKIPPED, f"{cc.case_id}: {res.get('skip_reason')}", test_key=tc.key))
            if res.get("ke_ie_ratio_max") is not None and res["ke_ie_ratio_max"] > max_ke:
                xwarn.append(warn(E.EXPLICIT_CHECK_KE_HIGH, f"{cc.case_id}: KE/IE {res['ke_ie_ratio_max']:.3g} > {max_ke}",
                                  test_key=tc.key))
    warnings.extend(xwarn)
    return {"enabled": True, "settings": settings, "per_case": per_case, "warnings": [w["code"] for w in xwarn]}


def _xc_curves(arts: Artifacts, tc: TestCtx, cc, rec: EvalRecord, ev: Evaluator, ext) -> str | None:
    """explicit_check_curves CSV: x_m, f_exp_N, f_implicit_N, f_explicit_N, region (첫 run·첫 곡선 응답 격자)."""
    if ext is None:
        return None
    rc = next((r for r in tc.runs if r.case_id == cc.case_id), None)
    resp = next((r for r in tc.responses if r.kind == "curve"), None)
    if rc is None or resp is None or resp.response_key not in rc.aligned:
        return None
    at = rc.aligned[resp.response_key]
    imp_ext = rec.cases[cc.case_id].extracted
    imp = imp_ext.curves.get(resp.response_key) if imp_ext is not None else None
    pi = AL.align_sim(at, imp, ev.cfg)
    px = AL.align_sim(at, ext.curves.get(resp.response_key), ev.cfg)
    rows = [(float(x), float(fe), _f(fi), _f(fx), str(rg)) for x, fe, fi, fx, rg in
            zip(at.grid, at.f_exp, pi.f_sim, px.f_sim, at.region)]
    p = arts.write_csv(f"explicit_check_curves_{cc.case_id}.csv",
                       ["x_m", "f_exp_N", "f_implicit_N", "f_explicit_N", "region"], rows)
    return arts.add(p, "explicit_check_curves", test_key=tc.key)


def _f(v: float) -> float | None:
    return float(v) if math.isfinite(v) else None
