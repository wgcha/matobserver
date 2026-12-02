"""3점굽힘 탄성 겉보기 굽힘 탄성률 편향 — 독립 2D 평면응력 FE(Q4, 반 모델 x ≥ 0, 중앙 대칭 u = 0).

하중: 윗면 x ∈ [0, a] 균일 압력(롤러 접촉 폭 2a, Hertz 반폭), 지지: 아랫면 x ∈ [L/2 − a, L/2 + a] 균일 반력 압력
(자기 평형 하중, 강체 운동만 한 점 구속 — 패치를 v = 0으로 묶으면 회전 구속이 생겨 과강성). 크로스헤드 처짐 δ = 하중 패치 평균 v(롤러 강체 가정: 압입 포함) − 지지 패치 평균 v.
E_f,app = (F/δ)·L³/(4bh³) → E_f,app/E − 1. Euler 보(대리모델)는 0, Timoshenko(κ 5/6) 추정은 −2.4(1+ν)(h/L)²/(1+…).
사용: fe_bend.py"""
import math
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla


def mesh1d(breaks, sizes):
    """구간별 목표 요소 크기로 1D 격자."""
    pts = [breaks[0]]
    for (x0, x1), h in zip(zip(breaks[:-1], breaks[1:]), sizes):
        n = max(1, int(math.ceil((x1 - x0) / h)))
        pts += list(np.linspace(x0, x1, n + 1)[1:])
    return np.array(pts)


def run(L=64.0, h=4.0, b=10.0, over=8.0, nu=0.38, E=2500.0, a=0.1, fine=0.025):
    half = L / 2
    xs = mesh1d([0, a, 4 * a, 2.0, half - 2.0, half - 4 * a, half - a, half + a, half + 4 * a, half + over],
                [fine, fine * 2, 0.1, 0.5, 0.1, fine * 2, fine, fine * 2, 0.5])
    ys = mesh1d([0, 4 * a, 1.0, h - 1.0, h - 4 * a, h], [fine * 2, 0.1, 0.25, 0.1, fine * 2])
    nx, ny = len(xs), len(ys)
    nid = lambda i, j: j * nx + i
    c = E / (1 - nu**2)
    Dm = c * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    gp = np.array([-1, 1]) / math.sqrt(3)
    rows, cols, vals = [], [], []
    for j in range(ny - 1):
        for i in range(nx - 1):
            ns = [nid(i, j), nid(i + 1, j), nid(i + 1, j + 1), nid(i, j + 1)]
            xr = np.array([xs[i], xs[i + 1], xs[i + 1], xs[i]]); yr = np.array([ys[j], ys[j], ys[j + 1], ys[j + 1]])
            Ke = np.zeros((8, 8))
            Dn = Dm.copy(); Dn[2, 2] = 0.0  # 수직 성분: 2×2
            Ds = np.zeros((3, 3)); Ds[2, 2] = Dm[2, 2]  # 전단 성분: 1점(선택 감차 적분 — 전단 잠김 방지)
            for pts, D_, w in ((((s_, t_) for s_ in gp for t_ in gp), Dn, 1.0), (((0.0, 0.0),), Ds, 4.0)):
                for s, t in pts:
                    dNa = 0.25 * np.array([-(1 - t), (1 - t), (1 + t), -(1 + t)])
                    dNb = 0.25 * np.array([-(1 - s), -(1 + s), (1 + s), (1 - s)])
                    J = np.array([[dNa @ xr, dNa @ yr], [dNb @ xr, dNb @ yr]])
                    inv = np.linalg.inv(J)
                    dNx = inv[0, 0] * dNa + inv[0, 1] * dNb
                    dNy = inv[1, 0] * dNa + inv[1, 1] * dNb
                    B = np.zeros((3, 8)); B[0, 0::2] = dNx; B[1, 1::2] = dNy; B[2, 0::2] = dNy; B[2, 1::2] = dNx
                    Ke += B.T @ D_ @ B * np.linalg.det(J) * b * w
            dofs = np.array([[2 * n, 2 * n + 1] for n in ns]).ravel()
            rows.append(np.repeat(dofs, 8)); cols.append(np.tile(dofs, 8)); vals.append(Ke.ravel())
    N = 2 * nx * ny
    K = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(N, N))
    f = np.zeros(N)
    P_half = 1.0  # 반 모델 하중 [N] → 전체 F = 2
    top = ny - 1
    load_nodes = [i for i in range(nx) if xs[i] <= a + 1e-12]
    for i in range(len(load_nodes) - 1):  # 균일 압력의 일관 절점력
        x0, x1 = xs[load_nodes[i]], xs[load_nodes[i + 1]]
        q = P_half / a
        f[2 * nid(load_nodes[i], top) + 1] -= q * (x1 - x0) / 2
        f[2 * nid(load_nodes[i + 1], top) + 1] -= q * (x1 - x0) / 2
    fixed = {}
    for j in range(ny):
        fixed[2 * nid(0, j)] = 0.0  # 대칭면 u = 0
    sup = [i for i in range(nx) if half - a - 1e-12 <= xs[i] <= half + a + 1e-12]
    for k in range(len(sup) - 1):  # 지지 반력도 균일 압력(롤러 접촉) — 변위 구속은 강체 운동 한 점만
        x0, x1 = xs[sup[k]], xs[sup[k + 1]]
        q = P_half / (2 * a)
        f[2 * nid(sup[k], 0) + 1] += q * (x1 - x0) / 2
        f[2 * nid(sup[k + 1], 0) + 1] += q * (x1 - x0) / 2
    ic = min(sup, key=lambda i: abs(xs[i] - half))
    fixed[2 * nid(ic, 0) + 1] = 0.0
    fd = np.array(sorted(fixed)); free = np.setdiff1d(np.arange(N), fd)
    u = np.zeros(N)
    u[free] = spla.spsolve(K[free][:, free].tocsc(), f[free])
    v_sup = np.mean([u[2 * nid(i, 0) + 1] for i in sup])
    v_load = -(np.mean([u[2 * nid(i, top) + 1] for i in load_nodes]) - v_sup)
    v_mid_bottom = -(u[2 * nid(0, 0) + 1] - u[2 * nid(ic, 0) + 1])
    F = 2 * P_half
    I = b * h**3 / 12
    E_app = F * L**3 / (48 * I * v_load)
    E_app_mid = F * L**3 / (48 * I * v_mid_bottom)
    timo = 1 / (1 + 2.4 * (1 + nu) * (h / L) ** 2) - 1
    return E_app / E - 1, E_app_mid / E - 1, timo, len(xs) * len(ys)


if __name__ == "__main__":
    for fine in (0.05, 0.025):
        r = run(fine=fine)
        print(f"fine {fine}: crosshead(roller, a=0.1mm) {r[0]*100:+.2f}%  midspan-bottom(deflectometer) {r[1]*100:+.2f}%  "
              f"Timoshenko {r[2]*100:+.2f}%  nodes {r[3]}")
    for Lh in (10, 16, 20, 32):
        for a in (0.05, 0.1, 0.2):
            r = run(L=4.0 * Lh, a=a, fine=0.025)
            print(f"L/h {Lh} a {a}mm: crosshead {r[0]*100:+.2f}%  midspan-bottom {r[1]*100:+.2f}%  Timoshenko {r[2]*100:+.2f}%")
