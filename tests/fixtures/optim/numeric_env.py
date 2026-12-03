"""수치 환경 서명과 저장 기준값(비트 지문) 비교 범위.

저장된 기준값 — O-54 `o54_v070.json`(v0.7.0 결과·history 지문), O-44 (f) `HEAD_16`(1.6 HEAD J·단계 요약) — 은 그 값을 만든
**수치 환경**에서만 비트 단위로 다시 나온다. 코드가 같고 한 실행 안에서 결정적이어도 다음이 다르면 마지막 비트(상대
1e-14 안팎)가 달라진다:

* OpenBLAS 커널 — numpy·scipy 휠의 OpenBLAS(DYNAMIC_ARCH)는 CPU마다 커널을 고른다(SkylakeX·Haswell·Zen …). 같은 numpy
  판이라도 AVX-512 인텔(SkylakeX)과 AMD EPYC(Zen → Haswell 커널) 러너의 lstsq·solve·행렬곱 결과가 다르다.
* numpy·scipy 판(번들 OpenBLAS 판 포함)과 numpy SIMD 디스패치 대상.
* OS·libc(libm 초월함수), Python 부 판(3.12부터 내장 `sum()`이 보정 합산).

그래서 기준값과 함께 만든 환경의 서명(`numeric_env()`)을 저장하고, 시험은 **같은 환경이면 비트 비교**, 다르면 이산 값은
그대로, 실수 값은 `REL_TOL`로 비교한다(`same_env`, `assert_matches_reference`). 다른 환경에서 비교하는 값은 시험마다 다르다:
O-44 (f)(`HEAD_16`)는 단계별 종료 사유·평가 수·best 순번·채택 여부와 history 길이 그대로 + J 상대 `REL_TOL`, O-54·O-58 (f)
(`o54_snapshot.assert_reference` — 결과·history 지문은 비교하지 않음)는 총 평가 수 그대로 + J 상대 `REL_TOL`뿐이다(종료
사유·best 순번은 비교하지 않음). 기준 환경이면 `ReferenceEnvWarning`이 나지 않는다 — 경고가 나면 비트 비교를 하지 않은 것.
GitHub Actions 러너는 CPU 종류가 실행마다 다를 수 있어 비트 비교는 기준 환경(개발 컨테이너)에서만 성립한다.
"""

from __future__ import annotations

import math
import platform
import warnings
from typing import Any

#: 다른 수치 환경에서 실수 기준값과의 상대 허용오차. 관측된 환경 간 차(2026-12-04: O-44 (f) J 상대 ≤ 3e-14, O-54 8잡 J
#: 상대 ≤ 1.3e-11 — O-28이 가장 큼, 평가 수는 모두 같음 — numpy 2.4.6·2.5.5 × OpenBLAS SkylakeX·Haswell 커널)보다 충분히
#: 크고, 경로가 달라졌을 때의 차(평가 수가 달라지고 J 상대 1e-4 이상)보다 충분히 작다.
REL_TOL = 1e-8

_KEYS = ("os", "machine", "libc", "python", "numpy", "scipy", "blas", "simd")


class ReferenceEnvWarning(UserWarning):
    """저장 기준값과 수치 환경이 달라 비트 비교 대신 허용오차 비교를 했다."""


def _blas() -> str:
    """numpy·scipy가 실제로 불러온 BLAS(종류·판·커널 아키텍처). threadpoolctl이 없으면 'unknown'(→ 늘 다른 환경)."""
    try:
        import numpy  # noqa: F401
        import scipy.linalg  # noqa: F401 — scipy 쪽 OpenBLAS 적재
        import threadpoolctl
    except ImportError:
        return "unknown"
    libs = sorted({f"{i.get('internal_api')} {i.get('version')} {i.get('architecture')}"
                   for i in threadpoolctl.threadpool_info() if i.get("user_api") == "blas"})
    return "; ".join(libs) or "unknown"


def _simd() -> str:
    try:
        from numpy._core._multiarray_umath import __cpu_dispatch__, __cpu_features__
    except ImportError:  # numpy 1.x
        try:
            from numpy.core._multiarray_umath import __cpu_dispatch__, __cpu_features__
        except ImportError:
            return "unknown"
    return " ".join(f for f in __cpu_dispatch__ if __cpu_features__.get(f))


def numeric_env() -> dict[str, str]:
    """현재 프로세스의 수치 환경 서명(문자열 dict, JSON 저장용)."""
    import numpy
    import scipy

    libc = " ".join(v for v in platform.libc_ver() if v)
    return {"os": platform.system(), "machine": platform.machine(), "libc": libc or "-",
            "python": ".".join(platform.python_version_tuple()[:2]), "numpy": numpy.__version__,
            "scipy": scipy.__version__, "blas": _blas(), "simd": _simd()}


def same_env(ref_env: dict[str, str] | None) -> bool:
    """저장 기준값을 만든 환경과 지금 환경이 같은가(모든 키 일치). 기록이 없으면 False."""
    if not ref_env:
        return False
    cur = numeric_env()
    return all(ref_env.get(k) == cur[k] for k in _KEYS)


def env_diff(ref_env: dict[str, str] | None) -> dict[str, tuple[str | None, str]]:
    cur = numeric_env()
    return {k: ((ref_env or {}).get(k), cur[k]) for k in _KEYS if (ref_env or {}).get(k) != cur[k]}


def close(actual: Any, expected: Any, rel: float = REL_TOL) -> bool:
    """구조가 같고 실수는 상대 `rel` 이내, 나머지(문자열·정수·bool·None)는 같다."""
    if isinstance(expected, float) or isinstance(actual, float):
        if isinstance(actual, bool) or isinstance(expected, bool):
            return actual == expected
        try:
            return math.isclose(float(actual), float(expected), rel_tol=rel, abs_tol=0.0)
        except (TypeError, ValueError):
            return False
    if isinstance(expected, dict):
        return isinstance(actual, dict) and actual.keys() == expected.keys() and \
            all(close(actual[k], expected[k], rel) for k in expected)
    if isinstance(expected, (list, tuple)):
        return isinstance(actual, (list, tuple)) and len(actual) == len(expected) and \
            all(close(a, e, rel) for a, e in zip(actual, expected))
    return actual == expected


def assert_matches_reference(actual: Any, expected: Any, ref_env: dict[str, str] | None, what: str = "",
                             rel: float = REL_TOL) -> None:
    """기준 환경이면 `actual == expected`(비트 동일), 아니면 `close(actual, expected, rel)`(이산 값은 그대로) + 경고."""
    if same_env(ref_env):
        assert actual == expected, (what, actual, expected)
        return
    warnings.warn(ReferenceEnvWarning(f"{what}: 기준값과 수치 환경이 달라 상대 {rel:g} 비교 — {env_diff(ref_env)}"),
                  stacklevel=2)
    assert close(actual, expected, rel), (what, actual, expected)
