"""압축 탄성 구간의 압판 마찰 편향 — 독립 축대칭 선형 탄성 FE(Q4, 2×2 가우스, 반높이 대칭 모델).

원기둥 반지름 R, 높이 H, 압판 강체. 위 면(z = H/2): w = −δ/2 강제, 반경 변위 u는 (a) 무마찰 자유 (b) 완전 고착 u = 0
(c) Coulomb μ(고착/미끄럼 활성 집합 반복 — 선형·비례 하중이라 상태가 하중 크기와 무관). 아래(z = 0): 대칭 w = 0.
겉보기 E_app = (F/A0)/(δ/H). 무마찰이면 E_app = E(검증). 결과 = E_app/E − 1(직접 E 산정의 마찰 편향).
사용: fe_friction.py → 표 출력, fe_friction.json"""
import json, math
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla


def graded(n, L, ratio=4.0, both=False):
    """끝으로 갈수록 촘촘한 0..L 격자(n 구간). both면 양끝."""
    if both:
        t = 0.5 * (1 - np.cos(np.linspace(0, math.pi, n + 1)))
        return L * t
    g = np.geomspace(1.0, 1.0 / ratio, n)
    x = np.concatenate([[0.0], np.cumsum(g)])
    return L * x / x[-1]


def solve(R, H, nu, mode, mu=0.0, nr=48, nz=48, E=1.0):
    r = graded(nr, R)
    z = graded(nz, H / 2)  # 위(z=H/2) 쪽이 촘촘
    nn = (nr + 1) * (nz + 1)
    nid = lambda i, j: j * (nr + 1) + i
    c = E / ((1 + nu) * (1 - 2 * nu))
    Dm = c * np.array([[1 - nu, nu, nu, 0], [nu, 1 - nu, nu, 0], [nu, nu, 1 - nu, 0], [0, 0, 0, (1 - 2 * nu) / 2]])
    gp = np.array([-1, 1]) / math.sqrt(3)
    rows, cols, vals = [], [], []
    for j in range(nz):
        for i in range(nr):
            ns = [nid(i, j), nid(i + 1, j), nid(i + 1, j + 1), nid(i, j + 1)]
            xr = np.array([r[i], r[i + 1], r[i + 1], r[i]])
            xz = np.array([z[j], z[j], z[j + 1], z[j + 1]])
            Ke = np.zeros((8, 8))
            for a in gp:
                for b in gp:
                    N = 0.25 * np.array([(1 - a) * (1 - b), (1 + a) * (1 - b), (1 + a) * (1 + b), (1 - a) * (1 + b)])
                    dNa = 0.25 * np.array([-(1 - b), (1 - b), (1 + b), -(1 + b)])
                    dNb = 0.25 * np.array([-(1 - a), -(1 + a), (1 + a), (1 - a)])
                    J = np.array([[dNa @ xr, dNa @ xz], [dNb @ xr, dNb @ xz]])
                    dJ = np.linalg.det(J)
                    inv = np.linalg.inv(J)
                    dNr = inv[0, 0] * dNa + inv[0, 1] * dNb
                    dNz = inv[1, 0] * dNa + inv[1, 1] * dNb
                    rr = N @ xr
                    B = np.zeros((4, 8))
                    B[0, 0::2] = dNr
                    B[1, 1::2] = dNz
                    B[2, 0::2] = N / rr
                    B[3, 0::2] = dNz
                    B[3, 1::2] = dNr
                    Ke += B.T @ Dm @ B * 2 * math.pi * rr * dJ
            dofs = np.array([[2 * n, 2 * n + 1] for n in ns]).ravel()
            rows.append(np.repeat(dofs, 8)); cols.append(np.tile(dofs, 8)); vals.append(Ke.ravel())
    K = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(2 * nn, 2 * nn))
    top = [nid(i, nz) for i in range(nr + 1)]
    bot = [nid(i, 0) for i in range(nr + 1)]
    axis = [nid(0, j) for j in range(nz + 1)]
    d = 1.0e-3 * H  # 공칭 변형률 0.1 % (선형이라 크기 무관)
    stick = set(top) if mode in ("stick", "coulomb") else set()
    fslip = np.zeros(2 * nn)
    for it in range(200):
        fixed = {}
        for n in bot:
            fixed[2 * n + 1] = 0.0
        for n in axis:
            fixed[2 * n] = 0.0
        for n in top:
            fixed[2 * n + 1] = -d / 2
            if n in stick:
                fixed[2 * n] = 0.0
        fd = np.array(sorted(fixed)); fv = np.array([fixed[k] for k in fd])
        free = np.setdiff1d(np.arange(2 * nn), fd)
        u = np.zeros(2 * nn); u[fd] = fv
        rhs = fslip[free] - K[free][:, fd] @ fv
        u[free] = spla.spsolve(K[free][:, free].tocsc(), rhs)
        reac = K @ u - fslip
        if mode != "coulomb":
            break
        changed = False
        new_slip = np.zeros(2 * nn)
        for n in top[1:]:
            Nn = max(-reac[2 * n + 1], 0.0)  # 압축 반력(양수)
            if n in stick:
                Rt = reac[2 * n]
                if abs(Rt) > mu * Nn * (1 + 1e-9):
                    stick.discard(n); changed = True
                    new_slip[2 * n] = math.copysign(mu * Nn, Rt)  # 풀면 마찰력 = 고착 반력 방향 μN
            else:
                new_slip[2 * n] = -math.copysign(mu * Nn, u[2 * n]) if u[2 * n] != 0 else fslip[2 * n]
        diff = float(np.max(np.abs(new_slip - fslip)))
        fslip = new_slip
        if not changed and diff < 1e-9 * max(float(np.max(np.abs(reac))), 1e-30):
            break
    F = -sum(reac[2 * n + 1] for n in top)
    A0 = math.pi * R**2
    Eapp = (F / A0) / (d / H)
    n_stick = len([n for n in top if n in stick]) if mode != "free" else 0
    return Eapp / E - 1.0, n_stick / len(top)


if __name__ == "__main__":
    out = []
    # 검증: 무마찰 = 0, 격자 수렴(고착)
    for nr in (24, 48, 72):
        b, _ = solve(0.5, 1.0, 0.38, "stick", nr=nr, nz=nr)
        print(f"mesh {nr}: stick h/D=1 nu=0.38 bias {b*100:+.3f}%")
    print(f"free check: {solve(0.5, 1.0, 0.38, 'free')[0]*100:+.2e}%")
    for nu in (0.3, 0.33, 0.38, 0.45):
        for hd in (0.5, 1.0, 1.5, 2.0):
            R, H = 0.5, hd * 1.0
            row = {"nu": nu, "h_over_D": hd}
            row["stick"] = solve(R, H, nu, "stick")[0]
            for mu in (0.05, 0.1, 0.2, 0.3):
                b, fs = solve(R, H, nu, "coulomb", mu=mu)
                row[f"mu{mu}"] = b
                row[f"mu{mu}_stickfrac"] = fs
            out.append(row)
            print(f"nu {nu} h/D {hd}: stick {row['stick']*100:+.2f}% | " +
                  " ".join(f"mu{m} {row[f'mu{m}']*100:+.2f}%({row[f'mu{m}_stickfrac']:.2f})" for m in (0.05, 0.1, 0.2, 0.3)))
    json.dump(out, open("fe_friction.json", "w"), indent=1)
