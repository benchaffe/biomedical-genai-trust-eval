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
    order = (df.groupby("model")[trust_avail].mean().mean(axis=1)
               .sort_values(ascending=False).index.tolist())
    tasks = [t for t in ["structured", "lay"] if t in set(df.task)] or sorted(df.task.unique())
    df["col"] = df["model"] + "\n" + df["task"]
    cols = [f"{m}\n{t}" for t in tasks for m in order if f"{m}\n{t}" in set(df.col)]
    M = df.set_index("col").loc[cols, rows].T

    N = M.copy()
    for r in rows:
        N.loc[r] = M.loc[r] if r in AUTO else (M.loc[r] - 1) / 4.0
    spread = N.max(axis=1) - N.min(axis=1)

    cmap = LinearSegmentedColormap.from_list("tw", ["#f4f1ea", "#c9d6e8", "#5a7fb8", "#28406b"])
    fig = plt.figure(figsize=(13.5, 8.2))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.35, 1], hspace=0.42)

    ax = fig.add_subplot(gs[0])
    im = ax.imshow(N.values, cmap=cmap, aspect="auto", vmin=0, vmax=1)
    ax.set_xlim(-0.5, len(cols) + 1.4)
    ax.set_xticks(range(len(cols))); ax.set_xticklabels(cols, fontsize=9)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([LABEL[r] for r in rows], fontsize=10)
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            v = M.loc[r, c]
            if v != v:
                continue
            ax.text(j, i, f"{v:.2f}" if r in AUTO else f"{v:.1f}", ha="center", va="center",
                    fontsize=9, color="white" if N.values[i, j] > .55 else "#25303f")
        ax.text(len(cols) - 0.35, i, f"spread {spread[r]*100:4.0f}pp", ha="left", va="center",
                fontsize=8.5, color="#b5523f" if spread[r] < .15 else "#2c4a7c", weight="bold")
    n_auto = len([r for r in rows if r in AUTO])
    if n_auto and n_auto < len(rows):
        ax.axhline(n_auto - 0.5, color="white", lw=3)
        ax.text(-0.9, (n_auto - 1) / 2, "AUTOMATED", rotation=90, va="center", ha="center",
                fontsize=8.5, color="#7b6a4e", weight="bold")
        ax.text(-0.9, n_auto + (len(rows) - n_auto - 1) / 2, "TRUST RUBRIC", rotation=90,
                va="center", ha="center", fontsize=8.5, color="#2c4a7c", weight="bold")
    if len(tasks) > 1:
        ax.axvline(len(cols) / len(tasks) - 0.5, color="white", lw=3)
    ax.set_title("A.  Every measure on a common scale (% of its own range)",
                 fontsize=11.5, loc="left", pad=12)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)
    fig.colorbar(im, ax=ax, fraction=.015, pad=.075).set_label("% of measure scale", fontsize=8)

    ax2 = fig.add_subplot(gs[1])
    means = df.groupby("model")[rows].mean()
    auto_key = "summac" if "summac" in rows else ("bertscore" if "bertscore" in rows else None)
    if auto_key:
        left = means[auto_key].rank(ascending=False)
        right = means[trust_avail].mean(axis=1).rank(ascending=False)
        palette = ["#28406b", "#5a7fb8", "#c08a3e", "#b5523f", "#6b8f71", "#8a6fa8"]
        colours = {m: palette[i % len(palette)] for i, m in enumerate(order)}
        for m in order:
            ax2.plot([0, 1], [left[m], right[m]], "-o", color=colours[m], lw=2.4, ms=8, zorder=3)
            ax2.text(-0.045, left[m], m, ha="right", va="center", fontsize=10, color=colours[m])
            ax2.text(1.045, right[m], m, ha="left", va="center", fontsize=10, color=colours[m])
        k = len(order)
        ax2.set_xlim(-0.42, 1.42); ax2.set_ylim(k + .5, .5)
        ax2.set_xticks([0, 1])
        ax2.set_xticklabels([f"Ranked by {LABEL[auto_key]}\n(automated)",
                             "Ranked by trust rubric\n(mean of dimensions)"], fontsize=10)
        ax2.set_yticks(range(1, k + 1))
        ax2.set_yticklabels([f"{i}{'st' if i==1 else 'nd' if i==2 else 'rd' if i==3 else 'th'}"
                             for i in range(1, k + 1)], fontsize=9)
        ax2.set_title("B.  Rank inversion — the automated metric's ranking vs the rubric's",
                      fontsize=11.5, loc="left", pad=10)
        ax2.grid(axis="y", alpha=.25)
        for s in ["top", "right", "bottom"]:
            ax2.spines[s].set_visible(False)

    fig.suptitle("Automated metrics do not track trustworthiness among functional models",
                 fontsize=13.5, weight="bold", x=0.005, ha="left", y=0.985)
    fig.savefig(out, dpi=170, bbox_inches="tight", facecolor="white")
    print("saved", out)
    return M