"""평가 1회 = 모든 케이스 해석 1회씩(순차) → 정렬 → J (testspec.md §8, §9.1). θ 분할 R4·R5·R8·R9.

로그(`matobserver.engine`): 평가마다 INFO 1줄(평가 번호·단계·J·J_data·J_reg·상태·솔버 시간·케이스별 종료 상태·θ),
정상 종료가 아닌 케이스마다 WARNING 1줄(오류 코드·종료 문구). 문구 안의 절대 경로는 `<path>`로 가린다. 로그는 읽기만 한다.

(1.7) history 항목에 `stage_phase`(plastic 2구간이면 1|2, 그 밖 null)·`run_detail`(케이스별 `{elapsed_s, license_waits,
fallback_used, termination_message}`, 문구는 경로 가림·240자 — api.md §4.11)을 싣는다. 연속 실패 차단(testspec.md §8.8):
예산에 드는 단계(`elastic`·`friction_check`·`plastic`·`joint`)의 곡선 없는 평가가 연속 `engine.abort_consecutive_failures`회면
`EngineFailure(CONSECUTIVE_RUNS_FAILED)`(곡선을 얻은 평가에서 0으로, 진단·최종 평가는 세지 않음, 0이면 끔).
"""

from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure, MatObserverError
from matobserver.core.types import (
    EvalOutcome,
    Extracted,
    NeutralMaterial,
    PreparedRun,
    RunState,
    RunStatus,
)

from . import alignment as AL
from . import objective as OBJ
from .context import Prepared, SlotCtx, scalar_active

RESIDUAL_PREFIX = "residual:"

log = logging.getLogger("matobserver.engine")
# 로깅 설정이 없는 실행(CLI·시험·직접 호출)에서 실패·폴백 평가 WARNING 이 logging.lastResort 로 stderr 에 찍히지 않게 한다.
# 설정이 있으면(워커의 worker.log·잡 engine.log) 레코드는 그대로 상위·잡 핸들러로 간다(NullHandler 는 아무것도 하지 않는다).
if not any(isinstance(h, logging.NullHandler) for h in log.handlers):
    log.addHandler(logging.NullHandler())

# 절대 경로(Windows 드라이브·UNC `\\host`·`//host`·POSIX 2단 이상·`file:` URI) → `<path>`. 로그에 사내 경로를 남기지 않는다.
# 공백(탭·U+3000 등 유니코드 공백은 먼저 한 칸으로 접는다) 든 경로도 전체를 가린다:
#  (1) 따옴표로 싼 절대 경로는 닫는 따옴표까지 통째로(따옴표는 남긴다). 꺾쇠로 싼 경로(`</data/x.k>`)는 꺾쇠까지 `<path>`.
#  (2) 따옴표가 없으면 경로 뒤 공백 토큰을 경로로 잇는다:
#      - Windows식(드라이브·UNC): 일반 단어 몇 개든 뒤에 `\` 든 토큰, `이름.확장자`, `/` 든 `….확장자`가 오면 거기까지
#        ("C:\Program Files (x86)\…", "…\my very long file name.k"). 공백 바로 뒤 토큰에 `/`가 있어도 잇는다.
#      - POSIX: `/`가 흔한 글자("N/mm", "t1/t1-c1")라 일반 단어 뒤에는 `이름.확장자`·`/` 든 `….확장자`로 끝날 때만 잇고,
#        `/` 든 토큰은 공백 바로 뒤일 때만 잇는다.
#      일반 단어 = 구분자(`\ / : ; , =`)·따옴표 없는 토큰. 구분자·따옴표가 든 토큰을 만나면 더 잇지 않는다.
#      새 절대 경로로 시작하는 토큰(`X:\`·`\\`·`/…`)은 잇지 않는다 — 두 경로 사이 문구는 남는다.
#  (3) 경로의 마지막 요소에 확장자가 없으면(폴더·사용자 이름 "C:\Users\Wan Gi Cha") 뒤따르는 일반 단어(괄호·구분자 없는 단어)를
#      경로의 일부로 보고 가린다. 그 단어들 뒤에 구분자(`/`·`\`) 든 토큰이 오면 그 토큰까지 경로로 잇고 (2)·(3)을 다시 적용한다
#      — 공백이 2개 이상 든 중간 요소("/work/u/Kim Min Su/job/d3hsp", "C:/Users/Wan Gi Cha/AppData/x"). 괄호·`:;,=` 든 토큰
#      ("(code 2)", 다음 경로) 앞에서 멈춘다. 확장자로 끝난 경로 뒤("a.k at 3.2 N/mm")에는 적용하지 않는다.
#  `file:` URI(`file:///data/x.k`, `file://host/share/x.k`)는 스킴부터 통째로 가린다(Windows식 규칙으로 잇는다).
#  드라이브 문자는 단어 중간에서 시작하지 않는다("err:/x"의 "r:/"는 경로가 아니다).
#  가리는 쪽으로 넘치는 것은 허용(경로 뒤 단어가 같이 가려질 수 있다). 모든 반복이 한 방향으로만 진행해 선형 시간이다.
_T = r"""[^\s'"<>|]"""  # 경로 토큰 글자
_W = r"""[^\s'"<>|\\/:;,=]"""  # 구분자·구두점 없는 일반 단어 글자
_P = r"""[^\s'"<>|\\/:;,=()\[\]{}]"""  # (3) 꼬리 단어 글자: 일반 단어 글자에서 괄호도 뺀다
_EXT = r"""\.[A-Za-z]\w{0,7}(?![\w.])"""
_WIN_START = r"""(?:(?<!\w)[A-Za-z]:[\\/]|\\\\)"""
_UNC_FWD = r"""(?<![\w./])//(?=[^\s/'"<>|\\])"""  # //host/share
_FILE_URI = r"""(?<![\w.+-])[Ff][Ii][Ll][Ee]:/++(?=[^\s'"<>|])"""  # file:///x, file://host/x, file:/x
_NEW_ABS = r"""(?![A-Za-z]:[\\/]|\\\\|/|[Ff][Ii][Ll][Ee]:/)"""  # 공백 뒤 토큰이 새 절대 경로로 시작하면 잇지 않는다
_WORDS = rf"""(?:\ {_W}++)*?"""  # 공백 뒤 일반 단어 0개 이상(지연)
_EXT_TOK = rf"""\ {_W}+{_EXT}"""  # 이름.확장자
_FSEXT_TOK = rf"""\ {_W}++/{_T}*?{_EXT}"""  # 단어/…/이름.확장자
# (3) 마지막 요소가 `.확장자`로 끝나지 않을 때만(고정 폭 후방 탐색 8개 = 확장자 1–8자), 공백·구분자 앞에서 끝나는 꼬리 단어들.
# 단어 끝 뒤 `:`는 드라이브(`C:\`)가 아닐 때만 허용한다("Cha: denied"는 잇고 "at C:\x"의 "C"는 잇지 않는다).
_NOEXT = "".join(r"(?<!\.[A-Za-z]" + r"\w" * k + ")" for k in range(8))
_TAIL = "(?:" + _NOEXT + rf"""(?:\ {_P}++(?=\s|$|[;,=)\]}}'"<>|]|:(?![\\/])))*+)?"""
# (3) 확장자 없는 마지막 요소 뒤 꼬리 단어 0개 이상(지연) + 구분자 든 토큰 → 경로를 잇는다(중간 요소에 공백 2개 이상)
_BARE_SEP = _NOEXT + rf"""(?:\ {_P}++)*?\ {_NEW_ABS}[^\s'"<>|\\/]*+[\\/]{_T}*+"""
_PATH_RE = re.compile(
    rf"""(?P<q>['"])(?:{_WIN_START}|/|[Ff][Ii][Ll][Ee]:/)(?:(?!(?P=q)).)*(?P=q)"""
    rf"""|<(?:{_WIN_START}|{_UNC_FWD}|{_FILE_URI}|/(?=[^\s/'"<>]+/))[^<>]*>"""
    rf"""|(?:{_WIN_START}|{_UNC_FWD}|{_FILE_URI}){_T}*+(?:{_WORDS}(?:\ {_NEW_ABS}[^\s'"<>|\\]*\\{_T}*+|{_EXT_TOK}|{_FSEXT_TOK})"""
    rf"""|\ {_NEW_ABS}[^\s'"<>|\\/]*/{_T}*+|{_BARE_SEP})*{_TAIL}"""
    rf"""|(?<![\w./])/(?:[^\s/'"<>]+/)+[^\s'"<>]*+(?:\ {_NEW_ABS}[^\s'"<>|/]*/{_T}*+|{_WORDS}(?:{_EXT_TOK}|{_FSEXT_TOK})"""
    rf"""|{_BARE_SEP})*{_TAIL}""",
    re.DOTALL)
_LOG_TEXT_MAX = 240


def _mask(m: "re.Match[str]") -> str:
    q = m.group("q")
    return f"{q}<path>{q}" if q else "<path>"


def log_text(value: Any, limit: int = _LOG_TEXT_MAX) -> str:
    """로그용 문구: 한 줄로 접고(유니코드 공백·줄바꿈 → 한 칸) 절대 경로를 가린 뒤 `limit`자로 자른다."""
    s = _PATH_RE.sub(_mask, " ".join(str(value).split()))
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _fmt_theta(theta: Mapping[str, float]) -> str:
    return " ".join(f"{k}={float(v):.6g}" for k, v in theta.items())


class CalibrationCancelled(MatObserverError):
    """CancelToken 이 설정되어 식별을 중단함 (워커가 잡을 cancelled 로 바꾼다)."""


#: (1.7) 연속 실패 차단이 세는 history 단계(예산에 드는 단계). diagnostics·roundtrip·explicit_check 는 세지 않는다
STREAK_STAGES = frozenset({"elastic", "friction_check", "plastic", "joint"})


def case_status_text(rec: "EvalRecord") -> str:
    """마지막 평가의 케이스별 종료 상태(오류 message·로그용): `시험/케이스: state=… mode=… message=…`(문구는 경로 가림·240자)."""
    parts = []
    for cid, c in rec.cases.items():
        st = c.status
        msg = (st.termination_message if st is not None else None) or c.error
        s = f"{c.test_key}/{cid}: state={c.state}"
        if st is not None:
            s += f" mode={st.mode_used}"
        if msg:
            s += f" message={log_text(msg)}"
        parts.append(s)
    return "; ".join(parts) or "-"


class FailureStreak:
    """(1.7, testspec.md §8.8) 곡선 없는 평가의 연속 수. `update`가 한도에 닿으면 `EngineFailure(CONSECUTIVE_RUNS_FAILED)`.

    곡선 없는 평가 = 어느 케이스에서도 곡선을 얻지 못한 평가(`EvalRecord.failed`, 부분 곡선이 하나라도 있으면 아님).
    `STREAK_STAGES` 단계만 세고 단계 경계를 넘어 통산한다. 곡선을 얻은 평가에서 0으로 돌아간다. `limit` 0 = 끔."""

    def __init__(self, limit: int) -> None:
        self.limit = max(0, int(limit))
        self.count = 0

    def update(self, rec: "EvalRecord", tag: str = "") -> None:
        if rec.stage not in STREAK_STAGES:
            return
        self.count = self.count + 1 if rec.failed else 0
        if self.limit and self.count >= self.limit:
            detail = case_status_text(rec)
            log.error("%sabort: %s (%d consecutive evaluations without curve, last eval %05d: %s)", tag,
                      E.CONSECUTIVE_RUNS_FAILED, self.count, rec.eval_index, detail)
            raise EngineFailure(E.CONSECUTIVE_RUNS_FAILED,
                                f"곡선 없는 평가 {self.count}회 연속(engine.abort_consecutive_failures = {self.limit}) — "
                                f"마지막 평가 {rec.eval_index:05d}({rec.stage}) 케이스별 종료 상태: {detail}")


def run_detail(rec: "EvalRecord") -> dict[str, dict[str, Any]]:
    """(1.7, api.md §4.11) history `run_detail`: `{test_key/case_id: {elapsed_s, license_waits, fallback_used,
    termination_message}}`. 문구는 솔버 종료 문구(없으면 엔진이 잡은 준비·실행·추출 오류), 경로 가림·240자, 없으면 null."""
    out: dict[str, dict[str, Any]] = {}
    for cid, c in rec.cases.items():
        st = c.status
        msg = (st.termination_message if st is not None else None) or c.error
        out[f"{c.test_key}/{cid}"] = {
            "elapsed_s": float(st.elapsed_s) if st is not None else 0.0,
            "license_waits": int(st.license_waits) if st is not None else 0,
            "fallback_used": bool(st.fallback_used) if st is not None else False,
            "termination_message": log_text(msg) if msg else None,
        }
    return out


def fallback_used(rec: Any) -> bool:
    """평가에 explicit 폴백을 쓴 케이스가 있는가(결과 `evaluations_fallback`·history `run_detail` 기록 전용)."""
    for c in (getattr(rec, "cases", None) or {}).values():
        st = getattr(c, "status", None)
        if st is not None and bool(getattr(st, "fallback_used", False)):
            return True
    return False


@dataclass
class CaseOutcome:
    case_id: str
    test_key: str
    prepared: PreparedRun | None
    status: RunStatus | None
    extracted: Extracted | None
    workdir: Path
    error: str | None = None

    @property
    def state(self) -> str:
        if self.status is not None:
            return self.status.state.value
        return "error"


@dataclass
class EvalRecord:
    eval_index: int
    stage: str
    theta: dict[str, float]
    J: float
    penalized: bool
    failed: bool  # 어떤 케이스에서도 곡선을 얻지 못함
    valid: bool  # 모든 케이스 곡선 확보
    components: dict[str, Any]
    residual: np.ndarray
    per_test: list[dict[str, Any]]
    per_run: list[dict[str, Any]]
    pairs: dict[tuple[str, str], AL.AlignedPair]  # (run_id, response_key) → 정렬 쌍
    cases: dict[str, CaseOutcome]
    materials: dict[str, NeutralMaterial]
    wall_time_s: float
    started_at: str
    is_best: bool = False
    reg_residual: np.ndarray = field(default_factory=lambda: np.array([]))
    per_scalar: list[dict[str, Any]] = field(default_factory=list)  # (1.4) result.md §4.3

    @property
    def J_reg(self) -> float:
        return float(np.dot(self.reg_residual, self.reg_residual)) if self.reg_residual.size else 0.0

    @property
    def objective(self) -> float:
        """(1.2) 최적화 목적 = J(데이터) + J_reg (plastic·joint 단계). J 정의는 불변(testspec.md §8.3)."""
        return float(self.J) + self.J_reg

    def outcome(self) -> EvalOutcome:
        """최적화기에 넘기는 결과. `components`는 최적화기 전용(결과 파일·이력에는 싣지 않는다): `J_data`·`J_reg`·
        `residual:NNNNNNN`. explicit 폴백 여부는 넘기지 않는다 — 폴백 평가도 다른 평가와 똑같이 쓰고(lsq 1.1.0, 1.0.0과 같음),
        폴백 사실은 평가·케이스 로그 줄(`fallback=1`, `+fallback`)과 이력 `mode_used`에 남는다."""
        comp: dict[str, float] = {"J_data": float(self.J), "J_reg": self.J_reg}
        for i, v in enumerate(np.concatenate([self.residual, self.reg_residual])):
            comp[f"{RESIDUAL_PREFIX}{i:07d}"] = float(v)
        return EvalOutcome(J=self.objective, penalized=bool(self.penalized), components=comp)


def split_theta(prep: Prepared, theta: Mapping[str, float]) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
    """θ → (슬롯별 θ_local(고정값 포함), 시험별 비재료 θ)."""
    slots: dict[str, dict[str, float]] = {}
    for sc in prep.slots:
        if not sc.identify:
            continue
        local = {p.name: float(p.initial if p.initial is not None else 0.0) for p in sc.full_local.params}
        local.update(sc.fixed_values)
        pre = sc.name + "."
        for k, v in theta.items():
            if k.startswith(pre) and "." not in k[len(pre):]:  # (1.8) 종류별 E `"{slot}.E.{k}"`는 materials_for 가 넣는다
                local[k[len(pre):]] = float(v)
        slots[sc.name] = local
    tests: dict[str, dict[str, float]] = {}
    for tc in prep.tests:
        pre = f"_test.{tc.key}."
        tests[tc.key] = {k[len(pre):]: float(v) for k, v in theta.items() if k.startswith(pre)}
    return slots, tests


def materials_for(prep: Prepared, theta: Mapping[str, float], *, elastic_only: bool,
                  kind: str | None = None) -> dict[str, NeutralMaterial]:
    """슬롯별 NeutralMaterial. (1.8) 탄성 직접 산정(plugins.md §3 R13): 엔진이 종류별 E를 쓰는 잡(`prep.elastic.active`)이면
    identify 슬롯의 `elastic.youngs_modulus`를 모듈러스 종류 `kind`(None이면 주 카드 종류)의 E로 바꾼다 — θ에 그 종류 E
    변수(joint)가 있으면 그 값, 없으면 단계 확정값. 소성 테이블·계수는 그대로(`to_neutral` 한 번)."""
    locals_, _ = split_theta(prep, theta)
    es = getattr(prep, "elastic", None)
    out: dict[str, NeutralMaterial] = {}
    for sc in prep.slots:
        if sc.identify:
            m = sc.model.to_neutral(locals_[sc.name])
            if es is not None and es.active and sc.name == es.slot:
                m = replace(m, elastic=replace(m.elastic, youngs_modulus=es.E_for(kind, theta)))
            if elastic_only:
                m = replace(m, table=None)  # R8: 탄성 단계는 탄성 전용 카드(MAT_001 등가)
            out[sc.name] = m
        else:
            if sc.reference is None:
                raise EngineFailure(E.INTERNAL_ERROR, f"{E.FIXED_SLOT_REFERENCE_MISSING}: slot {sc.name}")
            out[sc.name] = sc.reference  # R5
    return out


class Evaluator:
    def __init__(self, prep: Prepared, services: Any, solver_name: str, solver_options: Mapping[str, Any],
                 run_timeout_s: float) -> None:
        self.prep = prep
        self.services = services
        self.cfg = services.config
        reg = services.registry
        self.solver_name = reg.resolve_name("solver", solver_name)
        self.solver_entry = reg.enabled_entry("solver", self.solver_name)
        self.adapter = reg.create("solver", self.solver_name, dict(solver_options or {}))
        self.timeout = float(run_timeout_s)
        self.ncpu = int(self.cfg.get("solver.lsdyna.ncpu"))
        self.counter = 0
        self.best_prepared: dict[str, list[PreparedRun]] = {}
        self.keep_all = bool(self.cfg.get("solver.keep_all_files"))
        self.keep_mode = str(self.cfg.get("solver.keep_d3plot"))
        self.solver_versions: list[str] = []
        self.history: list[dict[str, Any]] = []
        self.log_tag = ""  # 로그 줄 머리말(엔진이 "job=<id> "로 채운다)
        self.stage_phase: int | None = None  # (1.7) plastic 2구간 실행 중이면 1|2 (history stage_phase)
        try:
            n_f = self.cfg.get("engine.abort_consecutive_failures")
        except Exception:  # noqa: BLE001 — 키가 없는 설정(시험 대역)은 계약 기본값
            n_f = 5
        self.streak = FailureStreak(5 if n_f is None else int(n_f))

    # ---- 평가 ----
    def evaluate(self, theta: Mapping[str, float], stage: str, *, elastic_only: bool, record: bool = True,
                 history_stage: str | None = None, only_tests: Sequence[str] | None = None) -> EvalRecord:
        """평가 1회. (1.4) `only_tests`면 그 시험 케이스만 해석·결합(friction_check). R10 μ 공유·`sim:compliance`·스칼라 응답."""
        cancel = self.services.cancel
        if cancel is not None and cancel.is_set():
            raise CalibrationCancelled("cancelled")
        t0 = time.perf_counter()
        started = datetime.now(timezone.utc).isoformat()
        idx = self.counter
        self.counter += 1
        theta = {k: float(v) for k, v in theta.items()}
        mats = materials_for(self.prep, theta, elastic_only=elastic_only)
        es = getattr(self.prep, "elastic", None)
        kind_mats: dict[str | None, dict[str, NeutralMaterial]] = {}
        if es is not None and es.active:  # (1.8) 케이스마다 자기 모듈러스 종류 E (plugins.md §3 R13)
            kind_mats = {k: materials_for(self.prep, theta, elastic_only=elastic_only, kind=k) for k in es.kinds}
            mats = kind_mats.get(es.primary_kind, mats)
        _, test_theta = split_theta(self.prep, theta)
        rw_stage = {"plastic": 0.0} if elastic_only else None  # 탄성 단계: w_plastic = 0 (Ω1만)
        cases: dict[str, CaseOutcome] = {}
        pairs: dict[tuple[str, str], AL.AlignedPair] = {}
        per_test: list[dict[str, Any]] = []
        per_run: list[dict[str, Any]] = []
        per_scalar: list[dict[str, Any]] = []
        jcomp: dict[str, Any] = {}
        resid_parts: list[np.ndarray] = []
        penalized = False
        any_curve = False
        all_curve = True
        failed_J = float(self.cfg.get("objective.failed_run_J"))
        tests = [tc for tc in self.prep.tests if only_tests is None or tc.key in only_tests]
        W_sum = sum(tc.weight for tc in tests) or 1.0
        combine: list[tuple[float, dict[str, tuple[float, float]]]] = []
        by_key = {tc.key: tc for tc in self.prep.tests}
        for tc in tests:
            overrides: dict[str, float] = {}
            sim_C: float | None = None
            for pname, val in test_theta.get(tc.key, {}).items():
                tgt = tc.targets.get(pname, "")
                if tgt.startswith("recipe:"):
                    overrides[tgt.split(":", 1)[1]] = val
                elif tgt == "sim:compliance":
                    sim_C = float(val)
            if tc.share_from is not None:  # R10: 리더 시험의 μ
                lead = by_key.get(tc.share_from)
                for pname, tgt in ((lead.targets if lead else {}) or {}).items():
                    full = f"_test.{tc.share_from}.{pname}"
                    if tgt.startswith("recipe:") and full in theta:
                        overrides[tgt.split(":", 1)[1]] = float(theta[full])
            mats_t = kind_mats.get(tc.modulus_kind, mats) if kind_mats else mats
            for cc in tc.cases:
                sc_case = cc.sim_case
                assert sc_case is not None
                if overrides:
                    sc_case = replace(sc_case, params_si={**dict(sc_case.params_si), **overrides})
                wd = Path(self.services.workdir("evals", f"{idx:05d}", cc.case_id))
                cases[cc.case_id] = self._run_case(sc_case, mats_t, wd, tc.key)
            resp_terms: dict[str, tuple[float, float]] = {}
            tj: dict[str, Any] = {}
            active_scalars = [r for r in tc.responses if r.kind == "scalar" and scalar_active(tc, r)]
            sw = (sum(r.weight for r in tc.responses if r.kind == "curve") + sum(r.weight for r in active_scalars)) or 1.0
            force_key = next((r.response_key for r in tc.responses if r.kind == "curve"), None)
            for resp in tc.responses:
                if resp.kind != "curve":
                    continue
                rw = dict(resp.window.region_weights or {})
                if tc.rw_override:
                    rw.update(tc.rw_override)
                if rw_stage is not None:
                    rw.update(rw_stage)
                jr_list = []
                comps = {"elastic": [], "plastic": [], "shortfall": []}
                for rc in tc.runs:
                    at = rc.aligned.get(resp.response_key)
                    if at is None or not at.ok:
                        continue
                    co = cases[rc.case_id]
                    curve = co.extracted.curves.get(resp.response_key) if co.extracted is not None else None
                    has = curve is not None and len(np.asarray(curve.x)) >= 2
                    if not has:
                        all_curve = False
                        penalized = True
                        jr = failed_J
                        # O-39(c): 실패 평가도 성공 run과 같은 라벨(elastic 단계 = elastic_stage_region) → 같은 잔차 길이
                        pair = AL.align_sim(at, None, self.cfg, quasi_static=tc.quasi_static,
                                            elastic_only=elastic_only)
                        terms = {"J": jr, "elastic": math.nan, "plastic": math.nan, "shortfall": 1.0}
                    else:
                        any_curve = True
                        pair = AL.align_sim(at, curve, self.cfg, quasi_static=tc.quasi_static, sim_compliance=sim_C,
                                            elastic_only=elastic_only)
                        terms = OBJ.curve_terms(pair, rw, self.cfg)
                        jr = terms["J"]
                        if co.status is not None and co.status.state != RunState.NORMAL:
                            penalized = True
                        if pair.shortfall > 0:
                            penalized = True
                    pairs[(rc.run.run_id, resp.response_key)] = pair
                    jr_list.append(jr)
                    for k in comps:
                        comps[k].append(terms[k])
                    scale = (tc.weight / W_sum) * (resp.weight / sw) / max(1, len(tc.runs))
                    resid_parts.append(OBJ.residual_vector(pair, rw, self.cfg, scale=scale))
                    per_run.append(self._run_metrics(rc, tc.key, resp.response_key, pair, jr))
                mean_j = float(np.mean(jr_list)) if jr_list else failed_J
                resp_terms[resp.response_key] = (resp.weight, mean_j)
                tj[resp.response_key] = {k: (float(np.nanmean(v)) if v and np.any(np.isfinite(v)) else None)
                                         for k, v in comps.items()}
                tj[resp.response_key]["scalar"] = None
                tj[resp.response_key]["J"] = mean_j
            for resp in active_scalars:  # (1.4) testspec.md §8 스칼라 응답
                runs_v = scalar_active(tc, resp)
                s0 = getattr(resp, "scalar_baseline", None)
                jr_list = []
                for rc in runs_v:
                    s_exp = float(rc.data.scalars[resp.response_key])
                    co = cases[rc.case_id]
                    s_sim = self._scalar_sim(resp, rc, co, pairs.get((rc.run.run_id, force_key)) if force_key else None,
                                             sim_C)
                    den = OBJ.scalar_denominator(s_exp, self.cfg, baseline=s0)
                    if s_sim is None:
                        jr = failed_J
                        penalized = True
                        r_el = failed_J
                    else:
                        jr = abs(s_sim - s_exp) / den
                        r_el = (s_sim - s_exp) / den
                    jr_list.append(jr)
                    scale = (tc.weight / W_sum) * (resp.weight / sw) / max(1, len(runs_v))
                    resid_parts.append(np.array([math.sqrt(scale) * r_el]))
                    per_scalar.append({"run_id": rc.run.run_id, "test_key": tc.key, "response_key": resp.response_key,
                                       "s_exp": s_exp, "s_sim": s_sim, "s_baseline": s0, "J": float(jr)})
                mean_j = float(np.mean(jr_list)) if jr_list else failed_J
                resp_terms[resp.response_key] = (resp.weight, mean_j)
                tj[resp.response_key] = {"elastic": None, "plastic": None, "shortfall": None, "scalar": mean_j,
                                         "J": mean_j}
            combine.append((tc.weight, resp_terms))
            jcomp[tc.key] = tj
        J, Jt = OBJ.combine_tests(combine)
        for tc, jt in zip(tests, Jt):
            per_test.append({"test_key": tc.key, "J_t": float(jt),
                             "per_response": [{"response_key": rk, "J": float(v["J"]),
                                               "elastic": v["elastic"], "plastic": v["plastic"],
                                               "shortfall": v["shortfall"],
                                               **({"scalar": v["scalar"]} if v.get("scalar") is not None else {})}
                                              for rk, v in jcomp[tc.key].items()]})
        if not math.isfinite(J):
            J = failed_J
            penalized = True
        reg_parts: list[np.ndarray] = []
        if not elastic_only:  # 선택: 모델 정칙화 잔차(최적화기 잔차에만 — J·사후 진단 잔차는 데이터만)
            locals_, _ = split_theta(self.prep, theta)
            for sc in self.prep.slots:
                fn = getattr(sc.model, "regularization_residuals", None) if sc.identify else None
                if fn is not None:
                    rr = np.asarray(fn(locals_[sc.name]), dtype=float)
                    if rr.size:
                        reg_parts.append(rr)
        residual = np.concatenate(resid_parts) if resid_parts else np.array([])
        reg_residual = np.concatenate(reg_parts) if reg_parts else np.array([])
        rec = EvalRecord(eval_index=idx, stage=history_stage or stage, theta=theta, J=float(J), penalized=penalized,
                         failed=not any_curve, valid=all_curve, components=jcomp, residual=residual,
                         per_test=per_test, per_run=per_run, pairs=pairs, cases=cases, materials=mats,
                         wall_time_s=time.perf_counter() - t0, started_at=started, reg_residual=reg_residual,
                         per_scalar=per_scalar)
        return rec

    @staticmethod
    def _scalar_sim(resp, rc, co: CaseOutcome, force_pair: AL.AlignedPair | None, sim_C: float | None) -> float | None:
        """해석 스칼라 s_sim. evaluate_at=final_x: 이력 s(x)를 x_final,r(시험 정렬 좌표)에서 — 해석 x는 같은 run 힘 곡선의
        해석측 원점 이동량으로 맞춘다(원 해석 x = x_final + x0_sim). 이력이 x_final에 못 미치면 None(→ failed_run_J)."""
        ex = co.extracted
        if ex is None:
            return None
        if getattr(resp, "evaluate_at", None) == "final_x":
            cv = ex.curves.get(resp.response_key)
            xf = rc.x_final
            if cv is None or xf is None:
                return None
            x = np.asarray(cv.x, dtype=float)
            if sim_C:
                fc = next((c for k, c in ex.curves.items() if k != resp.response_key and c.y_quantity == "force"), None)
                if fc is not None and len(np.asarray(fc.x)) == len(x):
                    x = x + float(sim_C) * np.asarray(fc.y, dtype=float)
            x0 = force_pair.x0_sim if force_pair is not None else 0.0
            return OBJ.scalar_at_final_x(x, np.asarray(cv.y, dtype=float), float(xf) + float(x0))
        v = ex.scalars.get(resp.response_key)
        return float(v) if v is not None and math.isfinite(float(v)) else None

    def _run_case(self, case, mats, wd: Path, test_key: str) -> CaseOutcome:
        ad = self.adapter
        try:
            prepared = ad.prepare(case, mats, wd)
        except Exception as e:
            return CaseOutcome(case.case_id, test_key, None, None, None, wd, error=f"prepare: {e!r}")
        try:
            status = ad.run(prepared, self.ncpu, self.timeout, self.services.cancel)
        except (FileNotFoundError, PermissionError) as e:
            log.error("%scase %s/%s: solver unavailable (%s): %s", self.log_tag, test_key, case.case_id,
                      E.SOLVER_UNAVAILABLE, log_text(repr(e)))
            raise EngineFailure(E.SOLVER_UNAVAILABLE, f"solver unavailable: {e!r}") from e
        except OSError as e:
            log.error("%scase %s/%s: solver unavailable (%s): %s", self.log_tag, test_key, case.case_id,
                      E.SOLVER_UNAVAILABLE, log_text(repr(e)))
            raise EngineFailure(E.SOLVER_UNAVAILABLE, f"solver unavailable: {e!r}") from e
        except Exception as e:
            return CaseOutcome(case.case_id, test_key, prepared, None, None, wd, error=f"run: {e!r}")
        if status.state == RunState.CANCELLED:
            raise CalibrationCancelled("cancelled during solver run")
        if status.state == RunState.LICENSE_TIMEOUT:
            log.error("%scase %s/%s: %s license_waits=%d elapsed_s=%.3f end=%r", self.log_tag, test_key, case.case_id,
                      E.LICENSE_TIMEOUT, int(status.license_waits), float(status.elapsed_s),
                      log_text(status.termination_message))
            raise EngineFailure(E.LICENSE_TIMEOUT, "license wait exceeded solver.license_retry.max_wait_s")
        if status.solver_version:
            self.solver_versions.append(status.solver_version)
        try:
            ext = ad.extract(prepared, status)
        except Exception as e:
            return CaseOutcome(case.case_id, test_key, prepared, status, None, wd, error=f"extract: {e!r}")
        return CaseOutcome(case.case_id, test_key, prepared, status, ext, wd)

    @staticmethod
    def _run_metrics(rc, test_key: str, rk: str, pair: AL.AlignedPair, J: float) -> dict[str, Any]:
        ok = np.isfinite(pair.f_sim)
        fmax = float(np.max(np.abs(pair.f_exp))) if pair.f_exp.size else 0.0
        if np.any(ok):
            err = pair.f_sim[ok] - pair.f_exp[ok]
            rmse = float(math.sqrt(float(np.mean(err * err))))
            mae = float(np.max(np.abs(err)))
        else:
            rmse = mae = math.nan
        return {"run_id": rc.run.run_id, "test_key": test_key, "response_key": rk, "J": float(J),
                "rmse_N": rmse, "max_abs_err_N": mae, "nrmse": (rmse / fmax if fmax > 0 and math.isfinite(rmse) else None),
                "shortfall": float(pair.shortfall)}

    # ---- 정리·이력 ----
    def _log_eval(self, rec: EvalRecord) -> None:
        """평가 요약 1줄 + 비정상 케이스별 1줄. 읽기 전용이며 어떤 오류도 엔진으로 올리지 않는다."""
        if not log.isEnabledFor(logging.WARNING):
            return
        try:
            tag = self.log_tag
            solver_s = 0.0
            fallback = False
            parts: list[str] = []
            for cid, c in rec.cases.items():
                st = c.status
                if st is not None:
                    solver_s += float(st.elapsed_s)
                    fallback = fallback or bool(st.fallback_used)
                    parts.append(f"{c.test_key}/{cid}:{c.state}:{st.mode_used}{'+fallback' if st.fallback_used else ''}"
                                 f":{float(st.elapsed_s):.2f}s")
                else:
                    parts.append(f"{c.test_key}/{cid}:{c.state}")
                curve_ok = c.extracted is not None
                if st is None or st.state != RunState.NORMAL or c.error or not curve_ok or (st and st.fallback_used):
                    codes = ",".join(str(i.code) for i in (st.warnings if st is not None else ())) or "-"
                    log.warning("%seval %05d case %s/%s: state=%s mode=%s fallback=%d codes=%s elapsed_s=%.3f "
                                "license_waits=%d error=%r end=%r", tag, rec.eval_index, c.test_key, cid, c.state,
                                st.mode_used if st is not None else "-", int(bool(st and st.fallback_used)), codes,
                                float(st.elapsed_s) if st is not None else 0.0,
                                int(st.license_waits) if st is not None else 0,
                                log_text(c.error) if c.error else None,
                                log_text(st.termination_message) if st is not None else None)
            status = "failed" if rec.failed else ("penalized" if rec.penalized else "ok")
            log.log(logging.INFO if status == "ok" else logging.WARNING,
                    "%seval %05d stage=%s J=%.6e J_data=%.6e J_reg=%.6e status=%s valid=%d best=%d fallback=%d "
                    "solver_s=%.3f wall_s=%.3f cases=[%s] theta={%s}", tag, rec.eval_index, rec.stage, rec.objective,
                    float(rec.J), rec.J_reg, status, int(rec.valid), int(rec.is_best), int(fallback), solver_s,
                    float(rec.wall_time_s), " ".join(parts), _fmt_theta(rec.theta))
        except Exception:  # noqa: BLE001 — 로그 실패가 식별을 멈추면 안 된다
            log.debug("eval log failed", exc_info=True)

    def finish(self, rec: EvalRecord, *, is_best: bool, record: bool = True) -> None:
        rec.is_best = is_best
        self._log_eval(rec)
        if self.keep_all:
            keep_this = "all"
        elif self.keep_mode == "all":
            keep_this = "results"
        elif self.keep_mode == "none":
            keep_this = "minimal"
        else:
            keep_this = "results" if is_best else "minimal"
        stage = rec.stage
        if is_best and self.keep_mode == "best" and not self.keep_all:
            for p in self.best_prepared.get(stage, []):
                self._cleanup(p, "minimal")
            self.best_prepared[stage] = [c.prepared for c in rec.cases.values() if c.prepared is not None]
        for c in rec.cases.values():
            if c.prepared is not None:
                self._cleanup(c.prepared, keep_this)
        if record:
            item = {
                "eval_index": rec.eval_index,
                "stage": rec.stage,
                "theta": dict(rec.theta),
                "J": float(rec.J),
                "J_components": _jsonable({**rec.components, **({"J_reg": rec.J_reg} if rec.reg_residual.size else {})}),
                "status": "penalized" if rec.penalized else "ok",
                "run_status": {f"{c.test_key}/{cid}": c.state for cid, c in rec.cases.items()},
                "mode_used": {f"{c.test_key}/{cid}": (c.status.mode_used if c.status else None)
                              for cid, c in rec.cases.items()},
                "wall_time_s": float(rec.wall_time_s),
                "is_best": bool(is_best),
                "started_at": rec.started_at,
                "stage_phase": self.stage_phase,  # (1.7) api.md §4.11
                "run_detail": run_detail(rec),
            }
            self.history.append(item)
            self.services.record_eval(item)
        self.streak.update(rec, self.log_tag)  # (1.7) 기록 뒤 판정 — 실패 평가도 history 에 남는다

    def _cleanup(self, prepared: PreparedRun, keep: str) -> None:
        try:
            self.adapter.cleanup(prepared, keep)
        except Exception:
            pass


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, (np.floating, np.integer)):
        return _jsonable(obj.item())
    return obj
