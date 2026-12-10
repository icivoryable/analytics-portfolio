"""
Synthetic data for the coverage audit (project 2).

Everything is made up. The script creates a "true" population of community members
at 12 fictional sites, then records only some of them in an engagement CRM. Who gets
recorded depends on background, which is the problem the audit has to detect.

Outputs (data/):
  coverage_truth.csv        the full population. Used ONLY to validate estimates;
                            in real life nobody has this file.
  crm_contacts.csv          what the CRM knows (one row per recorded person)
  crm_interactions.csv      logged interactions for recorded people
  universal_survey.csv      an all-member survey sample with consent-based matching
  coverage_planted.json     the planted truth
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 1923
SITES = [f"Site {chr(65 + i)}" for i in range(12)]
SEGMENTS = ["Day school alum", "Supplementary school",
            "No formal Jewish education", "Jew by choice"]
YEAR_DAYS = 365

# Probability of ever being recorded in the CRM, by background (log-odds)
RECORD_LOGIT = {"Day school alum": 1.6, "Supplementary school": 0.6,
                "No formal Jewish education": -0.9, "Jew by choice": -1.1}
HERITAGE_LOGIT = {"Ashkenazi": 0.0, "Sephardi/Mizrahi": -0.4, "Mixed/Other": -0.6}
GAMING_SITE = "Site G"     # logs email opens as interactions
SURVEY_SAMPLE = 0.30       # share of all members invited to the universal survey
CONSENT_TO_MATCH = 0.75


def logistic(x):
    return 1 / (1 + np.exp(-x))


def main(out=Path(__file__).resolve().parents[1] / "data"):
    rng = np.random.default_rng(SEED)
    out.mkdir(parents=True, exist_ok=True)

    # ---- True population -------------------------------------------------
    rows = []
    pid = 1
    for i, site in enumerate(SITES):
        size = int(rng.integers(350, 1500))
        # Sites differ in background mix: some draw far fewer day-school alumni
        mix = rng.dirichlet([6, 5, 4 + i % 4 * 1.5, 2 + i % 3])
        seg = rng.choice(SEGMENTS, size, p=mix)
        her = rng.choice(list(HERITAGE_LOGIT), size, p=[0.7, 0.18, 0.12])
        site_outreach = rng.normal(0, 0.35)
        p_rec = logistic(np.vectorize(RECORD_LOGIT.get)(seg)
                         + np.vectorize(HERITAGE_LOGIT.get)(her) + site_outreach)
        for s, h, p in zip(seg, her, p_rec):
            rows.append({"person_id": pid, "site": site, "segment": s, "heritage": h,
                         "p_record": p, "in_crm": rng.random() < p})
            pid += 1
    truth = pd.DataFrame(rows)

    # ---- CRM contacts (with messy fields) --------------------------------
    crm = truth[truth["in_crm"]].copy()
    # Less-engaged backgrounds have worse field completeness
    miss = crm["segment"].map({"Day school alum": 0.04, "Supplementary school": 0.08,
                               "No formal Jewish education": 0.30, "Jew by choice": 0.38})
    crm["background_field"] = crm["segment"]
    blank = rng.random(len(crm)) < miss
    placeholder = (~blank) & (rng.random(len(crm)) < miss / 2)
    crm.loc[blank, "background_field"] = np.nan
    crm.loc[placeholder, "background_field"] = rng.choice(["Unknown", "N/A", "-"], placeholder.sum())
    crm["email"] = np.where(rng.random(len(crm)) < miss * 0.6, np.nan,
                            "member" + crm["person_id"].astype(str) + "@example.org")
    crm_out = crm[["person_id", "site", "background_field", "heritage", "email"]]

    # ---- Interactions ----------------------------------------------------
    lam = crm["segment"].map({"Day school alum": 5.0, "Supplementary school": 3.0,
                              "No formal Jewish education": 1.4, "Jew by choice": 1.6})
    irows = []
    for (_, r), l in zip(crm.iterrows(), lam):
        n = rng.poisson(l)
        types = rng.choice(["event", "one_on_one", "small_group"], n, p=[0.6, 0.15, 0.25])
        for t in types:
            irows.append((r["person_id"], r["site"], t, int(rng.integers(1, YEAR_DAYS))))
        if r["site"] == GAMING_SITE:                    # email opens logged as touches
            for _ in range(rng.poisson(4)):
                irows.append((r["person_id"], r["site"], "email_open",
                              int(rng.integers(1, YEAR_DAYS))))
    inter = pd.DataFrame(irows, columns=["person_id", "site", "type", "day"])

    # ---- Universal survey with consent-based matching --------------------
    invited = truth[rng.random(len(truth)) < SURVEY_SAMPLE].copy()
    # People the CRM already knows are a bit more likely to respond (realistic bias)
    p_resp = np.where(invited["in_crm"], 0.45, 0.33)
    resp = invited[rng.random(len(invited)) < p_resp].copy()
    resp["consent_to_match"] = rng.random(len(resp)) < CONSENT_TO_MATCH
    resp["matched_in_crm"] = np.where(resp["consent_to_match"], resp["in_crm"], np.nan)
    survey = resp[["person_id", "site", "segment", "heritage",
                   "consent_to_match", "matched_in_crm"]].rename(
        columns={"segment": "self_reported_background"})
    survey["person_id"] = np.where(survey["consent_to_match"], survey["person_id"], np.nan)

    planted = {
        "record_logit": RECORD_LOGIT, "heritage_logit": HERITAGE_LOGIT,
        "gaming_site": GAMING_SITE, "survey_sample": SURVEY_SAMPLE,
        "response_rate_in_crm": 0.45, "response_rate_not_in_crm": 0.33,
        "consent_to_match": CONSENT_TO_MATCH,
    }
    truth.to_csv(out / "coverage_truth.csv", index=False)
    crm_out.to_csv(out / "crm_contacts.csv", index=False)
    inter.to_csv(out / "crm_interactions.csv", index=False)
    survey.to_csv(out / "universal_survey.csv", index=False)
    (out / "coverage_planted.json").write_text(json.dumps(planted, indent=2))
    print(f"population {len(truth):,} | in CRM {len(crm_out):,} "
          f"({len(crm_out) / len(truth):.0%}) | interactions {len(inter):,} | "
          f"survey responses {len(survey):,}")


if __name__ == "__main__":
    main()
