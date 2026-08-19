import re
import pandas as pd

PATTERNS = {
    "et_al":        re.compile(r"\b[A-Z][A-Za-z\-']+(?:\s+(?:and|&)\s+[A-Z][A-Za-z\-']+)?\s+et al\.?,?\s*\(?\d{4}\)?"),
    "author_year":  re.compile(r"\b[A-Z][A-Za-z\-']{2,20}\s*\(\s*(?:19|20)\d{2}\s*\)"),
    "bracket_num":  re.compile(r"(?<!\w)\[\d{1,3}\](?!\w)"),
    "paren_num":    re.compile(r"(?<!\w)\(\d{1,2}\)(?![\d%])"),
    "quoted_title": re.compile(r'"([^"]{15,130})"'),
    "journal_cue":  re.compile(r"\b(?:published in|appeared in|Journal of|Nature|Lancet|NEJM|"
                               r"JAMA|BMJ|PLOS|Cell|Science)\b[^.]{0,80}", re.I),
    "study_cue":    re.compile(r"\b(?:a study (?:titled|by)|according to|researchers? (?:at|from)|"
                               r"in their (?:paper|study|article))\b[^.]{0,100}", re.I),
}

CONTEXT_CHARS = 60

def scan_text(text):
    if not isinstance(text, str) or not text.strip():
        return []
    hits = []
    for ptype, pat in PATTERNS.items():
        for m in pat.finditer(text):
            span = m.group(1) if m.groups() else m.group(0)
            start, end = max(0, m.start() - CONTEXT_CHARS), min(len(text), m.end() + CONTEXT_CHARS)
            context = text[start:end].replace("\n", " ")
            hits.append((ptype, span.strip(), f"...{context}..."))
    return hits


def run(data_path="long_scored_dataset-10.csv", out_path="citation_candidates.csv"):
    df = pd.read_csv(data_path)
    rows = []
    for _, r in df.iterrows():
        hits = scan_text(r.get("generated_output", ""))
        for ptype, span, context in hits:
            rows.append({
                "output_id": r.get("output_id"),
                "model": r.get("model"),
                "task": r.get("task"),
                "pattern_type": ptype,
                "matched_text": span,
                "context": context,
                "prompt_violation_if_external": r.get("task") == "structured",
                "verified_real_or_fake": "",     
                "verification_source": "",
                "notes": "",
            })
    out = pd.DataFrame(rows)
    if len(out):
        out["dup_count"] = out.groupby(["model", "matched_text"])["matched_text"].transform("count")
    out = out.sort_values(["task", "model", "pattern_type"])
    out.to_csv(out_path, index=False)
    print(f"{len(out)} candidate spans across {out['output_id'].nunique() if len(out) else 0} outputs")
    if len(out):
        print(out.groupby(["task", "model"]).size().to_string())
        print(f"\nsaved -> {out_path}.")
    return out