"""
Generate a synthetic monthly belonging pulse for a fictional community network.

Everything here is made up. No real person, campus, or organization is represented.
The script plants known effects so the analysis notebook can show that its methods
recover them (see PLANTED below and the validation section of the notebook).

Output: data/pulse.csv   one row per member per month they answered
        data/members.csv one row per member
        data/planted.json the true effects the analysis should recover
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2026
N_MEMBERS = 2400
N_SITES = 12
MONTHS = 18
EVENT_MONTH = 12          # first month after the external event
RESPONSE_RATE = 0.55      # share of months each member answers

# Background segments and their share of members
SEGMENTS = {
    "Day school alum": 0.34,
    "Supplementary school": 0.30,
    "No formal Jewish education": 0.24,
    "Jew by choice": 0.12,
}
# Heritage, crossed with segment to create small intersectional cells
HERITAGE = {"Ashkenazi": 0.70, "Sephardi/Mizrahi": 0.18, "Mixed/Other": 0.12}

# ----------------------------------------------------------------------------
# Planted truth (latent 0-100 scale). The notebook should recover these.
# ----------------------------------------------------------------------------
PLANTED = {
    "baseline": {  # pre-event level at month 1
        "bonding": {"Day school alum": 74, "Supplementary school": 64,
                    "No formal Jewish education": 52, "Jew by choice": 50},
        "bridging": {"Day school alum": 55, "Supplementary school": 60,
                     "No formal Jewish education": 64, "Jew by choice": 66},
    },
    "trend_per_month": {"bonding": 0.15, "bridging": 0.10},
    # Heritage shifts bonding only (in-group default is not built around them)
    "heritage_bonding_shift": {"Ashkenazi": 0, "Sephardi/Mizrahi": -6, "Mixed/Other": -8},
    # Step change at EVENT_MONTH: bonding rallies, bridging drops.
    "event_effect": {
        "bonding": {"Day school alum": 6, "Supplementary school": 5,
                    "No formal Jewish education": 2, "Jew by choice": 1},
        "bridging": {"Day school alum": -10, "Supplementary school": -7,
                     "No formal Jewish education": -4, "Jew by choice": -3},
    },
    "event_month": EVENT_MONTH,
}


def latent_to_items(latent, rng, n_items=3):
    """Turn a 0-100 latent score into n Likert items (1-7) with item noise."""
    base = 1 + 6 * latent / 100
    items = base[:, None] + rng.normal(0, 0.6, size=(len(latent), n_items))
    return np.clip(np.rint(items), 1, 7).astype(int)


def main(out_dir: Path = Path(__file__).resolve().parents[1] / "data"):
    rng = np.random.default_rng(SEED)
    out_dir.mkdir(parents=True, exist_ok=True)

    members = pd.DataFrame({
        "member_id": np.arange(1, N_MEMBERS + 1),
        "site": rng.choice([f"Site {chr(65 + i)}" for i in range(N_SITES)], N_MEMBERS),
        "segment": rng.choice(list(SEGMENTS), N_MEMBERS, p=list(SEGMENTS.values())),
        "heritage": rng.choice(list(HERITAGE), N_MEMBERS, p=list(HERITAGE.values())),
    })
    # Stable person-level deviations
    members["u_bond"] = rng.normal(0, 7, N_MEMBERS)
    members["u_bridge"] = rng.normal(0, 7, N_MEMBERS)
    site_eff = {s: rng.normal(0, 2.5) for s in members["site"].unique()}

    rows = []
    for m in range(1, MONTHS + 1):
        answered = rng.random(N_MEMBERS) < RESPONSE_RATE
        d = members.loc[answered].copy()
        post = int(m >= EVENT_MONTH)
        seg = d["segment"]
        bond = (seg.map(PLANTED["baseline"]["bonding"])
                + PLANTED["trend_per_month"]["bonding"] * (m - 1)
                + d["heritage"].map(PLANTED["heritage_bonding_shift"])
                + post * seg.map(PLANTED["event_effect"]["bonding"])
                + d["site"].map(site_eff) + d["u_bond"]
                + rng.normal(0, 5, len(d)))
        bridge = (seg.map(PLANTED["baseline"]["bridging"])
                  + PLANTED["trend_per_month"]["bridging"] * (m - 1)
                  + post * seg.map(PLANTED["event_effect"]["bridging"])
                  + d["site"].map(site_eff) + d["u_bridge"]
                  + rng.normal(0, 5, len(d)))
        bi = latent_to_items(np.clip(bond.to_numpy(), 0, 100), rng)
        ri = latent_to_items(np.clip(bridge.to_numpy(), 0, 100), rng)
        block = pd.DataFrame({"member_id": d["member_id"].to_numpy(), "month": m})
        for k in range(3):
            block[f"bond_{k + 1}"] = bi[:, k]
            block[f"bridge_{k + 1}"] = ri[:, k]
        rows.append(block)

    pulse = pd.concat(rows, ignore_index=True)
    members.drop(columns=["u_bond", "u_bridge"]).to_csv(out_dir / "members.csv", index=False)
    pulse.to_csv(out_dir / "pulse.csv", index=False)
    (out_dir / "planted.json").write_text(json.dumps(PLANTED, indent=2))
    print(f"members: {len(members):,}  pulse rows: {len(pulse):,}")


if __name__ == "__main__":
    main()
