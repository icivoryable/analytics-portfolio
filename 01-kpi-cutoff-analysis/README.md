# One Program, Three Totals: How a Reporting Cutoff Changed the Answer

**Domain:** Program reporting and data definitions
**Tools:** Power BI (DAX), Excel; reconstructed here in Python
**Data:** Synthetic. Built to reproduce the original program totals at each cutoff (see "About the data")

![Program KPI total by reporting cutoff](figures/cutoff_totals.png)

## The short version

The same program's reported KPI total was **521, 654, or 755** depending on which of three defensible cutoff dates was used. That is a **45 percent difference** between the lowest and highest figure, with no change to the underlying work. Instead of quietly picking one, I built the dashboard to show all three and documented which cutoff governed the official number.

## Who, what, when, where

| | |
| :--- | :--- |
| **Who** | Me, as a junior data analyst in the 2018 intern cohort, building the KPI dashboard the program used for reporting |
| **What** | Intern performance submissions (KPI units per intern, per submission date) for a multi-state program |
| **When** | April to May 2018; reconstructed for this portfolio in 2026 |
| **Where** | Neighborhood Rescue of America, a volunteer and internship program run remotely across several states |

## The problem

Leadership wanted one number: how much did the cohort produce in April? The data did not support one number.

- Submissions kept arriving after the official April 24 cutoff, some dated late April, some in early May.
- Three cutoffs were each defensible: the **official deadline (Apr 24)**, **calendar month-end (Apr 30)**, and **after late submissions were collected (May 5)**.
- Rows were individual submissions, not running totals (values rise and fall between dates), so a simple sum by cutoff is valid. That had to be checked first: summing running totals would have double counted.

![Cumulative program total with the three cutoffs](figures/cumulative_with_cutoffs.png)

## What I did

1. **Checked the grain.** Confirmed each row was a single submission, not a cumulative figure, before summing anything.
2. **Cleaned the dimension labels.** State names were entered by hand ("D.C." and "District of Columbia" as separate values, misspellings such as "Colordao"). I standardized them so state-level views would not split one state into two.
3. **Built a cumulative measure over a calendar table** (`Cumulative KPI` in [`dax/core-measures.md`](dax/core-measures.md)), so the total at any cutoff date can be read off the same measure instead of being hard-coded. The advanced measures in [`dax/advanced-measures.md`](dax/advanced-measures.md) were prototyped but not put into production; that file says so.
4. **Put all three totals on the dashboard**, labeled, with a note on which cutoff was the official one.

## Outcome

- The reporting question changed from "what is the number?" to "which definition are we using, and is it the same one we used last month?"
- The spread itself became information: the gap between Apr 24 and May 5 showed how much work arrived late, which is a process signal, not noise.

I do not have a record of how leadership used the numbers afterward, so I am not claiming a downstream decision.

## Why it matters to an employer

Every reporting team has this problem in some form: fiscal versus calendar periods, order date versus ship date, late-arriving data. An analyst who silently picks a cutoff produces a number that cannot be reproduced. One who surfaces the definition makes the number defensible.

## What I learned

- **Definitions come before dashboards.** Most of the value here was in the question I asked before building anything.
- **Check the grain of the data first.** Running totals and individual records look the same in a spreadsheet.
- **A range, explained, is more honest than a point estimate chosen quietly.**

## About the data

The original file contains real interns' and managers' names, so it is not published. `data/generate_synthetic_kpi.py` creates a synthetic replacement with:

- the same date range and the same number of submission rows per date (69 rows),
- synthetic intern IDs instead of names (25 IDs),
- values scaled so the cumulative totals match the original at each cutoff: **521, 654, 755**.

The pattern of individual values is invented. Only the totals at each cutoff, the dates and the row counts match the original. The original Power BI file is not included.

## Reproduce it

```bash
cd data
python generate_synthetic_kpi.py   # writes synthetic_kpi_submissions.csv
python make_figures.py             # writes the two figures in ../figures/
```

## Files

```
data/generate_synthetic_kpi.py     synthetic data generator (fixed seed)
data/synthetic_kpi_submissions.csv generated data
data/make_figures.py               figures for this README
dax/core-measures.md               DAX measures used in the dashboard
dax/advanced-measures.md           prototyped trend and comparison measures (not in production)
figures/                           output charts
```
