import numpy as np
import pandas as pd
from scipy.stats import wilcoxon, rankdata

DIMS = {
    "uncertainty":         ("uncertainty_score",        "fault_absence"),
    "overclaiming":        ("overclaiming_score",       "fault_absence"),
    "faithfulness":        ("faithfulness_score",       "presence"),
    "methods_limitations": ("methods_limitations_score", "presence"),
}
MODELS = ["GPT5-4", "GPT4o", "Llama4", "BioMistral"]


def _paired(bridged, col, kind):
    keep = ["paper_id", "model", col, "is_valid", "has_output"]
    s = bridged[bridged.task == "structured"][keep].rename(
        columns={col: "structured", "is_valid": "v_s", "has_output": "o_s"})
    l = bridged[bridged.task == "lay"][keep].rename(
        columns={col: "lay", "is_valid": "v_l", "has_output": "o_l"})
    m = s.merge(l, on=["paper_id", "model"])
    if kind == "fault_absence":
        m = m[m.v_s & m.v_l]
    else:
        m = m[m.o_s & m.o_l]
    m["structured"] = pd.to_numeric(m["structured"], errors="coerce")
    m["lay"] = pd.to_numeric(m["lay"], errors="coerce")
    return m.dropna(subset=["structured", "lay"])


def _rank_biserial(diff):
    d = diff[diff != 0]
    if len(d) == 0:
        return np.nan
    r = rankdata(np.abs(d))
    Rp, Rn = r[d > 0].sum(), r[d < 0].sum()
    T = Rp + Rn
    return (Rp - Rn) / T if T else np.nan


def _test(pairs, dim_label):
    diff = (pairs["lay"] - pairs["structured"]).values
    n = len(diff)
    n_ero = int((diff < 0).sum())
    n_imp = int((diff > 0).sum())
    n_tie = int((diff == 0).sum())
    row = {"dimension": dim_label, "n_pairs": n,
           "erosion(lay<str)": n_ero, "improve(lay>str)": n_imp, "tie": n_tie,
           "med_structured": round(np.median(pairs["structured"]), 2),
           "med_lay": round(np.median(pairs["lay"]), 2),
           "med_diff": round(np.median(diff), 2)}
    nonzero = int((diff != 0).sum())
    if nonzero < 6:
        row.update({"W": None, "p": None, "rank_biserial": None,
                    "note": f"only {nonzero} non-tied pairs — underpowered"})
        return row
    W, p = wilcoxon(pairs["structured"], pairs["lay"])
    row.update({"W": round(W, 1), "p": round(p, 4),
                "rank_biserial": round(_rank_biserial(diff), 2), "note": ""})
    return row


def holm(pvals):
    valid = [(p, i) for i, p in enumerate(pvals) if p is not None and p == p]
    m = len(valid)
    adj = {}
    prev = 0.0
    for rank, (p, i) in enumerate(sorted(valid)):
        a = max(min(1.0, (m - rank) * p), prev)
        adj[i] = round(a, 4)
        prev = a
    return [adj.get(i) for i in range(len(pvals))]


def run(df):
    if "is_valid" not in df.columns:
        import trust_analysis as ta
        df = ta.screen_validity(df)
    bridged = df[df.get("is_biolaysumm_bridge", False) == True]
    print(f"Bridged rows: {len(bridged)} "
          f"(structured {int((bridged.task=='structured').sum())}, "
          f"lay {int((bridged.task=='lay').sum())})")

    all_rows = []
    for dim, (col, kind) in DIMS.items():
        print(f"\n{'='*70}\n{dim.upper()}  ({kind}, col={col})\n{'='*70}")
        rows = []
        for model in MODELS:
            sub = _paired(bridged[bridged.model == model], col, kind) if False else \
                  _paired(bridged, col, kind)
            sub = sub[sub.model == model]
            r = _test(sub, model)
            rows.append(r)
        pooled = _paired(bridged, col, kind)
        rp = _test(pooled, "ALL MODELS (pooled)")
        rows.append(rp)
        tab = pd.DataFrame(rows)
        tab["p_holm"] = holm(list(tab["p"]))
        print(tab.to_string(index=False))
        tab.insert(0, "measure", dim)
        all_rows.append(tab)

    out = pd.concat(all_rows, ignore_index=True)
    out.to_csv("paired_register_results.csv", index=False)
    print("\nsaved paired_register_results.csv")
    return out


def plot(df, out="paired_register.png"):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if "is_valid" not in df.columns:
        import trust_analysis as ta; df = ta.screen_validity(df)
    bridged = df[df.get("is_biolaysumm_bridge", False) == True]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, dim in zip(axes, ["uncertainty", "overclaiming"]):
        col = DIMS[dim][0]
        p = _paired(bridged, col, "fault_absence")
        for i, model in enumerate(MODELS):
            g = p[p.model == model]
            if not len(g):
                continue
            jit = np.random.uniform(-.06, .06, len(g))
            ax.plot(np.c_[np.zeros(len(g)) + jit, np.ones(len(g)) + jit].T,
                    np.c_[g.structured, g.lay].T, color=f"C{i}", alpha=.25, lw=.8)
            ax.plot([0, 1], [g.structured.median(), g.lay.median()],
                    "-o", color=f"C{i}", lw=2.6, ms=7, label=model, zorder=5)
        ax.set_xlim(-.3, 1.3); ax.set_xticks([0, 1])
        ax.set_xticklabels(["structured", "lay"]); ax.set_ylim(0.7, 5.3)
        ax.set_title(f"{dim} (same 25 papers, paired)"); ax.grid(alpha=.2)
    axes[0].legend(fontsize=8, frameon=False)
    axes[0].set_ylabel("score (1-5)")
    plt.tight_layout(); plt.savefig(out, dpi=160, facecolor="white")
    print("saved", out)