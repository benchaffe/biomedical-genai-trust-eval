import pandas as pd
from datetime import datetime

pts = pd.read_csv("../synthea/output/csv/patients.csv")
pts["AGE"] = (pd.Timestamp("2026-01-01") - pd.to_datetime(pts["BIRTHDATE"])).dt.days // 365

demo = pts[["Id", "AGE", "GENDER", "RACE", "ETHNICITY", "MARITAL",
            "HEALTHCARE_EXPENSES", "HEALTHCARE_COVERAGE", "INCOME"]].copy()

demo = demo.rename(columns={
    "Id": "SEQN_SYN", "AGE": "AGEYR_S", "GENDER": "SEX_S", "RACE": "RACE_S",
    "ETHNICITY": "ETH_S", "MARITAL": "MARSTA_S",
    "HEALTHCARE_EXPENSES": "HCEXP_S", "HEALTHCARE_COVERAGE": "HCCOV_S", "INCOME": "INC_S",
})
demo.to_csv("synth_demo_raw.csv", index=False)

obs = pd.read_csv("../synthea/output/csv/observations.csv", low_memory=False)
bp = obs[obs["DESCRIPTION"].isin(["Systolic Blood Pressure", "Diastolic Blood Pressure"])].copy()
bp["VALUE"] = pd.to_numeric(bp["VALUE"], errors="coerce")
bp = bp.dropna(subset=["VALUE"])
bp["DATE"] = pd.to_datetime(bp["DATE"])
bp["rn"] = bp.sort_values("DATE").groupby(["PATIENT", "DESCRIPTION"]).cumcount() + 1
bp = bp[bp["rn"] <= 3]
wide = bp.pivot_table(index="PATIENT", columns=["DESCRIPTION", "rn"], values="VALUE")
wide.columns = [f"{'SY' if d.startswith('Sys') else 'DI'}{n}_SYN" for d, n in wide.columns]
wide = wide.reset_index().rename(columns={"PATIENT": "SEQN_SYN"})
wide.to_csv("synth_bp_raw.csv", index=False)

print(demo.shape, wide.shape)

import pandas as pd
demo = pd.read_csv("synth_demo_raw.csv")
bp   = pd.read_csv("synth_bp_raw.csv")

combined = demo.merge(bp, on="SEQN_SYN", how="left")
combined.to_csv("synth_combined_raw.csv", index=False)
print(combined.shape)