import numpy as np
import pandas as pd
from scipy.stats import spearmanr

AUTOMATED = ["summac_conv", "bertscore_f1", "rougeL_f1"]
JUDGE = ["faithfulness_score", "overclaiming_score", "uncertainty_score",
         "methods_limitations_score"]


def _rho(x, y):
    d = pd.DataFrame({"x": x, "y": y}).dropna()
    n = len(d)
    if n < 8:
        return np.nan, np.nan, n, "too few"
    if d.x.nunique() < 2 or d.y.nunique() < 2:
        return np.nan, np.nan, n, "no variance"
    r, p = spearmanr(d.x, d.y)
    note = "low variance" if min(d.x.nunique(), d.y.nunique()) < 3 else ""
    return r, p, n, note


def bootstrap_ci(x, y, n_boot=2000, seed=0):
    d = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(d) < 10:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    rs = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(d), len(d))
        s = d.iloc[idx]
        if s.x.nunique() > 2 and s.y.nunique() > 2:
            rs.append(spearmanr(s.x, s.y)[0])
    if not rs:
        return (np.nan, np.nan)
    return (round(np.percentile(rs, 2.5), 2), round(np.percentile(rs, 97.5), 2))


def ceiling_report(df, cols):
    rows = []
    for c in cols:
        if c not in df.columns:
            continue
        s = pd.to_numeric(df[c], errors="coerce").dropna()
        if not len(s):
            continue
        top = float((s >= s.max() - 1e-9).mean())
        rows.append({"measure": c, "n": len(s), "mean": round(s.mean(), 3),
                     "sd": round(s.std(), 3),
                     "pct_at_max": round(100 * top, 1)})
    return pd.DataFrame(rows)


def run(df):
    valid = df[(df.get("has_output", True) == True) & (df.get("is_valid", True) == True)].copy()
    for c in AUTOMATED + JUDGE:
        if c in valid.columns:
            valid[c] = pd.to_numeric(valid[c], errors="coerce")

    print(f"Valid outputs analysed: {len(valid)}")

    print("\n=== 1. POOLED: automated metric vs judge faithfulness ===")
    rows = []
    for a in AUTOMATED:
        if a not in valid.columns or valid[a].notna().sum() < 10:
            continue
        r, p, n, note = _rho(valid[a], valid["faithfulness_score"])
        lo, hi = bootstrap_ci(valid[a], valid["faithfulness_score"])
        rows.append({"metric": a, "n": n, "rho": round(r, 2), "p": round(p, 4),
                     "CI95": f"[{lo}, {hi}]", "flag": note})
    pooled = pd.DataFrame(rows)
    print(pooled.to_string(index=False))

    print("\n=== 2. WITHIN TASK ===")
    rows = []
    for task, g in valid.groupby("task"):
        for a in AUTOMATED:
            if a not in g.columns or g[a].notna().sum() < 10:
                continue
            r, p, n, note = _rho(g[a], g["faithfulness_score"])
            rows.append({"task": task, "metric": a, "n": n,
                         "rho": round(r, 2), "p": round(p, 4), "flag": note})
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n=== 3. WITHIN MODEL ===")
    rows = []
    for (task, model), g in valid.groupby(["task", "model"]):
        r, p, n, note = _rho(g["summac_conv"], g["faithfulness_score"])
        rows.append({"task": task, "model": model, "n": n,
                     "rho": round(r, 2) if r == r else None,
                     "p": round(p, 3) if p == p else None, "flag": note})
    wm = pd.DataFrame(rows)
    print(wm.to_string(index=False))
    if wm["rho"].notna().any():
        print(f"  mean within-model rho: {wm['rho'].mean():.2f}")

    print("\n=== 4. EXCLUDING BioMistral ===")
    nb = valid[valid.model != "BioMistral"]
    for a in AUTOMATED:
        if a not in nb.columns or nb[a].notna().sum() < 10:
            continue
        r, p, n, note = _rho(nb[a], nb["faithfulness_score"])
        print(f"  {a:14s} rho={r:+.2f} p={p:.3f} (n={n}) {note}")

    print("\n=== 5. Automated metrics vs ALL judge dimensions (pooled) ===")
    rows = []
    for a in AUTOMATED:
        if a not in valid.columns or valid[a].notna().sum() < 10:
            continue
        rec = {"metric": a}
        for j in JUDGE:
            if j in valid.columns:
                r, p, n, _ = _rho(valid[a], valid[j])
                rec[j.replace("_score", "")] = round(r, 2) if r == r else None
        rows.append(rec)
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n=== 6. RANK DIVERGENCE: how each measure ranks the models ===")
    ranks = {}
    for measure in ["summac_conv", "bertscore_f1", "faithfulness_score",
                    "uncertainty_score", "methods_limitations_score"]:
        if measure in valid.columns and valid[measure].notna().any():
            m = valid.groupby("model")[measure].mean().sort_values(ascending=False)
            ranks[measure] = list(m.index)
    for k, v in ranks.items():
        print(f"  {k:26s} {' > '.join(v)}")

    print("\n=== 7. CEILING / FLOOR CHECK ===")
    print(ceiling_report(valid, AUTOMATED + JUDGE).to_string(index=False))

    return valid

def make_plot(valid, out="metric_gap.png"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, a in zip(axes, ["summac_conv", "bertscore_f1"]):
        if a not in valid.columns:
            continue
        for model, g in valid.groupby("model"):
            ax.scatter(g[a], g["faithfulness_score"] + np.random.uniform(-.12, .12, len(g)),
                       s=16, alpha=.65, label=model)
        r, p, n, _ = _rho(valid[a], valid["faithfulness_score"])
        ax.set_xlabel(a)
        ax.set_ylabel("judge faithfulness (1-5, jittered)")
        ax.set_title(f"{a} vs judge faithfulness\nSpearman rho = {r:+.2f} (n={n})")
        ax.grid(alpha=.25)
    axes[0].legend(fontsize=8, frameon=False)
    plt.tight_layout()
    plt.savefig(out, dpi=160)
    print(f"\nsaved {out}")