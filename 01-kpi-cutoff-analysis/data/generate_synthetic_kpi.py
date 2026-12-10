"""
Generate the synthetic KPI submission log used in this project.

The original 2018 export contained the names and individual results of real
interns and managers, so it is not published. This script builds a synthetic
stand-in that preserves only what the analysis needs:

  - the same submission dates (how many rows landed on each day)
  - the same program-level totals inside each reporting window, so the three
    cutoff totals reproduce exactly: 521 (Apr 24), 654 (Apr 30), 755 (May 5)

Everything else is invented: intern IDs, states, and every individual value.

Run:  python generate_synthetic_kpi.py   ->  writes synthetic_kpi_submissions.csv
"""
import numpy as np
import pandas as pd

rng = np.random.default_rng(2018)

# Rows submitted per date in the original log (structure only, no people).
ROWS_PER_DATE = {
    "2018-04-10": 15, "2018-04-17": 9, "2018-04-24": 10, "2018-04-29": 4,
    "2018-04-30": 4, "2018-05-01": 2, "2018-05-02": 1, "2018-05-03": 1,
    "2018-05-05": 3, "2018-05-10": 7, "2018-05-16": 2, "2018-05-19": 1,
    "2018-05-21": 5, "2018-05-29": 5,
}

# Program total inside each reporting window, from the original log.
WINDOW_TOTALS = [
    ("2018-01-01", "2018-04-24", 521),  # through the official cutoff
    ("2018-04-25", "2018-04-30", 133),  # 654 through calendar month-end
    ("2018-05-01", "2018-05-05", 101),  # 755 through the late-submission window
    ("2018-05-06", "2018-05-31", 444),  # remainder of the log (1,199 in total)
]

STATES = ["California", "Texas", "New York", "Mississippi", "Utah",
          "North Carolina", "Colorado", "Maryland"]
N_INTERNS = 28


def build() -> pd.DataFrame:
    rows = []
    for date, n in ROWS_PER_DATE.items():
        rows += [{"date": pd.Timestamp(date)} for _ in range(n)]
    df = pd.DataFrame(rows)

    interns = [f"I{i:02d}" for i in range(1, N_INTERNS + 1)]
    home_state = {i: rng.choice(STATES) for i in interns}
    df["intern_id"] = rng.choice(interns, size=len(df))
    df["assigned_state"] = df["intern_id"].map(home_state)

    # Draw skewed raw values, then scale each window to hit its exact total.
    df["kpi"] = 0
    for start, end, target in WINDOW_TOTALS:
        mask = df["date"].between(start, end)
        raw = rng.gamma(shape=1.6, scale=10.0, size=mask.sum()) + 1
        scaled = raw / raw.sum() * target
        vals = np.floor(scaled).astype(int)
        # Hand out the rounding remainder to the largest fractional parts.
        short = target - vals.sum()
        vals[np.argsort(-(scaled - vals))[:short]] += 1
        df.loc[mask, "kpi"] = vals

    return df.sort_values(["date", "intern_id"]).reset_index(drop=True)


if __name__ == "__main__":
    out = build()
    for label, cutoff in [("Apr 24", "2018-04-24"), ("Apr 30", "2018-04-30"), ("May 5", "2018-05-05")]:
        print(f"Total through {label}: {out.loc[out.date <= cutoff, 'kpi'].sum()}")
    out.to_csv("synthetic_kpi_submissions.csv", index=False, date_format="%Y-%m-%d")
    print(f"Wrote {len(out)} rows for {out.intern_id.nunique()} synthetic interns.")
