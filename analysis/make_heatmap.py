import sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

COLMAP = {
    "summac":         ["summac_conv_mean"],
    "bertscore":      ["bertscore_f1_mean"],
    "faithfulness":   ["faithfulness_score_mean"],
    "overclaiming":   ["overclaiming_score_gated", "overclaiming_score_mean"],
    "uncertainty":    ["uncertainty_score_gated", "uncertainty_score_mean"],
    "methods_limits": ["methods_limitations_score_mean"],
}
AUTO  = ["summac", "bertscore"]
TRUST = ["faithfulness", "overclaiming", "uncertainty", "methods_limits"]
LABEL = {"faithfulness": "Faithfulness", "overclaiming": "Overclaiming",
         "uncertainty": "Uncertainty", "methods_limits": "Methods & limitations",
         "summac": "SummaC", "bertscore": "BERTScore"}

GROUPS = [("AUTOMATED METRICS", AUTO, "#7b6a4e"),
          ("TRUST RUBRIC", TRUST, "#2c4a7c")]

def load_scorecard(path="scorecard.csv"):
    try:
        sc = pd.read_csv(path)
    except FileNotFoundError:
        print(f"[warn] {path} not found")
        return None

    out = sc[["task", "model"]].copy()
    missing = []
    for short, candidates in COLMAP.items():
        col = next((c for c in candidates if c in sc.columns), None)
        if col is None:
            missing.append(short)
            out[short] = np.nan
        else:
            out[short] = pd.to_numeric(sc[col], errors="coerce")
    if missing:
        print(f"[warn] not in scorecard.csv, rows will be blank: {missing}")
    print(f"loaded {path}: {len(out)} cells | {out.model.nunique()} models "
          f"| tasks: {sorted(out.task.unique())}")
    return out


def build(df=None, out="scorecard_heatmap.png", path="scorecard.csv"):
    if df is None:
        df = load_scorecard(path)
    df = df.dropna(subset=["task", "model"]).copy()
    rows = [r for r in AUTO + TRUST if df[r].notna().any()]
    trust_avail = [t for t in TRUST if t in rows]
    order = (df.groupby("model")[trust_avail].mean().mean(axis=1).sort_values(ascending=False).index.tolist())
    tasks = [t for t in ["structured", "lay"] if t in set(df.task)] or sorted(df.task.unique())
    df["col"] = df["model"] + "\n" + df["task"]
    cols = [f"{m}\n{t}" for t in tasks for m in order if f"{m}\n{t}" in set(df.col)]
    M = df.set_index("col").loc[cols, rows].T

    N = M.copy()
    for r in rows:
        N.loc[r] = M.loc[r] if r in AUTO else (M.loc[r] - 1) / 4.0
    spread = N.max(axis=1) - N.min(axis=1)

    blocks = [(lab, [r for r in grp if r in rows], colr) for lab, grp, colr in GROUPS]
    blocks = [b for b in blocks if b[1]]

    cmap = LinearSegmentedColormap.from_list("tw", ["#f4f1ea", "#c9d6e8", "#5a7fb8", "#28406b"])
    fig = plt.figure(figsize=(11.5, 0.62 * len(rows) + 1.5 + 0.35 * len(blocks)))
    gs = fig.add_gridspec(len(blocks), 1, height_ratios=[len(b[1]) for b in blocks], hspace=0.28)

    axes, im = [], None
    for bi, (label, brows, colr) in enumerate(blocks):
        ax = fig.add_subplot(gs[bi], sharex=axes[0] if axes else None)
        axes.append(ax)
        im = ax.imshow(N.loc[brows].values, cmap=cmap, aspect="auto", vmin=0, vmax=1)
 
        ax.set_yticks(range(len(brows)))
        ax.set_yticklabels([LABEL[r] for r in brows], fontsize=10)
 
        for i, r in enumerate(brows):
            for j, c in enumerate(cols):
                v = M.loc[r, c]
                if v != v:
                    continue
                ax.text(j, i, f"{v:.2f}" if r in AUTO else f"{v:.1f}",
                        ha="center", va="center", fontsize=9,
                        color="white" if N.loc[r, c] > .55 else "#25303f")
            ax.text(len(cols) - 0.35, i, f"spread {spread[r]*100:4.0f}pp",
                    ha="left", va="center", fontsize=8.5,
                    color="#b5523f" if spread[r] < .15 else "#2c4a7c", weight="bold")
 
        if len(tasks) > 1:
            ax.axvline(len(cols) / len(tasks) - 0.5, color="white", lw=3)
 
        ax.set_title(label, loc="left", fontsize=9.5, weight="bold", color=colr, pad=5)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0)
        if bi < len(blocks) - 1:
            ax.tick_params(labelbottom=False)
 
    axes[-1].set_xticks(range(len(cols)))
    axes[-1].set_xticklabels(cols, fontsize=9)
    axes[0].set_xlim(-0.5, len(cols) + 1.4)
 
    fig.subplots_adjust(left=0.148, right=0.965, top=0.875, bottom=0.115)
    cb = fig.colorbar(im, ax=axes, fraction=.016, pad=.012, shrink=0.72)
    cb.set_label("% of measure scale", fontsize=8)
    cb.ax.tick_params(labelsize=8)
 
    fig.suptitle("Automated metrics do not track trustworthiness among functional models",
                 fontsize=12.5, weight="bold", x=0.012, ha="left", y=0.982)
    fig.text(0.012, 0.928, "Every measure on a common scale (% of its own range)",
             fontsize=10, ha="left", color="#4a5766")
 
    fig.savefig(out, dpi=300, facecolor="white")
    print("saved", out)
    return M