import numpy as np
import pandas as pd

DIMS = {
    "faithfulness":        "faithfulness_score",
    "overclaiming":        "overclaiming_score",
    "uncertainty":         "uncertainty_score",
    "methods_limitations": "methods_limitations_score",
    "bias":                "bias_framing_score",
}
FAULT_ABSENCE = {"overclaiming", "uncertainty", "bias"}


def make_validation_sample(df, n_per_cell=4, n_hard=8, seed=42,
                           out_sheet="human_scoring_sheet.csv",
                           out_key="human_scoring_KEY.csv"):
    if "is_valid" not in df.columns:
        raise ValueError("Run screen_validity(df) first (from trust_analysis).")
    present = df[df["has_output"]].copy()

    base = present.groupby(["task", "model"]).sample(n=n_per_cell, random_state=seed)

    rest = present[~present.output_id.isin(base.output_id)]
    hard_parts = []
    deg = rest[~rest.is_valid]
    if len(deg):
        hard_parts.append(deg.sample(n=min(n_hard // 2, len(deg)), random_state=seed))
    if "summac_conv" in rest.columns and rest["summac_conv"].notna().any():
        low = rest[rest.is_valid].nsmallest(n_hard // 2, "summac_conv")
        hard_parts.append(low)

    sample = pd.concat([base] + hard_parts).drop_duplicates("output_id")
    sample = sample.sample(frac=1, random_state=seed).reset_index(drop=True)
    sample["blind_id"] = [f"S{i+1:03d}" for i in range(len(sample))]

    key = sample[["blind_id", "output_id", "model", "task", "is_valid", "degeneracy_type"]]
    key.to_csv(out_key, index=False)

    sheet = sample[["blind_id", "task", "source_text", "generated_output"]].copy()
    for c in ["h_faithfulness", "h_overclaiming", "h_uncertainty",
              "h_methods_limitations", "h_bias", "h_notes"]:
        sheet[c] = ""
    sheet.to_csv(out_sheet, index=False)

    print(f"Wrote {out_sheet} ({len(sheet)} outputs to score) and {out_key}.")
    print("Coverage (model x task):")
    print(key.groupby(["task", "model"]).size().unstack(fill_value=0))
    print("Includes degenerate:", int((~key.is_valid).sum()), "| valid:", int(key.is_valid.sum()))
    return sheet, key


def judge_human_agreement(sheet_filled, key, judged_df):
    from scipy.stats import spearmanr
    from sklearn.metrics import cohen_kappa_score

    h = sheet_filled.merge(key[["blind_id", "output_id", "is_valid"]], on="blind_id")
    m = h.merge(judged_df, on="output_id", suffixes=("", "_j"))

    rows = []
    for name, col in DIMS.items():
        hcol = "h_" + name
        if hcol not in m.columns or col not in m.columns:
            continue
        d = m[[hcol, col, "is_valid"]].copy()
        d[hcol] = pd.to_numeric(d[hcol], errors="coerce")
        d[col] = pd.to_numeric(d[col], errors="coerce")
        if name in FAULT_ABSENCE:
            d = d[d["is_valid"]]
        d = d.dropna(subset=[hcol, col])
        if len(d) < 3:
            rows.append({"dimension": name, "n": len(d), "note": "too few scored"})
            continue
        rho, p = spearmanr(d[hcol], d[col])
        qwk = cohen_kappa_score(d[hcol].round().astype(int), d[col].round().astype(int),
                                weights="quadratic", labels=[1, 2, 3, 4, 5])
        within1 = float((abs(d[hcol] - d[col]) <= 1).mean())
        bias = float((d[col] - d[hcol]).mean())
        rows.append({"dimension": name, "n": len(d),
                     "spearman": round(rho, 2), "p": round(p, 3),
                     "QWK": round(qwk, 2), "within1": round(within1, 2),
                     "judge_minus_human": round(bias, 2),
                     "verdict": "SCALE" if (rho >= 0.6 and qwk >= 0.6) else "revise/keep-human"})
    return pd.DataFrame(rows)