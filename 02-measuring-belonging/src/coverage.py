"""Helpers for the coverage audit: who is missing from the engagement records?"""
import numpy as np
import pandas as pd

PLACEHOLDERS = {"unknown", "n/a", "na", "-", "tbd", "none", ""}
SUBSTANTIVE = {"event", "one_on_one", "small_group"}


# --------------------------------------------------------------------------
# Layer 1: field completeness (is the data we have clean?)
# --------------------------------------------------------------------------
def completeness(df: pd.DataFrame, field: str, by=None) -> pd.DataFrame:
    """Share of records that are blank, placeholder, or usable for one field."""
    v = df[field]
    is_blank = v.isna()
    is_placeholder = ~is_blank & v.astype(str).str.strip().str.lower().isin(PLACEHOLDERS)
    frame = pd.DataFrame({"blank": is_blank, "placeholder": is_placeholder})
    if by is not None:
        frame[by] = df[by].values
        g = frame.groupby(by)
        out = g[["blank", "placeholder"]].mean()
        out["records"] = g.size()
    else:
        out = frame[["blank", "placeholder"]].mean().to_frame().T
        out["records"] = len(frame)
    out["usable"] = 1 - out["blank"] - out["placeholder"]
    return out


# --------------------------------------------------------------------------
# Layer 2: population coverage (is the data we have complete?)
# --------------------------------------------------------------------------
def wilson(k, n, z=1.96):
    """Wilson score interval for a proportion."""
    if n == 0:
        return np.nan, np.nan, np.nan
    p = k / n
    denom = 1 + z ** 2 / n
    centre = (p + z ** 2 / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z ** 2 / (4 * n ** 2)) / denom
    return p, centre - half, centre + half


def chapman(n_records: int, n_survey: int, matched: int):
    """Chapman's capture-recapture estimate of total population, with a 95% CI.

    n_records: people in the engagement records
    n_survey:  survey respondents who consented to matching
    matched:   of those, how many were found in the records
    Assumes being surveyed is independent of being recorded. The notebook
    shows what happens when that assumption is broken.
    """
    N = (n_records + 1) * (n_survey + 1) / (matched + 1) - 1
    var = ((n_records + 1) * (n_survey + 1) * (n_records - matched) * (n_survey - matched)
           / ((matched + 1) ** 2 * (matched + 2)))
    se = np.sqrt(var)
    return N, N - 1.96 * se, N + 1.96 * se


def corrected_coverage(matched, n_survey, response_ratio):
    """Coverage adjusted for differential response.

    response_ratio = response rate of people NOT in the records divided by the
    response rate of people who ARE. 1.0 means no bias. Below 1 means the
    unrecorded are under-represented among respondents, so raw coverage is too high.
    """
    unmatched = n_survey - matched
    return matched / (matched + unmatched / response_ratio)


# --------------------------------------------------------------------------
# Layer 3: KPI integrity
# --------------------------------------------------------------------------
def reach_kpi(contacts, interactions, substantive_only=True):
    """Per site: recorded people with at least one interaction, and the CRM count."""
    it = interactions
    if substantive_only:
        it = it[it["type"].isin(SUBSTANTIVE)]
    reached = it.groupby("site")["person_id"].nunique().rename("reached")
    known = contacts.groupby("site").size().rename("known")
    return pd.concat([reached, known], axis=1).fillna(0)


def low_touch_flags(interactions, k_mad=3.0, min_gap=0.10):
    """Flag sites whose share of low-touch interaction types is an outlier.

    A site is flagged when its share exceeds the network median by more than
    k_mad robust spreads (MAD), with a floor of min_gap so a network where most
    sites log zero light-touch contacts doesn't flag tiny differences.
    """
    share = (interactions.assign(low=~interactions["type"].isin(SUBSTANTIVE))
             .groupby("site")["low"].mean().rename("low_touch_share"))
    med = share.median()
    mad = (share - med).abs().median() * 1.4826
    threshold = max(k_mad * mad, min_gap)
    gap = share - med
    return pd.DataFrame({"low_touch_share": share, "pts_above_median": gap,
                         "flag": gap > threshold})
