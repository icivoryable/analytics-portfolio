# Ian Ivory: Analytics Portfolio

Operations and data analyst. I work in Python and R, use SQL for validation and schema design, and build in Power BI. My background is in U.S. Army program support, process improvement and research methods (graduate study in cognitive science).

The thread through this work: **check that a number means what people think it means before anyone acts on it.**

## Projects

| # | Project | What it shows | Tools |
| :--- | :--- | :--- | :--- |
| 01 | [One program, three totals](01-kpi-cutoff-analysis/) | The same KPI read 521, 654 or 755 depending on the reporting cutoff, a 45% spread. Built the dashboard to show all three. | Power BI, DAX, Python |
| 02 | [Measuring belonging honestly](02-measuring-belonging/) | Why one average hides opposite movements, who is missing from engagement records, and how to audit AI-written SQL before it reaches a report | Python, SQLite, SQL |
| 03 | [Retention early warning](03-retention-early-warning/) | A calibrated risk model with a budget-set threshold, an abstain zone, and a break-even case instead of an ROI headline | Python, LightGBM, scikit-learn |
| 04 | [Workforce support simulation](04-workforce-simulation-study/) | Planting known effects and checking whether standard methods recover them; why 90.8% accuracy was barely better than guessing | Python, statsmodels |
| 05 | [Repeat involuntary examinations: survival design study](05-recurrent-event-survival-simulation/) | Recurrent-event survival models for my own research, tested on simulated data before touching real records | R, survival, Shiny |
| 06 | [Business analysis artifacts](06-business-analysis-artifacts/) | Requirements document, as-is/to-be process map, UAT traceability matrix | Documentation |
| 07 | [Lean Six Sigma: housing office queue times](07-lean-six-sigma-housing-queue/) | Green Belt queue-time study for a U.S. Army housing office, and why the analysis worked but adoption did not | Excel, DMAIC |
| 08 | [Job search intelligence system](08-job-search-intelligence-system/) | A PostgreSQL system that screens postings and blocks unverified resume claims. Write-up only; code to follow. | PostgreSQL, Node.js |

## About the data

Nothing here contains real people's data.

- **Project 01** uses synthetic data built to reproduce the original program's totals at each cutoff. The original file contains names and is not published.
- **Projects 02 to 05** use simulated data with **planted effects**, so each one checks its results against a known answer. They demonstrate methods, not findings about any real population.
- **Project 07** includes the project title slide with other team members' names removed.

Some code in these projects was written with AI assistance. I reran every project for this repository, and every number in the READMEs comes from those runs.

## Run it

```bash
pip install -r requirements.txt
```

Each project's README has its own run steps. Project 05 needs R with the `survival` and `dplyr` packages.

## Contact

- Email: ivory.ian.c@gmail.com
- LinkedIn: [linkedin.com/in/ian-ivory](https://www.linkedin.com/in/ian-ivory)
- Website: [ianivory.com](https://www.ianivory.com)
