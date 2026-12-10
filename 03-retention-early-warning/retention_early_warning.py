"""
retention_early_warning.py

Gradient-boosted early-warning model for attrition, built so that the number
it hands a decision-maker is defensible.

Pipeline:
    1. Temporal split (never random -- attrition data is time-ordered)
    2. Leakage guard
    3. LightGBM fit with early stopping
    4. Post-hoc calibration  -- required before any thresholding
    5. Calibration diagnostics (Brier, ECE, reliability curve)
    6. Decision Curve Analysis, bootstrapped
    7. Budget-derived threshold (lambda), not an assumed one
    8. Coverage table + abstention -- score only where calibrated
    9. Break-even efficacy instead of a headline ROI

UNIT switch: set UNIT = "team" to move the decision unit off individuals.
Everything downstream is unchanged; only the aggregation differs.

Run:  python retention_early_warning.py
"""

from __future__ import annotations

import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
try:
    from sklearn.exceptions import ConvergenceWarning
    warnings.filterwarnings("ignore", category=ConvergenceWarning)
except ImportError:
    pass
RNG = np.random.default_rng(42)

try:
    import lightgbm as lgb
    HAVE_LGB = True
except ImportError:
    from sklearn.ensemble import HistGradientBoostingClassifier
    HAVE_LGB = False

# =============================================================================
# CONFIG
# =============================================================================
UNIT = "employee"          # "employee" | "team"
OUTCOME = "left_next_90d"
TIME_COL = "snapshot_month"

# Economics. These four numbers drive the result far more than the model does.
COST_OF_EXIT = 75_000.0    # fully loaded replacement cost
COST_OF_ACTION = 250.0     # cost of one intervention
ADDRESSABLE = 0.45         # share of exits any intervention could prevent
ANNUAL_LICENCE = 250_000.0 # your price

INTERVENTION_BUDGET = 300  # how many units you can actually act on per cycle
N_BOOT = 500

# Direction of effect on exit risk that theory commits you to, per feature.
#   +1 = risk can only rise with the feature, -1 = only fall, 0 = unconstrained.
# Constrain ONLY where you would defend the direction to a reviewer. Leave
# anything genuinely non-monotone (tenure has a known first-year bump) at 0.
MONOTONE = {
    "accommodation_sla_days": +1,   # a slower fix cannot make people stay
    "overtime_hours":         +1,
    "psych_safety":           -1,
    "comp_ratio_z":           -1,   # relative pay
    "calendar_fragmentation":  0,   # plausible +1, but evidence is thinner
    "tenure_months":           0,   # non-monotone by design
    "energy_balance":         -1,   # work giving back more than it costs
    "share_negative_energy":  +1,   # team level: share for whom work costs more
    "headcount":               0,   # team size: legitimate feature, no committed direction
}

# Person-period files give long-tenure stayers more rows than early leavers.
# Weighting each person to equal total weight is an OPTION, not a default:
# the unweighted person-period likelihood is already the correct one for a
# discrete-time hazard, and weighting changes the estimand. On the demo data it
# left AUC unchanged and worsened calibration. Turn it on only if the
# comparison table below shows it helping on YOUR data.
WEIGHT_BY_PERSON = False

# ---- Team mode: economics, aligned with the break-even calculator -----------
TEAM_FIX_COST = 2_500.0      # cost to fix one team
TEAM_BUDGET = 8              # teams you can fix per cycle
PLANNING_EFFICACY = 0.15     # planning prior, most-likely value. Replace with a
                             # measured estimate from your stepped-wedge rollout.
TEAM_ADDRESSABLE = 0.40      # share of exits a team fix could reach
VALUE_HORIZON_WINDOWS = 1    # outcome windows the fix gets credit for.
                             # Conservative; raise only with evidence it persists.
MIN_CELL = 10                # below this headcount, observed rates are pooled,
                             # never shown: a small team's rate identifies people
ENV_FLAG_RATIO = 1.25        # environment flag: predicted rate >= 1.25x org rate

# ---- Energy balance: a psychosocial HAZARD indicator, never a wellness score --
# Measured individually, reported only as team averages and tail shares.
USE_ENERGY_BALANCE = True
SURROGATE_EXPOSURES = ["accommodation_sla_days", "overtime_hours", "psych_safety"]
SURROGATE_PRIMARY = "accommodation_sla_days"   # the exposure your fix targets
SURROGATE_BOOT = 200         # cluster-bootstrap reps (resampling teams)
PTE_USABLE = 0.50            # lower 90% bound of PTE must clear this to use
                             # energy balance to evaluate interventions
PTE_PARTIAL = 0.25           # point estimate above this -> secondary outcome only

# Features that must never be present -- recorded at or after the outcome.
LEAKY = {"exit_interview_done", "offboarding_ticket", "final_paycheck",
         "termination_date", "replacement_req_opened", "notice_given"}


# =============================================================================
# 0. DEMO DATA  (replace load_data() with your own extract)
# =============================================================================
def load_data(n_emp: int = 5000, n_months: int = 24) -> pd.DataFrame:
    """Panel: one row per employee-month. Non-linear, threshold-driven risk."""
    team = RNG.integers(0, 120, n_emp)
    team_meeting_load = RNG.gamma(4, 1.6, 120)          # team-level defect
    team_accom_sla = RNG.gamma(2.2, 9.0, 120)           # days to resolve
    person_eb = RNG.normal(0, 0.4, n_emp)                # stable person component
    # DEMO ONLY: a hidden share of people under-report strain. Never a feature,
    # never exported; it exists to show why self-report understates drain.
    suppresses = RNG.random(n_emp) < 0.15

    rows = []
    for m in range(n_months):
        ot = np.clip(RNG.gamma(2.0, 4.5, n_emp) + 0.8 * team_meeting_load[team], 0, 80)
        tenure = np.clip(RNG.lognormal(3.3, 0.8, n_emp) + m, 1, None)
        psych = np.clip(RNG.normal(6.4, 1.7, n_emp) - 0.09 * team_meeting_load[team], 1, 10)
        sla = team_accom_sla[team] + RNG.normal(0, 4, n_emp)
        frag = np.clip(RNG.beta(2, 5, n_emp) + 0.02 * team_meeting_load[team], 0, 1)
        comp = RNG.normal(0, 1, n_emp)

        # Energy balance: what work gives back minus what it costs.
        # Negative = costs exceed returns. Driven partly by the environment.
        eb_true = (person_eb - 0.025 * (ot - 35) - 0.015 * (sla - 20)
                   + 0.18 * (psych - 6.4) - 0.8 * (frag - 0.3)
                   + RNG.normal(0, 0.35, n_emp))
        eb_reported = (np.where(suppresses, 0.35 * eb_true + 0.30, eb_true)
                       + RNG.normal(0, 0.10, n_emp))

        # Threshold effects, not smooth slopes. Part of the environment's effect
        # on exits runs THROUGH energy balance -- which is what makes it a
        # candidate surrogate rather than a guaranteed one.
        logit = (-1.15 - 0.60 * eb_true
                 + 0.090 * np.maximum(ot - 45, 0)        # cliff at 45h
                 + 0.055 * np.maximum(sla - 30, 0)       # cliff at 30 days
                 - 0.30 * psych
                 + 1.60 * frag
                 - 0.30 * comp
                 - 0.014 * np.minimum(tenure, 60)
                 + 0.55 * ((tenure > 10) & (tenure < 22)))  # 1-yr window
        p = 1 / (1 + np.exp(-logit))
        rows.append(pd.DataFrame({
            "emp_id": np.arange(n_emp), "team_id": team, TIME_COL: m,
            "overtime_hours": ot, "tenure_months": tenure,
            "psych_safety": psych, "accommodation_sla_days": sla,
            "calendar_fragmentation": frag, "comp_ratio_z": comp,
            "energy_balance": eb_reported,
            "_true_energy_balance": eb_true,          # demo ground truth
            "_suppresses_reporting": suppresses,     # demo ground truth
            OUTCOME: RNG.binomial(1, p),
        }))
    df = pd.concat(rows, ignore_index=True).sort_values(["emp_id", TIME_COL])

    # A valid person-period file: people enter at hire and leave at their event.
    hire = RNG.integers(0, n_months - 4, n_emp)             # hiring continues,
                                                            # so teams replenish
    df = df[df[TIME_COL] >= hire[df["emp_id"].values]]
    prior = df.groupby("emp_id")[OUTCOME].cumsum() - df[OUTCOME]
    return df[prior == 0].reset_index(drop=True)            # stop after exit


# =============================================================================
# 1-2. SPLIT + LEAKAGE GUARD
# =============================================================================
def temporal_split(df, train_frac=0.6, cal_frac=0.2):
    """Train / calibrate / test in time order. A calibration slice the model
    never saw is non-negotiable -- calibrating on training data is circular."""
    months = np.sort(df[TIME_COL].unique())
    i, j = int(len(months) * train_frac), int(len(months) * (train_frac + cal_frac))
    return (df[df[TIME_COL] <= months[i]],
            df[(df[TIME_COL] > months[i]) & (df[TIME_COL] <= months[j])],
            df[df[TIME_COL] > months[j]])


def leakage_guard(features):
    bad = LEAKY.intersection(features)
    if bad:
        raise ValueError(f"Post-outcome features present: {sorted(bad)}")
    return sorted(features)


# =============================================================================
# 3-4. FIT + CALIBRATE
# =============================================================================
def monotone_vector(feats, use=True):
    return [MONOTONE.get(f, 0) if use else 0 for f in feats]


def person_weights(ids):
    """1 / rows-per-person, rescaled to mean 1."""
    counts = pd.Series(ids).map(pd.Series(ids).value_counts()).values
    w = 1.0 / counts
    return w * len(w) / w.sum()


def fit_model(Xtr, ytr, Xcal, ycal, feats, constrain=True, weights=None):
    mono = monotone_vector(feats, constrain)
    if HAVE_LGB:
        base = lgb.LGBMClassifier(
            n_estimators=600, learning_rate=0.04, num_leaves=31,
            min_child_samples=40, subsample=0.8, subsample_freq=1,
            colsample_bytree=0.8, reg_lambda=1.0, verbose=-1, random_state=42,
            monotone_constraints=mono,
            monotone_constraints_method="advanced")
        base.fit(Xtr, ytr, sample_weight=weights,
                 eval_set=[(Xcal, ycal)], eval_metric="auc",
                 callbacks=[lgb.early_stopping(50, verbose=False)])
    else:
        base = HistGradientBoostingClassifier(
            max_iter=400, learning_rate=0.05, min_samples_leaf=40,
            monotonic_cst=mono, early_stopping=True,
            random_state=42).fit(Xtr, ytr, sample_weight=weights)

    # Isotonic on the held-out slice. Raw GBM scores are not probabilities.
    # sklearn >= 1.6 replaced cv="prefit" with FrozenEstimator.
    try:
        from sklearn.frozen import FrozenEstimator
        cal = CalibratedClassifierCV(FrozenEstimator(base), method="isotonic")
    except ImportError:
        cal = CalibratedClassifierCV(base, method="isotonic", cv="prefit")
    cal.fit(Xcal, ycal)
    return base, cal


def monotone_violations(model, X, feats, n_rows=200, n_grid=25):
    """Share of individual response curves that move the WRONG way.

    Sweeps each constrained feature across its 5th-95th percentile while
    holding every other feature at a sampled row's values (ICE curves).
    A properly constrained model should score 0% on every feature.
    """
    idx = RNG.choice(len(X), size=min(n_rows, len(X)), replace=False)
    base = X[idx]
    out = {}
    for j, f in enumerate(feats):
        d = MONOTONE.get(f, 0)
        if d == 0:
            continue
        grid = np.quantile(X[:, j], np.linspace(0.05, 0.95, n_grid))
        Z = np.repeat(base, n_grid, axis=0)
        Z[:, j] = np.tile(grid, len(base))
        curves = model.predict_proba(Z)[:, 1].reshape(len(base), n_grid)
        steps = np.diff(curves, axis=1) * d          # negative = wrong way
        out[f] = float((steps < -1e-9).any(axis=1).mean())
    return out


def ece(y, p, bins=10):
    """Expected calibration error."""
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    edges[0], edges[-1] = -np.inf, np.inf
    idx = np.digitize(p, edges[1:-1])
    return sum(
        (m.sum() / len(y)) * abs(y[m].mean() - p[m].mean())
        for b in range(bins) if (m := idx == b).sum() > 0
    )


# =============================================================================
# 6. DECISION CURVE ANALYSIS
# =============================================================================
def net_benefit(y, p, thresholds):
    """NB = TP/N - (FP/N) * (pt / (1 - pt)).

    The threshold IS the cost:benefit exchange rate. Supplying an external
    cost ratio while sweeping pt is not a decision curve.
    """
    N = len(y)
    out = np.empty(len(thresholds))
    for i, pt in enumerate(thresholds):
        flag = p >= pt
        tp = np.sum(flag & (y == 1))
        fp = np.sum(flag & (y == 0))
        out[i] = tp / N - (fp / N) * (pt / (1 - pt))
    return out


def dca_with_ci(y, p, thresholds, n_boot=N_BOOT, alpha=0.10):
    model = net_benefit(y, p, thresholds)
    boot = np.empty((n_boot, len(thresholds)))
    n = len(y)
    for b in range(n_boot):
        idx = RNG.integers(0, n, n)
        boot[b] = net_benefit(y[idx], p[idx], thresholds)
    lo, hi = np.quantile(boot, [alpha / 2, 1 - alpha / 2], axis=0)

    prev = y.mean()
    treat_all = prev - (1 - prev) * (thresholds / (1 - thresholds))
    return model, lo, hi, treat_all


# =============================================================================
# 8. COVERAGE  -- where is the model entitled to speak?
# =============================================================================
def ece_noise_floor(p, n_sim=300, q=0.95):
    """ECE a PERFECTLY calibrated model would still show at this n and base
    rate, purely from sampling noise. Outcomes are simulated from the
    predictions themselves; the 95th percentile is the band's noise floor."""
    sims = [ece(RNG.binomial(1, p), p, bins=5) for _ in range(n_sim)]
    return float(np.quantile(sims, q))


def coverage_table(Xtr, Xte, y, p, n_bins=5, k=15):
    """Density decile via mean kNN distance to the training manifold.
    Sparse periphery = low support = the model should abstain, not guess."""
    sc = StandardScaler().fit(Xtr)
    nn = NearestNeighbors(n_neighbors=k).fit(sc.transform(Xtr))
    dist, _ = nn.kneighbors(sc.transform(Xte))
    sparsity = dist.mean(axis=1)

    edges = np.quantile(sparsity, np.linspace(0, 1, n_bins + 1))
    edges[0], edges[-1] = -np.inf, np.inf
    band = np.digitize(sparsity, edges[1:-1])

    rows = []
    for b in range(n_bins):
        m = band == b
        if m.sum() < 30:
            continue
        # Calibration slope: logistic regression of outcome on logit(p).
        # 1.0 == calibrated; <1 == overconfident; >1 == underconfident.
        pc = np.clip(p[m], 1e-6, 1 - 1e-6)
        lo = np.log(pc / (1 - pc)).reshape(-1, 1)
        if len(np.unique(y[m])) < 2:
            slope = np.nan
        else:
            slope = float(LogisticRegression(penalty=None, max_iter=1000)
                          .fit(lo, y[m]).coef_[0][0])
        rows.append({
            "band": ["dense core", "dense", "mid", "sparse", "periphery"][b],
            "n": int(m.sum()),
            "event_rate": round(float(y[m].mean()), 4),
            "mean_pred": round(float(p[m].mean()), 4),
            "ECE": round(float(ece(y[m], p[m], bins=5)), 4),
            "noise_floor": round(ece_noise_floor(p[m]), 4),
            "cal_slope": round(float(slope), 3),
        })
    tab = pd.DataFrame(rows)
    # Escalate only where calibration error exceeds what sampling noise alone
    # would produce for a perfectly calibrated model in that band, or where the
    # calibration slope is far from 1. A fixed cutoff escalates on noise.
    bad_ece = tab["ECE"] > tab["noise_floor"]
    bad_slope = (~tab["cal_slope"].between(0.75, 1.30)) | tab["cal_slope"].isna()
    tab["status"] = np.where(bad_ece | bad_slope, "ESCALATE (not scored)", "scored")
    return tab, band


# =============================================================================
# 9. ECONOMICS  -- break-even, not a headline multiple
# =============================================================================
def break_even_efficacy(n_flagged, n_true_at_risk_flagged):
    """Efficacy e such that value == cost. Report this, not an ROI %.

    value = e * TP * COST_OF_EXIT * ADDRESSABLE
    cost  = n_flagged * COST_OF_ACTION + ANNUAL_LICENCE
    """
    cost = n_flagged * COST_OF_ACTION + ANNUAL_LICENCE
    denom = n_true_at_risk_flagged * COST_OF_EXIT * ADDRESSABLE
    return cost / denom if denom > 0 else np.inf


def shadow_price(p_marginal):
    """Lambda: value of one more intervention slot, per unit of efficacy e.

    Marginal slot goes to a unit with risk p_marginal. Expected exits averted
    = p_marginal * ADDRESSABLE * e. So value = that * COST_OF_EXIT, against a
    cost of COST_OF_ACTION. Efficacy is unknown, so we report the coefficient
    on e and the e at which the marginal slot breaks even.
    """
    value_per_e = p_marginal * ADDRESSABLE * COST_OF_EXIT
    e_breakeven = COST_OF_ACTION / value_per_e if value_per_e > 0 else np.inf
    return value_per_e, e_breakeven


# =============================================================================
# ENERGY BALANCE: SURROGATE CHECK
# =============================================================================
def _logit(X, y):
    return LogisticRegression(penalty=None, max_iter=3000).fit(X, y)


def surrogate_check(df, feats):
    """Can energy balance stand in for exits when evaluating a fix?

    Three criteria, on training-period months only (test months untouched),
    using a linear discrete-time hazard (logistic on the person-period file):

      C1 prognostic   Energy balance predicts exit, adjusting for everything
                      else. Needs the odds ratio per SD below 1 with a 90%
                      interval that excludes 1.
      C2 responsive   Energy balance moves with the environmental exposures,
                      in the directions theory commits you to.
      C3 captures     Proportion of the exposure->exit association explained
                      by energy balance (Freedman's PTE = 1 - b_adj / b_unadj).

    Intervals come from a cluster bootstrap that resamples TEAMS, because
    teams are the unit you intervene on and rows within a team are not
    independent.
    """
    if "energy_balance" not in feats:
        return None
    months = np.sort(df[TIME_COL].unique())
    d = df[df[TIME_COL] <= months[int(len(months) * 0.8)]].reset_index(drop=True)

    cov = [f for f in feats if f != "energy_balance"]
    exp_ = [e for e in SURROGATE_EXPOSURES if e in cov]
    Z = (d[feats] - d[feats].mean()) / d[feats].std(ddof=0)
    y = d[OUTCOME].values
    Xu, Xa = Z[cov].values, Z[cov + ["energy_balance"]].values
    ie = [cov.index(e) for e in exp_]

    def fit_once(rows):
        bu = _logit(Xu[rows], y[rows]).coef_[0]
        ba = _logit(Xa[rows], y[rows]).coef_[0]
        pte = [1 - ba[i] / bu[i] if abs(bu[i]) > 1e-6 else np.nan for i in ie]
        return ba[-1], np.array(pte)

    eb_hat, pte_hat = fit_once(np.arange(len(d)))
    groups = list(d.groupby("team_id").indices.values())
    eb_b, pte_b = [], []
    for _ in range(SURROGATE_BOOT):
        pick = RNG.integers(0, len(groups), len(groups))
        rows = np.concatenate([groups[i] for i in pick])
        e_, p_ = fit_once(rows)
        eb_b.append(e_)
        pte_b.append(p_)
    eb_b, pte_b = np.array(eb_b), np.array(pte_b)

    # C2: regress energy balance on the exposures (standardised)
    A = np.column_stack([Z[cov].values, np.ones(len(d))])
    coef, *_ = np.linalg.lstsq(A, Z["energy_balance"].values, rcond=None)
    fitted = A @ coef
    r2 = 1 - np.var(Z["energy_balance"].values - fitted) / np.var(Z["energy_balance"].values)
    signs_ok = {e: np.sign(coef[cov.index(e)]) == -np.sign(MONOTONE.get(e, 0))
                for e in exp_ if MONOTONE.get(e, 0) != 0}

    or_hat = np.exp(eb_hat)
    or_lo, or_hi = np.exp(np.percentile(eb_b, [5, 95]))
    c1 = or_hi < 1
    c2 = all(signs_ok.values())

    print("\n=== ENERGY BALANCE: SURROGATE CHECK  (training months only) ===")
    print(f"  C1 prognostic   OR per SD {or_hat:.2f}  (90% CI {or_lo:.2f}-{or_hi:.2f})"
          f"   {'pass' if c1 else 'FAIL'}")
    print(f"  C2 responsive   R^2 on exposures {r2:.2f}; directions "
          f"{'as theory expects' if c2 else 'CONTRADICT theory: ' + ', '.join(k for k, v in signs_ok.items() if not v)}"
          f"   {'pass' if c2 else 'FAIL'}")
    print("  C3 captures     share of each exposure's effect on exits explained:")
    rows_out = {}
    for j, e in enumerate(exp_):
        lo, hi = np.nanpercentile(pte_b[:, j], [5, 95])
        # PTE is unreliable when the interval is wide or runs well past 1
        # (typically because the exposure's own linear effect is small).
        stable = (hi - lo) <= 0.75 and hi <= 1.25
        rows_out[e] = (pte_hat[j], lo, hi, stable)
        mark = "  <- the exposure your fix targets" if e == SURROGATE_PRIMARY else ""
        flag = "" if stable else "  [unstable]"
        print(f"      {e:<26} PTE {pte_hat[j]:>5.2f}  (90% CI {lo:>5.2f} to {hi:>5.2f}){flag}{mark}")

    def qualifies(e):
        p_, lo_, _, st_ = rows_out[e]
        return c1 and c2 and st_ and lo_ >= PTE_USABLE

    p_hat, p_lo, _, p_st = rows_out.get(SURROGATE_PRIMARY, (np.nan, np.nan, np.nan, False))
    tgt = f"fixes to {SURROGATE_PRIMARY}"
    if qualifies(SURROGATE_PRIMARY):
        verdict, use = "SURROGATE", f"usable to evaluate {tgt}; keep exits confirmatory"
    elif c1 and p_st and p_hat >= PTE_PARTIAL:
        verdict, use = "SECONDARY", (f"for {tgt}, report it as mechanism and early "
                                     "signal, but judge the fix on exits")
    else:
        verdict, use = "NOT A SURROGATE", (f"do not use it to evaluate {tgt}"
                                           + ("; it remains a valid hazard indicator" if c1 else ""))
    print(f"\n  Verdict for {SURROGATE_PRIMARY}: {verdict} -- {use}.")
    others = [e for e in exp_ if e != SURROGATE_PRIMARY and qualifies(e)]
    unstable = [e for e in exp_ if not rows_out[e][3]]
    if others:
        print(f"  Would qualify for fixes to: {', '.join(others)}.")
    if unstable:
        print(f"  Unstable, do not rely on: {', '.join(unstable)} (usually a small or")
        print("  non-linear direct effect that a linear hazard model captures poorly).")
    print("  Surrogacy is specific to the intervention: a measure can stand in for")
    print("  exits under one fix and not another.")
    print("  Caveats: PTE here is associational -- exposures were observed, not")
    print("  randomised. Re-run with the stepped-wedge rollout indicator as the")
    print("  exposure before claiming surrogacy for an intervention. PTE is also")
    print("  unstable when an exposure's own effect is small, and can leave [0, 1].")
    return {"verdict": verdict, "or": or_hat, "pte_primary": p_hat, "pte_lo": p_lo}


def demo_ground_truth(df):
    """Demo only: what the synthetic data knows and real data never will."""
    if "_true_energy_balance" not in df:
        return
    s = df["_suppresses_reporting"].astype(bool).values
    rep, tru = df["energy_balance"].values, df["_true_energy_balance"].values
    print("\n[demo only -- ground truth you will never have with real data]")
    for label, m in [("reports freely", ~s), ("under-reports strain", s)]:
        print(f"  {label:<22} truly drained {np.mean(tru[m] < 0):>4.0%}, "
              f"reported drained {np.mean(rep[m] < 0):>4.0%}, "
              f"corr(reported, true) {np.corrcoef(rep[m], tru[m])[0, 1]:.2f}")
    print("  Self-report misses most drain among those who under-report it.")
    print("  This is why the behavioural trace (touches per resolved request)")
    print("  should corroborate any self-reported energy measure.")


# =============================================================================
# TEAM MODE: EXIT RATE WITH HEADCOUNT EXPOSURE
# =============================================================================
def aggregate_team(df, feats):
    """Team-month rows. Outcome is exits / headcount, not 'anyone left'."""
    d = df.copy()
    if "energy_balance" in feats:
        d["_neg"] = (d["energy_balance"] < 0).astype(float)
    g = d.groupby(["team_id", TIME_COL])
    t = g[feats].mean()
    t["headcount"] = g.size()
    t["exits"] = g[OUTCOME].sum()
    if "energy_balance" in feats:
        t["share_negative_energy"] = g["_neg"].mean()
    t = t.reset_index()
    t["rate"] = t["exits"] / t["headcount"]
    return t


def fit_team_model(tr, cal, tfeats):
    """Binomial likelihood via cross-entropy on the rate, weighted by headcount."""
    mono = [MONOTONE.get(f, 0) for f in tfeats]
    if HAVE_LGB:
        m = lgb.LGBMRegressor(
            objective="cross_entropy", n_estimators=500, learning_rate=0.03,
            num_leaves=15, min_child_samples=20, subsample=0.8, subsample_freq=1,
            colsample_bytree=0.8, reg_lambda=1.0, verbose=-1, random_state=42,
            monotone_constraints=mono, monotone_constraints_method="advanced")
        m.fit(tr[tfeats].values, tr["rate"].values,
              sample_weight=tr["headcount"].values,
              eval_set=[(cal[tfeats].values, cal["rate"].values)],
              eval_sample_weight=[cal["headcount"].values],
              callbacks=[lgb.early_stopping(50, verbose=False)])
    else:
        from sklearn.ensemble import HistGradientBoostingRegressor
        m = HistGradientBoostingRegressor(
            loss="poisson", max_iter=400, learning_rate=0.05, min_samples_leaf=20,
            monotonic_cst=mono, random_state=42).fit(
            tr[tfeats].values, tr["rate"].values,
            sample_weight=tr["headcount"].values)
    return m


def calibrate_team(raw_cal, cal, min_exits=10):
    """Logistic recalibration: logit(calibrated) = a + b * logit(raw), fitted
    by the exact binomial likelihood (each team-month contributes its exits
    and its stayers, i.e. weighted by headcount).

    Why not isotonic: with a few hundred team-months, isotonic regression
    collapses hundreds of distinct scores into a few dozen steps, destroying
    the ranking resolution the budget decision depends on. In testing it cut
    477 distinct scores to 33. A smooth two-parameter map corrects the scale
    while preserving order. With very few exits, only the intercept is fitted.
    """
    eps = 1e-6
    lr = np.log(np.clip(raw_cal, eps, 1 - eps) / (1 - np.clip(raw_cal, eps, 1 - eps)))
    n, ex = cal["headcount"].values, cal["exits"].values
    X = np.r_[lr, lr].reshape(-1, 1)
    y = np.r_[np.ones_like(lr), np.zeros_like(lr)]
    w = np.r_[ex, n - ex].astype(float)
    n_ex = int(ex.sum())
    if n_ex >= min_exits:
        fit = LogisticRegression(penalty=None, max_iter=2000).fit(X, y, sample_weight=w)
        a, b = float(fit.intercept_[0]), float(fit.coef_[0][0])
        how = f"logistic recalibration, headcount-weighted: slope {b:.2f}, intercept {a:+.2f} ({n_ex} exits)"
    else:
        # intercept-only: a single shift in the logit (calibration-in-the-large)
        a = float(np.log(n_ex + 0.5) - np.log((n - ex).sum() + 0.5)) - float(np.average(lr, weights=n))
        b = 1.0
        how = f"intercept-only shift {a:+.2f} (only {n_ex} exits)"

    def f(raw):
        r = np.log(np.clip(raw, eps, 1 - eps) / (1 - np.clip(raw, eps, 1 - eps)))
        return 1 / (1 + np.exp(-(a + b * r)))
    return f, how


def action_threshold(headcount):
    """Rate at which fixing a team of this size breaks even."""
    return TEAM_FIX_COST / (np.maximum(headcount, 1) * TEAM_ADDRESSABLE *
                            PLANNING_EFFICACY * COST_OF_EXIT * VALUE_HORIZON_WINDOWS)


def expected_net_value(headcount, rate):
    prevented = (headcount * rate * TEAM_ADDRESSABLE * PLANNING_EFFICACY
                 * VALUE_HORIZON_WINDOWS)
    return prevented * COST_OF_EXIT - TEAM_FIX_COST


def shrink_rates(exits, n, prior):
    """Beta-binomial empirical Bayes: pull noisy small-team rates toward the
    organisation rate by an amount estimated from the data."""
    r = exits / np.maximum(n, 1)
    var_obs = np.average((r - prior) ** 2, weights=n)
    var_bin = np.average(prior * (1 - prior) / np.maximum(n, 1), weights=n)
    between = max(var_obs - var_bin, 1e-9)
    m = float(np.clip(prior * (1 - prior) / between - 1, 1, 5000))
    return (exits + m * prior) / (n + m), m


def team_band_calibration(te, n_bands=5, n_sim=300):
    """Observed vs expected exits by band of predicted rate, each band judged
    against the O/E a perfectly calibrated model would show from noise."""
    q = pd.qcut(te["pred"].rank(method="first"), n_bands, labels=False)
    rows = []
    for b in range(n_bands):
        d = te[q == b]
        E, O = float((d["pred"] * d["headcount"]).sum()), int(d["exits"].sum())
        sims = RNG.binomial(d["headcount"].values[None, :].repeat(n_sim, 0),
                            d["pred"].values[None, :].repeat(n_sim, 0)).sum(1)
        floor = float(np.quantile(np.abs(sims - E) / max(E, 1e-9), 0.95))
        oe = O / max(E, 1e-9)
        rows.append({"band": b + 1, "team_months": len(d),
                     "mean_pred": round(d["pred"].mean(), 4),
                     "expected": round(E, 1), "observed": O, "O/E": round(oe, 2),
                     "noise_+/-": round(floor, 2),
                     "status": "ok" if abs(oe - 1) <= floor else "MISCALIBRATED"})
    return pd.DataFrame(rows)


def exits_captured(te, score, k):
    """Share of each month's exits falling in the k teams ranked highest."""
    shares = []
    for _, d in te.groupby(TIME_COL):
        if d["exits"].sum() == 0:
            continue
        shares.append(d.nlargest(min(k, len(d)), score)["exits"].sum() / d["exits"].sum())
    return float(np.mean(shares))


def run_team(df, feats, surrogate):
    t = aggregate_team(df, feats)
    tfeats = feats + ["headcount"] + (["share_negative_energy"]
                                      if "share_negative_energy" in t else [])
    print(f"[unit] team-months: {len(t)}; headcount median {t['headcount'].median():.0f} "
          f"(range {t['headcount'].min()}-{t['headcount'].max()}); "
          f"org rate {t['exits'].sum() / t['headcount'].sum():.3f} per person per window")

    tr, cal, te = temporal_split(t)
    te = te.copy()
    m = fit_team_model(tr, cal, tfeats)
    raw_cal, raw_te = m.predict(cal[tfeats].values), m.predict(te[tfeats].values)
    cal_fn, how = calibrate_team(raw_cal, cal)
    te["pred_raw"], te["pred"] = raw_te, cal_fn(raw_te)
    org_rate = float(tr["exits"].sum() / tr["headcount"].sum())

    # ---- calibration ---------------------------------------------------------
    O = int(te["exits"].sum())
    print(f"\n=== TEAM CALIBRATION  ({how}) ===")
    print(f"  Observed {O} exits vs expected {(te['pred_raw'] * te['headcount']).sum():.0f} raw, "
          f"{(te['pred'] * te['headcount']).sum():.0f} calibrated")
    print(team_band_calibration(te).to_string(index=False))

    # ---- evaluation ----------------------------------------------------------
    te["expected_exits"] = te["pred"] * te["headcount"]
    te["net_value"] = expected_net_value(te["headcount"], te["pred"])
    k = TEAM_BUDGET
    teams_per_month = te.groupby(TIME_COL).size().mean()
    print(f"\n=== EXITS CAPTURED IF YOU FIX THE TOP {k} TEAMS EACH WINDOW ===")
    for label, col in [("environment: predicted rate", "pred"),
                       ("economics: expected net value", "net_value"),
                       ("oracle: realised exits (ceiling)", "exits")]:
        print(f"  {label:<36}{exits_captured(te, col, k):>6.0%}")
    print(f"  {'random teams':<36}{k / teams_per_month:>6.0%}")
    w = te.assign(ee=te["pred"] * te["headcount"]).groupby("team_id").agg(
        rate=("pred", "mean"), ee=("ee", "sum"), exits=("exits", "sum"),
        hc=("headcount", "mean"))
    w = w[w["hc"] >= MIN_CELL]
    tot = max(w["exits"].sum(), 1)
    print(f"\n  Pooled over the whole test window (teams of {MIN_CELL}+ only):")
    print(f"  {'environment: predicted rate':<36}{w.nlargest(k, 'rate')['exits'].sum() / tot:>6.0%}")
    print(f"  {'economics: expected exits':<36}{w.nlargest(k, 'ee')['exits'].sum() / tot:>6.0%}")
    print(f"  {'oracle: realised exits (ceiling)':<36}{w.nlargest(k, 'exits')['exits'].sum() / tot:>6.0%}")
    print(f"  {'random teams':<36}{k / len(w):>6.0%}")
    from scipy.stats import spearmanr
    w["real_rate"] = w["exits"] / (w["hc"] * te[TIME_COL].nunique())
    rho = spearmanr(w["rate"], w["real_rate"])[0]
    rnd, orc = k / len(w), w.nlargest(k, "exits")["exits"].sum() / tot
    got = w.nlargest(k, "ee")["exits"].sum() / tot
    print(f"\n  Ranking skill: rank correlation of predicted with realised team rate {rho:.2f}.")
    print(f"  The economic ranking achieved {(got - rnd) / max(orc - rnd, 1e-9):.0%} of the lift available")
    print("  between random choice and perfect hindsight. Capture at a small k is")
    print("  inherently noisy: even the oracle only reaches the ceiling shown.")
    print("  Ranking by rate is not built to capture exits -- it finds the worst")
    print("  environments, and bad small teams hold few exits. Capturing exits is")
    print("  the economic ranking's job. Judge a deployment over a year, not a month.")

    # ---- report: rate and expected value side by side ------------------------
    last = te[te[TIME_COL] == te[TIME_COL].max()].copy()
    window = te.groupby("team_id").agg(win_exits=("exits", "sum"),
                                       win_n=("headcount", "sum")).reset_index()
    last = last.merge(window, on="team_id", how="left")
    shrunk, strength = shrink_rates(last["win_exits"].values,
                                    last["win_n"].values, org_rate)
    last["observed_rate_shrunk"] = shrunk
    small = last["headcount"] < MIN_CELL
    last.loc[small, "observed_rate_shrunk"] = np.nan
    if "share_negative_energy" in last:
        last.loc[small, "share_negative_energy"] = np.nan
    last["action_threshold"] = action_threshold(last["headcount"])
    last["env_flag"] = last["pred"] >= ENV_FLAG_RATIO * org_rate
    last["pays_to_fix"] = last["net_value"] > 0
    last["category"] = np.select(
        [last.env_flag & last.pays_to_fix, last.env_flag & ~last.pays_to_fix,
         ~last.env_flag & last.pays_to_fix],
        ["fix: environment and economics agree",
         "environment flag, does not pay at this efficacy",
         "pays to fix, environment near average"],
        default="monitor")
    # A small team's PREDICTED rate is effectively an individual risk score.
    # Below the minimum size, nothing about the team is reported on its own.
    last.loc[small, "category"] = f"under {MIN_CELL} people: report pooled with a sibling team"
    budget_pick = last[last.pays_to_fix & ~small].nlargest(k, "net_value")["team_id"]
    last["in_budget"] = last["team_id"].isin(budget_pick)

    cols = ["team_id", "headcount", "pred", "observed_rate_shrunk",
            "share_negative_energy", "expected_exits", "action_threshold",
            "net_value", "category", "in_budget"]
    cols = [c for c in cols if c in last]
    rep = last[cols].rename(columns={"pred": "predicted_rate"}).sort_values(
        "net_value", ascending=False)
    for c in ["predicted_rate", "expected_exits", "net_value", "action_threshold"]:
        rep.loc[rep["headcount"] < MIN_CELL, c] = np.nan
    rep.to_csv("output/team_report.csv", index=False)

    print(f"\n=== TEAM REPORT  (latest window; efficacy assumed {PLANNING_EFFICACY:.0%}, "
          f"planning prior) ===")
    print(last["category"].value_counts().to_string())
    tension = last[last.category.str.startswith("environment flag")]
    if len(tension):
        print(f"\n  {len(tension)} reportable teams have environments at least "
              f"{ENV_FLAG_RATIO:.2f}x the organisation's exit rate but do not pay to fix")
        print(f"  at this efficacy. Median headcount {tension['headcount'].median():.0f}, "
              f"against {last.loc[~small, 'headcount'].median():.0f} overall: the economics favour large teams.")
        print("  Report both columns and let the buyer choose explicitly.")
    else:
        print("\n  No reportable team is environment-flagged yet uneconomic at this efficacy.")
        print("  The tension still exists below the break-even curve -- see the plot.")

    def show(frame, title):
        f = frame.copy()
        f["pred"] = (f["pred"] * 100).round(1).astype(str) + "%"
        f["action_threshold"] = (f["action_threshold"] * 100).round(1).astype(str) + "%"
        f["net_value"] = f["net_value"].map(lambda v: f"${v:,.0f}")
        keep = ["team_id", "headcount", "pred", "action_threshold", "net_value", "category"]
        print(f"\n  {title}")
        print(f[keep].rename(columns={"pred": "rate", "action_threshold": "needs",
                                      "net_value": "value"}).to_string(index=False))
    reportable = last[~small]
    show(reportable.nlargest(6, "pred"), "Worst environments (by predicted rate):")
    show(reportable.nlargest(6, "net_value"), "Best value to fix (by expected net value):")
    print(f"\n  Observed rates shrunk toward the org rate (prior strength {strength:.0f} "
          f"person-windows); teams under {MIN_CELL} people are suppressed.")
    if surrogate:
        print(f"  Energy balance surrogate status: {surrogate['verdict']}.")
    print("[saved] team_report.csv")

    # ---- plot ---------------------------------------------------------------
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    bc = team_band_calibration(te)
    lim = max(bc["expected"].max(), bc["observed"].max()) * 1.1
    ax[0].plot([0, lim], [0, lim], "k--", lw=1)
    ax[0].errorbar(bc["expected"], bc["observed"],
                   yerr=bc["noise_+/-"] * bc["expected"], fmt="o", capsize=3)
    ax[0].set(xlabel="expected exits", ylabel="observed exits",
              title="Team calibration by band (bars: noise floor)")
    colors = {"fix: environment and economics agree": "#1F7A6D",
              "environment flag, does not pay at this efficacy": "#8C3A63",
              "pays to fix, environment near average": "#D39A1C", "monitor": "#9DB3B9"}
    for cat, d in last[~small].groupby("category"):
        ax[1].scatter(d["headcount"], d["pred"] * 100, s=28, c=colors[cat], label=cat)
    ax[1].axvspan(0, MIN_CELL, color="#9DB3B9", alpha=0.18,
                  label=f"under {MIN_CELL}: not shown individually")
    hc = np.linspace(max(1, last["headcount"].min()), last["headcount"].max(), 200)
    ax[1].plot(hc, action_threshold(hc) * 100, "k-", lw=1.4, label="break-even rate")
    ax[1].axhline(ENV_FLAG_RATIO * org_rate * 100, color="k", ls=":", lw=1,
                  label="environment flag")
    ax[1].set(xlabel="headcount", ylabel="predicted exit rate per window (%)",
              title="Rate vs value: the threshold falls with team size",
              ylim=(0, max(last.loc[~small, "pred"].max() * 100 * 1.4, 1)))
    ax[1].legend(fontsize=7, loc="upper right")
    plt.tight_layout()
    plt.savefig("output/team_diagnostics.png", dpi=150)
    print("[saved] team_diagnostics.png")


# =============================================================================
# MAIN
# =============================================================================
def main():
    df = load_data()
    drop = {"emp_id", "team_id", TIME_COL, OUTCOME}
    candidates = {c for c in df.columns if c not in drop and not c.startswith("_")}
    if not USE_ENERGY_BALANCE:
        candidates.discard("energy_balance")
    feats = leakage_guard(candidates)
    print(f"[features] {feats}")

    demo_ground_truth(df)
    surrogate = surrogate_check(df, feats)

    if UNIT == "team":
        run_team(df, feats, surrogate)
    else:
        run_employee(df, feats)


# =============================================================================
# EMPLOYEE MODE
# =============================================================================
def run_employee(df, feats):
    tr, cal_df, te = temporal_split(df)
    print(f"[split] train={len(tr)}  calib={len(cal_df)}  test={len(te)}  "
          f"(test months {te[TIME_COL].min()}-{te[TIME_COL].max()})")

    Xtr, ytr = tr[feats].values, tr[OUTCOME].values
    Xcal, ycal = cal_df[feats].values, cal_df[OUTCOME].values
    Xte, yte = te[feats].values, te[OUTCOME].values

    id_col = "emp_id"
    rows_pp = tr.groupby(id_col).size()
    print(f"[panel] rows per {id_col.split('_')[0]}: median {rows_pp.median():.0f}, "
          f"range {rows_pp.min()}-{rows_pp.max()}")
    w_tr = person_weights(tr[id_col].values) if WEIGHT_BY_PERSON else None

    # ---- what each change buys ----------------------------------------------
    # Three fits on identical data. Only the configured one is carried forward.
    variants = [("baseline (no constraints, unweighted)", False, None),
                ("+ monotone constraints",               True,  None),
                ("+ constraints + person weighting",     True,
                 person_weights(tr[id_col].values))]
    print("\n=== WHAT EACH CHANGE BUYS  (held-out test months) ===")
    print(f"  {'variant':<40}{'AUC':>7}{'ECE':>9}   wrong-way curves")
    for name, con, w in variants:
        b_, c_ = fit_model(Xtr, ytr, Xcal, ycal, feats, constrain=con, weights=w)
        pv = c_.predict_proba(Xte)[:, 1]
        viol = monotone_violations(b_, Xte, feats)
        vtxt = ", ".join(f"{k.split('_')[0]} {v:.0%}" for k, v in viol.items())
        print(f"  {name:<40}{roc_auc_score(yte, pv):>7.3f}{ece(yte, pv):>9.4f}   {vtxt}")
    print("  Wrong-way curves: share of individual response curves that move")
    print("  against the committed direction. Constrained models must show 0%.")

    base, cal = fit_model(Xtr, ytr, Xcal, ycal, feats,
                          constrain=True, weights=w_tr)
    active = [f"{f} {'+' if d > 0 else '-'}" for f, d in MONOTONE.items()
              if d != 0 and f in feats]
    print(f"\n[model] constrained: {', '.join(active)}; "
          f"person weighting {'on' if WEIGHT_BY_PERSON else 'off'}")
    p_raw = (base.predict_proba(Xte)[:, 1])
    p = cal.predict_proba(Xte)[:, 1]

    # ---- 5. discrimination vs calibration -----------------------------------
    print("\n=== DISCRIMINATION ===")
    print(f"  AUC     {roc_auc_score(yte, p):.3f}")
    print(f"  PR-AUC  {average_precision_score(yte, p):.3f}  "
          f"(base rate {yte.mean():.3f})")
    print("=== CALIBRATION  (this is what licenses a threshold) ===")
    print(f"  Brier raw / calibrated : {brier_score_loss(yte, p_raw):.4f} / "
          f"{brier_score_loss(yte, p):.4f}")
    print(f"  ECE   raw / calibrated : {ece(yte, p_raw):.4f} / {ece(yte, p):.4f}")

    # ---- 7. budget-derived threshold ----------------------------------------
    k = min(INTERVENTION_BUDGET, len(p))
    order = np.argsort(-p, kind="stable")
    topk = np.zeros(len(p), dtype=bool)
    topk[order[:k]] = True          # exact top-k; isotonic produces many ties
    pt_budget = float(p[order[k - 1]])
    print(f"\n=== IMPLIED THRESHOLD ===")
    print(f"  Budget for {INTERVENTION_BUDGET} interventions => threshold "
          f"{pt_budget:.3f}")
    print(f"  Implied cost:benefit ratio = {pt_budget/(1-pt_budget):.4f}")
    print("  (The threshold is derived from the constraint, not assumed.)")

    # ---- 6. DCA -------------------------------------------------------------
    th = np.linspace(0.01, 0.60, 60)
    nb, lo, hi, treat_all = dca_with_ci(yte, p, th)
    superior = (lo > np.maximum(treat_all, 0))
    if superior.any():
        rng_lo, rng_hi = th[superior].min(), th[superior].max()
        print(f"\n=== DECISION CURVE ===")
        print(f"  Model beats both defaults with 90% confidence for "
              f"thresholds {rng_lo:.2f}-{rng_hi:.2f}")
        if not (rng_lo <= pt_budget <= rng_hi):
            print("  WARNING: your budget-implied threshold falls OUTSIDE the "
                  "defensible range. Change the budget or do not deploy.")
    else:
        print("\n=== DECISION CURVE ===")
        print("  No threshold where the lower bound beats both defaults. "
              "On this sample the model is not demonstrably useful.")

    # ---- 8. coverage --------------------------------------------------------
    cov, band = coverage_table(Xtr, Xte, yte, p)
    print("\n=== COVERAGE ===")
    print(cov.to_string(index=False))
    scored = cov.loc[cov.status == "scored", "n"].sum()
    pct = scored / len(yte)
    if pct >= 0.999:
        print("  Calibration holds across all support bands on this sample; "
              "no escalation triggered.")
    else:
        print(f"  Claims made about {pct:.0%} of the population; the remaining "
              f"{1-pct:.0%} is escalated to human review rather than scored.")

    # ---- 9. economics -------------------------------------------------------
    flag = topk
    tp = int(np.sum(flag & (yte == 1)))
    be = break_even_efficacy(int(flag.sum()), tp)
    val_per_e, e_marg = shadow_price(pt_budget)
    print("\n=== ECONOMICS ===")
    print(f"  Flagged {int(flag.sum())}, of which {tp} were true positives "
          f"(precision {tp/max(flag.sum(),1):.1%})")
    print(f"  Break-even intervention efficacy: {be:.1%}")
    print(f"  -> the programme pays for itself if the intervention retains "
          f"{np.ceil(be*tp):.0f} of the {tp} correctly-flagged")
    print(f"  Marginal slot (risk {pt_budget:.3f}): returns ${val_per_e:,.0f} x e, "
          f"costs ${COST_OF_ACTION:,.0f}")
    print(f"  -> worth expanding the budget while efficacy e > {e_marg:.1%}")
    print("  Report the break-even, not an ROI multiple.")

    # ---- plots --------------------------------------------------------------
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))

    ft, fp_ = calibration_curve(yte, p, n_bins=10, strategy="quantile")
    ax[0].plot([0, 1], [0, 1], "k--", lw=1, label="perfect")
    ax[0].plot(fp_, ft, "o-", label="calibrated")
    ft2, fp2 = calibration_curve(yte, p_raw, n_bins=10, strategy="quantile")
    ax[0].plot(fp2, ft2, "s--", alpha=.5, label="raw GBM")
    ax[0].set(xlabel="predicted", ylabel="observed", title="Calibration")
    ax[0].legend(fontsize=8)

    ax[1].plot(th, nb, lw=2, label="model")
    ax[1].fill_between(th, lo, hi, alpha=.25, label="90% CI")
    ax[1].plot(th, treat_all, "--", label="act on all")
    ax[1].axhline(0, color="k", lw=1, label="act on none")
    ax[1].axvline(pt_budget, color="crimson", ls=":", label="budget threshold")
    ax[1].set(xlabel="threshold probability", ylabel="net benefit",
              title="Decision Curve (bootstrapped)",
              ylim=(min(-0.02, nb.min()), max(nb.max(), treat_all.max()) * 1.2))
    ax[1].legend(fontsize=8)

    plt.tight_layout()
    plt.savefig("output/retention_diagnostics.png", dpi=150)
    print("\n[saved] retention_diagnostics.png")

    names = np.array(["dense core", "dense", "mid", "sparse", "periphery"])
    escalated_bands = set(cov.loc[cov.status.str.startswith("ESCALATE"), "band"])
    out = te.drop(columns=[c for c in te.columns if c.startswith("_")]).copy()
    out["risk"] = p
    out["support_band"] = names[band]
    out["action"] = np.where(flag, "intervene", "monitor")
    out.loc[out["support_band"].isin(escalated_bands), "action"] = "escalate"
    out.sort_values("risk", ascending=False).to_csv(
        "output/risk_scores.csv", index=False)
    print("[saved] risk_scores.csv")


if __name__ == "__main__":
    main()
