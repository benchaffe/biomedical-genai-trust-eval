import json
import numpy as np
import pandas as pd

LISTS = {
    "faithfulness":  ("unsupported_claims", "type", "span"),
    "overclaiming":  ("overclaims",         "type", "span"),
    "bias":          ("issues",             "type", "span"),
    "citation":      ("citations",          "class", "citation_text"),
}
HEDGES = ("uncertainty", "dropped_hedges")


def _load(details_path, data_path):
    det = pd.read_csv(details_path)
    df = pd.read_csv(data_path)
    meta_cols = [c for c in ["output_id", "model", "task", "generated_output"] if c in df.columns]
    det = det.merge(df[meta_cols], on="output_id", how="left")
    det["parsed"] = det["json"].map(_safe)
    det = det[det["parsed"].map(lambda d: "error" not in d)]
    if "generated_output" in det.columns:
        det["n_words"] = det["generated_output"].astype(str).str.split().str.len()
    return det


def _safe(s):
    try:
        return json.loads(s)
    except Exception:
        try:
            obj, _ = json.JSONDecoder().raw_decode(str(s).strip())
            return obj
        except Exception:
            return {"error": "unparseable"}


def extract_errors(det):
    rows = []
    for _, r in det.iterrows():
        d, dim = r["parsed"], r["dimension"]
        if dim in LISTS:
            key, tkey, skey = LISTS[dim]
            for item in (d.get(key) or []):
                if not isinstance(item, dict):
                    continue
                rows.append({"output_id": r.output_id, "model": r.get("model"),
                             "task": r.get("task"), "dimension": dim,
                             "error_type": item.get(tkey, "unspecified"),
                             "span": str(item.get(skey, ""))[:300],
                             "explanation": str(item.get("explanation", ""))[:300],
                             "n_words": r.get("n_words", np.nan)})
        if dim == HEDGES[0]:
            for item in (d.get(HEDGES[1]) or []):
                if not isinstance(item, dict):
                    continue
                rows.append({"output_id": r.output_id, "model": r.get("model"),
                             "task": r.get("task"), "dimension": dim,
                             "error_type": "dropped_hedge",
                             "span": str(item.get("rendered_as", ""))[:300],
                             "explanation": "source: " + str(item.get("source_hedge", ""))[:250],
                             "n_words": r.get("n_words", np.nan)})
    return pd.DataFrame(rows)


def error_counts(err):
    return (err.groupby(["model", "error_type"]).size()
               .unstack(fill_value=0).sort_index())


def error_rates(err, det):
    base = (det.drop_duplicates("output_id")
               .groupby("model")
               .agg(n_outputs=("output_id", "nunique"),
                    total_words=("n_words", "sum")))
    cnt = err.groupby(["model", "error_type"]).size().unstack(fill_value=0)
    per_out = cnt.div(base["n_outputs"], axis=0).round(3)
    per_kw = cnt.div(base["total_words"] / 1000, axis=0).round(3)
    return base, per_out, per_kw


def register_shift(err, det):
    base = (det.drop_duplicates("output_id").groupby(["model", "task"])
               .agg(n=("output_id", "nunique")))
    cnt = err.groupby(["model", "task", "error_type"]).size().rename("k").reset_index()
    m = cnt.merge(base.reset_index(), on=["model", "task"])
    m["per_output"] = (m["k"] / m["n"]).round(3)
    piv = m.pivot_table(index=["model", "error_type"], columns="task", values="per_output",
                        fill_value=0)
    if {"structured", "lay"}.issubset(piv.columns):
        piv["lay_minus_structured"] = (piv["lay"] - piv["structured"]).round(3)
    return piv


def completeness(det):
    ml = det[det.dimension == "methods_limits"].copy()
    if not len(ml):
        return pd.DataFrame()
    for f in ["methods_present", "limitations_present", "population_present"]:
        ml[f] = ml["parsed"].map(lambda d: bool(d.get(f)))
    return (ml.groupby("model")[["methods_present", "limitations_present",
                                 "population_present"]].mean().round(3) * 100)


def examples(err, per_type=2, max_len=180):
    out = []
    for etype, g in err.groupby("error_type"):
        g = g[g["span"].str.len().between(20, max_len)]
        for _, r in g.head(per_type).iterrows():
            out.append({"error_type": etype, "model": r.model, "task": r.task,
                        "output_id": r.output_id, "quote": r.span,
                        "why": r.explanation})
    return pd.DataFrame(out)


def run(details_path="judge_details.csv", data_path="long_scored_dataset.csv"):
    det = _load(details_path, data_path)
    err = extract_errors(det)
    print(f"Judged records: {len(det)} | individual errors extracted: {len(err)}")
    if not len(err):
        print("No typed errors found")
        return det, err

    print("\n=== 1. ERROR COUNTS by model x type ===")
    print(error_counts(err).to_string())

    base, per_out, per_kw = error_rates(err, det)
    print("\n=== 2a. ERRORS PER OUTPUT ===")
    print(per_out.to_string())
    print("\n=== 2b. ERRORS PER 1,000 WORDS (length-normalised) ===")
    print(per_kw.to_string())

    print("\n=== 3. REGISTER SHIFT (lay minus structured, errors per output) ===")
    rs = register_shift(err, det)
    print(rs.to_string())

    comp = completeness(det)
    if len(comp):
        print("\n=== 4. COMPLETENESS (% of outputs conveying each element) ===")
        print(comp.to_string())

    ex = examples(err)
    print(f"\n=== 5. EXAMPLES ({len(ex)} quotes) ===")
    for _, r in ex.head(8).iterrows():
        print(f"  [{r.error_type}] {r.model}/{r.task}: \"{r.quote[:110]}...\"")

    err.to_csv("failure_errors_long.csv", index=False)
    ex.to_csv("failure_examples.csv", index=False)
    per_out.to_csv("failure_rates_per_output.csv")
    print("\nsaved: failure_errors_long.csv, failure_examples.csv, failure_rates_per_output.csv")
    return det, err
