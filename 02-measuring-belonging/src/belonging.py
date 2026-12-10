"""Scoring and analysis helpers for the segmented belonging score demo."""
import numpy as np
import pandas as pd

BOND_ITEMS = ["bond_1", "bond_2", "bond_3"]
BRIDGE_ITEMS = ["bridge_1", "bridge_2", "bridge_3"]
SCALES = {"bonding": BOND_ITEMS, "bridging": BRIDGE_ITEMS}

MIN_REPORT_N = 30   # below this a cell is suppressed
CAUTION_N = 50      # 30-49 is reported with a caution flag


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------
def score(df: pd.DataFrame, scale_min=1, scale_max=7) -> pd.DataFrame:
    """Add 0-100 bonding, bridging, and (for comparison only) composite scores."""
    out = df.copy()
    for name, items in SCALES.items():
        out[name] = (out[items].mean(axis=1) - scale_min) / (scale_max - scale_min) * 100
    out["composite"] = out[["bonding", "bridging"]].mean(axis=1)
    return out


def cronbach_alpha(items: pd.DataFrame) -> float:
    k = items.shape[1]
    item_var = items.var(axis=0, ddof=1).sum()
    total_var = items.sum(axis=1).var(ddof=1)
    return k / (k - 1) * (1 - item_var / total_var)


# --------------------------------------------------------------------------
# Segmented summaries with small-cell rules
# --------------------------------------------------------------------------
def cell_summary(df, by, value, min_n=MIN_REPORT_N, caution_n=CAUTION_N):
    """Mean, n and SE per cell, with suppression and caution flags.

    n counts distinct people, not responses, so one frequent responder
    can't make a cell look bigger than it is.
    """
    person = df.groupby(by + ["member_id"], observed=True)[value].mean().reset_index()
    g = person.groupby(by, observed=True)[value]
    out = pd.DataFrame({"n": g.size(), "mean": g.mean(), "sd": g.std(ddof=1)}).reset_index()
    out["se"] = out["sd"] / np.sqrt(out["n"])
    out["status"] = np.select(
        [out["n"] < min_n, out["n"] < caution_n], ["suppressed", "caution"], "ok")
    out["reported_mean"] = out["mean"].where(out["status"] != "suppressed")
    return out


def shrink_cells(cells: pd.DataFrame, parent_col: str) -> pd.DataFrame:
    """Empirical-Bayes partial pooling: pull each cell toward its parent group.

    Small cells borrow strength from the parent; large cells barely move.
    weight = between_var / (between_var + se^2)
    """
    out = cells.copy()
    parent_mean = out.groupby(parent_col)["mean"].transform(
        lambda s: np.average(s, weights=out.loc[s.index, "n"]))
    between_var = max(np.var(out["mean"] - parent_mean, ddof=1) - np.mean(out["se"] ** 2), 1e-6)
    out["weight"] = between_var / (between_var + out["se"] ** 2)
    out["shrunk_mean"] = out["weight"] * out["mean"] + (1 - out["weight"]) * parent_mean
    return out


def gap_report(cells: pd.DataFrame, value="reported_mean") -> dict:
    """Max-minus-min gap across reportable cells: the number to show a board."""
    ok = cells.dropna(subset=[value])
    hi, lo = ok.loc[ok[value].idxmax()], ok.loc[ok[value].idxmin()]
    return {"gap": hi[value] - lo[value], "highest": hi, "lowest": lo}


# --------------------------------------------------------------------------
# Event study: separate the shock from the trend
# --------------------------------------------------------------------------
def _fit_and_abnormal(monthly: pd.DataFrame, event_month: int):
    pre = monthly[monthly["month"] < event_month]
    slope, intercept = np.polyfit(pre["month"], pre["value"], 1, w=np.sqrt(pre["n"]))
    post = monthly[monthly["month"] >= event_month]
    predicted = intercept + slope * post["month"]
    abnormal = post["value"] - predicted
    return np.average(abnormal, weights=post["n"]), slope


def event_study(df, value, group, event_month, n_boot=300, seed=7):
    """Abnormal score = observed - what the pre-event trend predicted.

    The event months are never used to fit the baseline (otherwise the model
    'learns' the shock as normal and the abnormal score shrinks toward zero).
    CIs come from a member-level cluster bootstrap.
    """
    rng = np.random.default_rng(seed)
    results = []
    for g, d in df.groupby(group, observed=True):
        def monthly_of(frame):
            m = frame.groupby("month")[value].agg(["mean", "size"]).reset_index()
            return m.rename(columns={"mean": "value", "size": "n"})

        est, slope = _fit_and_abnormal(monthly_of(d), event_month)
        ids = d["member_id"].unique()
        by_id = {i: x for i, x in d.groupby("member_id")}
        boots = []
        for _ in range(n_boot):
            sample = rng.choice(ids, size=len(ids), replace=True)
            bd = pd.concat([by_id[i] for i in sample], ignore_index=True)
            boots.append(_fit_and_abnormal(monthly_of(bd), event_month)[0])
        lo, hi = np.percentile(boots, [2.5, 97.5])
        results.append({group: g, "scale": value, "abnormal": est,
                        "ci_low": lo, "ci_high": hi, "pre_trend_slope": slope,
                        "people": len(ids)})
    return pd.DataFrame(results)
