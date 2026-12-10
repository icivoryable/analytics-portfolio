"""Builds notebooks/coverage_audit.ipynb (project 2)."""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
nb = nbf.v4.new_notebook()
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# Coverage Audit: who is missing from the engagement records?

**Question:** an engagement dashboard says a site reaches 80% of its members. But 80% of
*whom*? Usually the answer is everyone already in the CRM. People who never showed up
have no record to be counted, or to be missing from.

This notebook audits engagement data in three layers:

1. **Field completeness:** is the data we have clean? This includes a way to measure completeness for the very field that's missing.
2. **Population coverage:** is the data we have *complete*? It estimates the true denominator from an opt-in, all-member survey with consent-based matching, and corrects for who tends to answer surveys.
3. **KPI integrity:** how site rankings change once the denominator is honest, and how to spot a site counting light-touch contacts (such as email opens) as engagement.

> **All data is synthetic** (`src/generate_coverage_data.py`). The generator also writes
> a "truth" file with the full population. Real life has no such file, so it's used
> **only** in the validation section, to show how close each estimate gets.
""")

code("""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path.cwd().parent / "src"))
import numpy as np, pandas as pd, matplotlib.pyplot as plt
import coverage as cv

DATA, FIG = Path.cwd().parent / "data", Path.cwd().parent / "figures"
contacts = pd.read_csv(DATA / "crm_contacts.csv")
inter = pd.read_csv(DATA / "crm_interactions.csv")
survey = pd.read_csv(DATA / "universal_survey.csv")
planted = json.loads((DATA / "coverage_planted.json").read_text())

plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False,
                     "axes.spines.right": False, "font.size": 10})
SEG_ORDER = ["Day school alum", "Supplementary school",
             "No formal Jewish education", "Jew by choice"]
print(f"CRM contacts: {len(contacts):,} | interactions: {len(inter):,} | "
      f"survey responses: {len(survey):,} ({survey['consent_to_match'].mean():.0%} consented to matching)")
""")

md("""
## 1. Field completeness: clean, but for whom?

Start with the standard check: how often is the background field blank or a
placeholder ("Unknown", "N/A", "-")?
""")

code("""
overall = cv.completeness(contacts, "background_field")
by_site = cv.completeness(contacts, "background_field", by="site")
display(overall.round(3))
print(f"Usable background field across sites: {by_site['usable'].min():.0%} to {by_site['usable'].max():.0%}")
""")

md("""
The network-wide number looks acceptable. The usual next step, breaking completeness
down by background, is impossible here: **you can't segment by a field that is
missing.** The workaround is to use an outside source. Survey respondents who consented
to matching report their own background, so we can look up their CRM record and see
how complete it is for each group.
""")

code("""
linked = (survey[survey["matched_in_crm"] == 1]
          .merge(contacts, on="person_id", suffixes=("", "_crm")))
comp_by_bg = cv.completeness(linked, "background_field", by="self_reported_background").loc[SEG_ORDER]
email_by_bg = cv.completeness(linked, "email", by="self_reported_background").loc[SEG_ORDER]
comp_table = pd.DataFrame({
    "matched records": comp_by_bg["records"],
    "background field usable": comp_by_bg["usable"],
    "email usable": email_by_bg["usable"]})
display(comp_table.style.format({"background field usable": "{:.0%}", "email usable": "{:.0%}"}))
""")

md("""
Even among people the CRM *does* know, records for those without formal Jewish
education and for Jews by choice are far less complete. Any report that segments by the
background field quietly drops a large share of exactly these groups.
""")

md("""
## 2. Population coverage: who never made it into the records?

Among consenting survey respondents, what share appear in the CRM at all? Broken down
by self-reported background, with 95% Wilson intervals:
""")

code("""
cons = survey[survey["consent_to_match"]]
rows = []
for seg in SEG_ORDER:
    d = cons[cons["self_reported_background"] == seg]
    p, lo, hi = cv.wilson(int(d["matched_in_crm"].sum()), len(d))
    rows.append({"background": seg, "respondents": len(d), "in records (raw)": p,
                 "ci_low": lo, "ci_high": hi})
seg_cov = pd.DataFrame(rows)
display(seg_cov.round(2))
""")

md("""
### Correcting for who answers surveys

People already connected to a community are usually more likely to answer its survey,
which makes raw coverage look too good. If a small **non-response follow-up** suggests
that people *not* in the records respond at about 0.75 times the rate of people who
are, coverage can be corrected (`cv.corrected_coverage`). Because that ratio is an
assumption, the chart shows how sensitive the result is to it.
""")

code("""
RESPONSE_RATIO = 0.75   # assumption from a (hypothetical) non-response follow-up
seg_cov["in records (corrected)"] = [
    cv.corrected_coverage(int(cons[cons["self_reported_background"] == s]["matched_in_crm"].sum()),
                          int((cons["self_reported_background"] == s).sum()), RESPONSE_RATIO)
    for s in SEG_ORDER]

fig, axes = plt.subplots(1, 2, figsize=(12, 4))
ax = axes[0]
y = np.arange(len(SEG_ORDER))
ax.barh(y, seg_cov["in records (corrected)"], color="#3b6ea8", alpha=0.85, label="corrected")
ax.errorbar(seg_cov["in records (raw)"], y,
            xerr=[seg_cov["in records (raw)"] - seg_cov["ci_low"],
                  seg_cov["ci_high"] - seg_cov["in records (raw)"]],
            fmt="o", color="#222", capsize=3, label="raw (95% CI)")
ax.set_yticks(y, SEG_ORDER); ax.invert_yaxis(); ax.set_xlim(0, 1)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_title("Share of each group that appears in the records")
ax.legend(frameon=False, loc="lower right")

ax = axes[1]
ratios = np.linspace(0.5, 1.0, 51)
m, n = int(cons["matched_in_crm"].sum()), len(cons)
ax.plot(ratios, [cv.corrected_coverage(m, n, r) for r in ratios], color="#3b6ea8", lw=2)
ax.axvline(RESPONSE_RATIO, color="grey", ls=":", lw=1)
ax.text(RESPONSE_RATIO + 0.01, ax.get_ylim()[0] + 0.01, "assumed 0.75", fontsize=8, color="grey")
ax.set_xlabel("Response rate of unrecorded people ÷ recorded people")
ax.set_ylabel("Estimated network coverage")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.1%}"))
ax.set_title("Sensitivity: coverage depends on who answers")
plt.tight_layout(); fig.savefig(FIG / "fig5_coverage_by_background.png", bbox_inches="tight")
plt.show()
print(f"Network coverage: raw {m / n:.0%}, corrected {cv.corrected_coverage(m, n, RESPONSE_RATIO):.0%}")
""")

md("""
### Estimating each site's true denominator

Two lists overlap: the CRM and the consenting survey respondents. Chapman's
capture-recapture estimator uses that overlap to estimate the total population per
site. A second estimate divides the CRM count by the response-corrected coverage.
""")

code("""
site_rows = []
for site, d in cons.groupby("site"):
    n_rec = int((contacts["site"] == site).sum())
    n_s, m_s = len(d), int(d["matched_in_crm"].sum())
    N, lo, hi = cv.chapman(n_rec, n_s, m_s)
    site_rows.append({"site": site, "in records": n_rec, "survey (consented)": n_s,
                      "matched": m_s, "N chapman": N, "N ci_low": lo, "N ci_high": hi,
                      "N corrected": n_rec / cv.corrected_coverage(m_s, n_s, RESPONSE_RATIO)})
sites = pd.DataFrame(site_rows).set_index("site")
display(sites.round(0))
""")

md("""
## 3. KPI integrity: what happens to the rankings?

A typical "reach" KPI divides the people with at least one engagement by **the people
already in the records**. Here it is computed both ways, counting substantive
interactions only (events, one-on-ones, small groups).
""")

code("""
kpi = cv.reach_kpi(contacts, inter, substantive_only=True).join(sites["N corrected"])
kpi["reach (known denominator)"] = kpi["reached"] / kpi["known"]
kpi["reach (estimated population)"] = kpi["reached"] / kpi["N corrected"]
kpi["rank known"] = kpi["reach (known denominator)"].rank(ascending=False).astype(int)
kpi["rank population"] = kpi["reach (estimated population)"].rank(ascending=False).astype(int)
kpi["rank change"] = kpi["rank known"] - kpi["rank population"]
display(kpi[["known", "reached", "N corrected", "reach (known denominator)",
             "reach (estimated population)", "rank known", "rank population", "rank change"]]
        .sort_values("rank known").style.format({
            "N corrected": "{:.0f}", "reach (known denominator)": "{:.0%}",
            "reach (estimated population)": "{:.0%}"}))
""")

code("""
fig, ax = plt.subplots(figsize=(6.5, 5.2))
for site, r in kpi.iterrows():
    moved = abs(r["rank change"]) >= 3
    c = "#c0392b" if moved else "#9aa5b1"
    ax.plot([0, 1], [r["rank known"], r["rank population"]], color=c, lw=2.2 if moved else 1.2)
    ax.text(-0.04, r["rank known"], site, ha="right", va="center", fontsize=8.5, color=c)
    ax.text(1.04, r["rank population"], site, ha="left", va="center", fontsize=8.5, color=c)
ax.set_xlim(-0.35, 1.35); ax.invert_yaxis(); ax.set_yticks([])
ax.set_xticks([0, 1], ["Rank by reach of\\nknown members", "Rank by reach of\\nestimated population"])
ax.spines["left"].set_visible(False)
ax.set_title("Honest denominators reshuffle the league table\\n(red = moved 3+ places)")
plt.tight_layout(); fig.savefig(FIG / "fig6_rank_shift.png", bbox_inches="tight")
plt.show()
rho = kpi[["rank known", "rank population"]].corr(method="spearman").iloc[0, 1]
print(f"Spearman rank correlation between the two rankings: {rho:.2f}; "
      f"sites moving 3+ places: {(kpi['rank change'].abs() >= 3).sum()} of {len(kpi)}")
""")

md("""
On the known-denominator KPI every site looks excellent (86–99%), so its ranking
mostly reflects small differences among people who already showed up. Against the
estimated population, reach ranges from about 35% to 69%, and five of twelve sites move
three or more places. If funding follows the first ranking, it rewards sites for whom
they already know, not for whom they reach.

### Spotting light-touch inflation

If one site counts email opens as interactions, its activity numbers jump. A robust
outlier check on the *share* of light-touch interaction types catches it without
needing to know the cause.
""")

code("""
flags = cv.low_touch_flags(inter)
display(flags.sort_values("low_touch_share", ascending=False).head(4)
        .style.format({"low_touch_share": "{:.0%}", "pts_above_median": "{:+.0%}"}))
all_types = cv.reach_kpi(contacts, inter, substantive_only=False)
g = flags.index[flags["flag"]][0]
print(f"{g}: interactions per known member, all types "
      f"{(inter['site'] == g).sum() / all_types.loc[g, 'known']:.1f} vs substantive only "
      f"{(inter[(inter['site'] == g) & inter['type'].isin(cv.SUBSTANTIVE)].shape[0]) / all_types.loc[g, 'known']:.1f}")
""")

md("""
## 4. Validation against the (normally unknowable) truth
""")

code("""
truth = pd.read_csv(DATA / "coverage_truth.csv")
true_N = truth.groupby("site").size().rename("true N")
v = sites[["N chapman", "N corrected"]].join(true_N)
for col in ["N chapman", "N corrected"]:
    v[f"{col} error"] = (v[col] - v["true N"]) / v["true N"]
display(v.round(2))
print(f"Mean absolute % error: Chapman (assumes no response bias) "
      f"{v['N chapman error'].abs().mean():.1%}, response-corrected {v['N corrected error'].abs().mean():.1%}")
print(f"Mean signed % error: Chapman {v['N chapman error'].mean():+.1%}, "
      f"corrected {v['N corrected error'].mean():+.1%}")

true_seg = truth.groupby("segment")["in_crm"].mean().loc[SEG_ORDER]
seg_val = seg_cov.set_index("background")[["in records (raw)", "in records (corrected)"]].join(
    true_seg.rename("true coverage"))
display(seg_val.style.format("{:.0%}"))

fig, ax = plt.subplots(figsize=(5, 4.6))
ax.scatter(v["true N"], v["N chapman"], color="#9aa5b1", label="Chapman (raw)")
ax.scatter(v["true N"], v["N corrected"], color="#3b6ea8", label="response-corrected")
lim = [200, 1700]; ax.plot(lim, lim, ls="--", color="grey", lw=1)
ax.set_xlim(lim); ax.set_ylim(lim)
ax.set_xlabel("True population (synthetic)"); ax.set_ylabel("Estimated population")
ax.set_title("Denominator estimates vs truth"); ax.legend(frameon=False)
plt.tight_layout(); fig.savefig(FIG / "fig7_denominator_validation.png", bbox_inches="tight")
plt.show()
""")

md("""
Raw capture-recapture **undercounts** the population because connected people answer
surveys more often. Correcting for that removes most of the bias. The remaining error
is mostly sampling noise, since each site has only 40–117 consenting respondents, and the
main fix for that is a bigger survey.

## 5. Takeaways

| Check | What it catches | What it misses |
|---|---|---|
| Field completeness (global) | Blank or placeholder fields | Who the gaps fall on |
| Completeness via linked survey | Which groups have the worst records | People with no record at all |
| Survey coverage + capture-recapture | People missing entirely | Bias in who answers (needs correction) |
| Low-touch share outlier check | Light-touch contacts inflating activity | Other definition changes |

**The rule:** an engagement KPI needs an outside denominator. Without one, a clean
dataset can be missing half the population and still pass every quality check.

## Privacy and ethics lines

- **Opt-in only.** The survey is the organization's own instrument, and matching to records requires explicit consent.
- **No passive tracking.** It uses no learning-system logins, card swipes, location, or social media scraping to find people who chose not to engage.
- **Aggregates only.** Results are reported by group and site, never by person, with the small-cell rules from project 1.
- **Purpose-limited.** The goal is to find who the organization isn't serving, not to pursue individuals.
- **Synthetic data.** Every number here is illustrative and describes no real organization.
""")

nb["cells"] = cells
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = ROOT / "notebooks" / "coverage_audit.ipynb"
nbf.write(nb, out)
print(f"wrote {out}")
