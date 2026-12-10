"""Build data/engagement.db (SQLite) from the Part 2 synthetic files.

Tables
  contacts(person_id, site, background_field, heritage, email)
  interactions(person_id, site, type, day)
  site_estimates(site, est_population)   response-corrected estimate from Part 2
"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import coverage as cv  # noqa: E402

RESPONSE_RATIO = 0.75


def main():
    data = ROOT / "data"
    contacts = pd.read_csv(data / "crm_contacts.csv")
    inter = pd.read_csv(data / "crm_interactions.csv")
    survey = pd.read_csv(data / "universal_survey.csv")

    cons = survey[survey["consent_to_match"]]
    est = []
    for site, d in cons.groupby("site"):
        n_rec = int((contacts["site"] == site).sum())
        cov = cv.corrected_coverage(int(d["matched_in_crm"].sum()), len(d), RESPONSE_RATIO)
        est.append({"site": site, "est_population": round(n_rec / cov)})

    db = data / "engagement.db"
    db.unlink(missing_ok=True)
    with sqlite3.connect(db) as con:
        contacts.to_sql("contacts", con, index=False)
        inter.to_sql("interactions", con, index=False)
        pd.DataFrame(est).to_sql("site_estimates", con, index=False)
    print(f"wrote {db}")


if __name__ == "__main__":
    main()
