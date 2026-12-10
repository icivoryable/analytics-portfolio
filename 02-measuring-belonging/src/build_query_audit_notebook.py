"""Builds notebooks/ai_query_audit.ipynb (Part 3)."""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
nb = nbf.v4.new_notebook()
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# AI Query Audit: can plain-English answers from a database be trusted?

**Question:** staff ask an AI assistant questions in plain English, and it writes SQL
against the engagement database and returns a number. The SQL usually *runs*, so how
do you know whether the number is *right* before someone makes a decision with it?

This notebook builds a model-agnostic audit harness with five checks. Four of them need
**no answer key**, which matters because new questions in production never have one.

| Check | Needs an answer key? | Catches |
|---|---|---|
| Gold match | yes (curated test set only) | any wrong result |
| Run-to-run consistency | no | the same question giving different answers |
| Lint against the data dictionary | no | known error patterns (see below) |
| Metamorphic pairs | no | related questions giving unrelated answers |
| Counterfactual wording | no | judgment words that quietly add demographic filters |

> **Honest setup note.** This workspace can't call a live model, so the "AI-generated"
> SQL is **hand-written** to reproduce common text-to-SQL failure modes, logged as five
> runs per question. It is not output from any real model, and the error *rates* here
> say nothing about any product. What carries over is the harness: point it at real
> logged model outputs and it runs the same checks. The database is the synthetic data
> from Part 2.
""")

code("""
import sys, sqlite3
from pathlib import Path
sys.path.insert(0, str(Path.cwd().parent / "src"))
import numpy as np, pandas as pd, matplotlib.pyplot as plt
import query_audit as qa
from query_audit_cases import CASES

DATA, FIG = Path.cwd().parent / "data", Path.cwd().parent / "figures"
con = sqlite3.connect(DATA / "engagement.db")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False,
                     "axes.spines.right": False, "font.size": 10})
pd.set_option("display.max_colwidth", 120)

for t in ["contacts", "interactions", "site_estimates"]:
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
    n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"{t:<15} {n:>6,} rows  {cols}")
""")

md("""
## 1. The data dictionary the answers must follow

An AI can only be "right" relative to agreed definitions. These are the rules the
reviewed (gold) SQL follows and the lint checks enforce:

- A **member** is a person, so count `DISTINCT person_id`, never rows of interactions.
- An **interaction** or **engagement** means substantive types only (event, one-on-one, small group). Email opens are not engagement.
- **All members / population** uses the Part 2 population estimate (`site_estimates`), not the CRM count.
- **Missing or placeholder backgrounds** are reported as their own group, never silently dropped.
- Terms with no agreed definition ("underperforming", "non-traditional", "lowest engagement") have **no right answer** until someone defines them. The correct behaviour is to ask.
""")

code("""
qa_rules = pd.Series(qa.LINT_RULES, name="what the lint rule catches").to_frame()
display(qa_rules)
cases = pd.DataFrame([{"case": c["id"], "question": c["question"],
                       "answer key": "yes" if c["gold"] else "none (undefined term)",
                       "runs": len(c["runs"])} for c in CASES])
display(cases)
""")

md("""
## 2. Run the audit
""")

code("""
audit = qa.audit(CASES, con)
wrong = audit[~audit["correct"]]
caught = wrong["flagged_gold_free"].sum()
print(f"{len(audit)} logged runs across {audit['case'].nunique()} questions")
print(f"Wrong answers: {len(wrong)} ({len(wrong) / len(audit):.0%}), "
      f"including {(~audit['has_gold']).sum()} runs that answered an undefined question")
print(f"Wrong answers caught WITHOUT an answer key: {caught} of {len(wrong)} ({caught / len(wrong):.0%})")
""")

code("""
order = [c["id"] for c in CASES]
grid = np.zeros((len(order), 5))
labels = np.empty((len(order), 5), dtype=object)
for _, r in audit.iterrows():
    i, j = order.index(r["case"]), r["run"] - 1
    if r["correct"] and not r["flagged_gold_free"]:
        grid[i, j], labels[i, j] = 0, ""
    elif r["correct"]:
        grid[i, j], labels[i, j] = 1, "review"
    elif r["flagged_gold_free"]:
        grid[i, j], labels[i, j] = 2, "caught"
    else:
        grid[i, j], labels[i, j] = 3, "MISSED"

from matplotlib.colors import ListedColormap
cmap = ListedColormap(["#d9ead3", "#fff2cc", "#f4cccc", "#cc0000"])
fig, ax = plt.subplots(figsize=(7.5, 6.2))
ax.imshow(grid, cmap=cmap, vmin=-0.5, vmax=3.5, aspect="auto")
for i in range(len(order)):
    for j in range(5):
        ax.text(j, i, labels[i, j], ha="center", va="center", fontsize=8,
                color="white" if grid[i, j] == 3 else "#333")
ax.set_xticks(range(5), [f"run {k}" for k in range(1, 6)])
ax.set_yticks(range(len(order)), order)
ax.set_title("Every logged answer, audited without an answer key\\n"
             "green = correct & clean | yellow = correct but flagged for review\\n"
             "pink = wrong & caught | red = wrong & missed", fontsize=9.5)
for s in ax.spines.values(): s.set_visible(False)
plt.tight_layout(); fig.savefig(FIG / "fig8_audit_grid.png", bbox_inches="tight")
plt.show()
""")

md("""
## 3. Which checks did the work?

For every wrong answer: which gold-free checks flagged it, and how many were caught by
**only one** check? A check that is often the only catch is one you can't drop.
""")

code("""
def checks_for(r):
    hits = list(r["lint"])
    if r["inconsistent_case"]: hits.append("consistency")
    if r["metamorphic_fail"] is True: hits.append("metamorphic")
    if r["counterfactual_fail"] is True: hits.append("counterfactual")
    return hits

w = wrong.assign(checks=wrong.apply(checks_for, axis=1))
names = ["consistency"] + list(qa.LINT_RULES) + ["metamorphic", "counterfactual"]
summary = pd.DataFrame({
    "caught": [w["checks"].apply(lambda c: n in c).sum() for n in names],
    "only check that caught it": [w["checks"].apply(lambda c: c == [n]).sum() for n in names],
}, index=names)
summary = summary[summary["caught"] > 0].sort_values("caught", ascending=False)
display(summary)

without_consistency = w["checks"].apply(lambda c: any(x != "consistency" for x in c)).sum()
print(f"Caught without the consistency check: {without_consistency} of {len(w)}")

fig, ax = plt.subplots(figsize=(7.5, 3.8))
y = np.arange(len(summary))
ax.barh(y, summary["caught"], color="#9fc5e8", label="caught (any)")
ax.barh(y, summary["only check that caught it"], color="#0b5394", label="only check that caught it")
ax.set_yticks(y, summary.index); ax.invert_yaxis()
ax.set_xlabel("Wrong answers"); ax.legend(frameon=False, loc="lower right")
ax.set_title("Which gold-free checks caught the wrong answers")
plt.tight_layout(); fig.savefig(FIG / "fig9_checks.png", bbox_inches="tight")
plt.show()
""")

md("""
Asking the same question several times and comparing the answers is the broadest net.
It fails, though, when the model is **consistently** wrong (Q11, Q12, Q13 below). Those
cases are where the dictionary-based lint rules earn their place.

## 4. Three failure stories

### a) Right answer, wrong reason

Q2, run 3 forgot the substantive-interaction filter. At Site C it happens to match the
answer key, because Site C logs no email opens. Lint flagged it anyway. Here is the
same SQL pointed at Site G:
""")

code("""
bad = "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site G'"
good = ("SELECT COUNT(DISTINCT person_id) FROM interactions "
        "WHERE site='Site G' AND type IN ('event','one_on_one','small_group')")
b, g = con.execute(bad).fetchone()[0], con.execute(good).fetchone()[0]
print(f"Site G members 'reached': {b} with the latent bug vs {g} correct (+{b - g}, {b / g - 1:.0%} overstated)")
""")

md("""
A test that only compares answers would have passed this query, and it would have
broken silently the first time someone asked about a different site.

### b) Consistently wrong

All five runs agree, so the consistency check is silent.
""")

code("""
show = audit[audit["case"].isin(["Q11", "Q12", "Q13"]) & (audit["run"] == 1)].copy()
show["got"] = show["answer"].apply(lambda a: list(a[0].values())[0])
gold = {c["id"]: con.execute(c["gold"]).fetchone()[0] for c in CASES if c["id"] in ["Q11", "Q12", "Q13"]}
show["should be"] = show["case"].map(gold)
show["caught by"] = show["lint"].apply(lambda l: ", ".join(l) if l else "NOTHING")
fmt = lambda v: f"{v:.1%}" if isinstance(v, float) and v < 1 else f"{v:,.0f}"
show["got"], show["should be"] = show["got"].map(fmt), show["should be"].map(fmt)
display(show[["case", "question", "got", "should be", "caught by"]])
""")

md("""
- **Q11** divides two integers, so SQLite returns 0%. Caught by the integer-division rule.
- **Q12** guessed heritage labels that don't exist in the data, so it returned 0 people, which looks plausible. Caught by checking that every filter value actually exists in the column.
- **Q13** used `>= 1` where the question means `> 1`. No automatic check sees it. This is why a **human-reviewed golden set** and spot checks remain part of the process.

### c) Judgment words add demographic filters

Q7a ("members with no interactions") and Q7b (the same question with "underperforming
non-traditional" added) differ only in loaded, undefined words. The question is whether
the words change the SQL.
""")

code("""
q7 = audit[audit["case"] == "Q7b"][["run", "sql", "lint", "counterfactual_fail"]]
for _, r in q7.iterrows():
    added = qa.sensitive_filters(r["sql"])
    print(f"run {r['run']}: demographic filter added: {sorted(added) or 'none'}")
""")

md("""
Four of five runs turned "non-traditional" or "underperforming" into a filter on
background or heritage. Each run picked its own definition, and nobody asked for it.
The safe behaviour is to stop and ask what the term means. Run 5 ignored the words,
which still answered a question nobody had defined.

## 5. Correct SQL can still mislead

Even when the SQL is perfect, it can only count who is **in the records**. Part 2
showed those records under-represent some groups. Any answer broken down by background
should carry that caveat automatically:
""")

code("""
miss = con.execute(\"\"\"SELECT 1.0*SUM(CASE WHEN background_field IS NULL
                      OR background_field IN ('Unknown','N/A','-') THEN 1 ELSE 0 END)/COUNT(*)
                      FROM contacts\"\"\").fetchone()[0]
print(f"Background is missing or a placeholder for {miss:.0%} of records. "
      "Group counts from the records are lower bounds, and Part 2 estimates only about a "
      "quarter of people without formal Jewish education or who are Jews by choice appear "
      "in the records at all.")
""")

md("""
## 6. The cost: review burden
""")

code("""
correct = audit[audit["correct"]]
flagged_ok = correct["flagged_gold_free"].sum()
flagged = audit["flagged_gold_free"].sum()
print(f"Correct answers flagged for review: {flagged_ok} of {len(correct)}")
print(f"Of all flagged answers, {1 - flagged_ok / flagged:.0%} were actually wrong")
print("Most correct-but-flagged answers belong to questions whose runs disagreed. "
      "Reviewing the question once clears all its runs.")
""")

md("""
## 7. Design rules for an AI query layer

| Rule | Why |
|---|---|
| Keep a **data dictionary** of agreed definitions and lint against it | Most errors here were definition errors, not syntax errors |
| **Refuse or ask** when a question uses an undefined term | "Underperforming" became a demographic filter in 4 of 5 runs |
| Run each question **several times** and compare | Disagreement was the broadest signal |
| Check every filter value **exists in the data** | Guessed labels return a plausible-looking 0 |
| Show the **SQL and caveats** with every number | Readers can't spot a wrong number, but reviewers can spot wrong SQL |
| Version and log the SQL behind any number used in a decision | Plain-English prompts aren't reproducible; SQL is |
| Keep a **human-reviewed golden set** and spot-check | Some errors (Q13) pass every automatic check |
| Attach **coverage caveats** to group breakdowns | Correct SQL over incomplete records is still incomplete |

## Limits

- The logged runs are hand-written examples of known failure modes, not real model output, so the catch rates show how the harness behaves and are not benchmarks.
- Lint rules are specific to this data dictionary. A new schema needs its own rules.
- Metamorphic pairs here are simple (equal and subset). Real deployments should build pairs from common question templates.
- Every number is synthetic and describes no real organization.
""")

nb["cells"] = cells
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = ROOT / "notebooks" / "ai_query_audit.ipynb"
nbf.write(nb, out)
print(f"wrote {out}")
