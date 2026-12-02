import json, sys, glob
rows = []
for f in sorted(glob.glob("b1_*.jsonl")) + sys.argv[1:]:
    for l in open(f):
        try:
            rows.append(json.loads(l))
        except Exception:
            pass
rows.sort(key=lambda d: (d["cfg"], d["model"], str(d["n"]), d["variant"]))
for d in rows:
    ps = d.get("per_stage_med", {})
    print(f'{d["cfg"]:<22}{d["model"]:<14}{str(d["n"]):<6}{d["variant"]:<12} E {d["E"][0]:.2f}/{d["E"][1]:.2f}({d["E_signed_med"]:+.2f}) '
          f'Ed {d["E_direct"][0]:.2f}/{d["E_direct"][1]:.2f} ' +
          (f'tab {d["tab"][0]:.2f}/{d["tab"][1]:.2f} Jr {d["Jr_med"]:.3f}/{d["Jr_max"]:.3f} ' if "tab" in d else "") +
          (f'dmu {d["dmu"][0]:.4f}/{d["dmu"][1]:.4f} ' if "dmu" in d else "") +
          f'ev {d["evals_med"]:.0f} ' + " ".join(f"{k[:2]}{v:.0f}" for k, v in ps.items()) + f' j{d["final_joint"]} t{d["t_med"]:.1f}')
