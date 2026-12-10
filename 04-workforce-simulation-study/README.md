# Workforce Support Analytics: A Simulation Study

**Domain:** People analytics and program evaluation
**Tools:** Python (pandas, statsmodels, scikit-learn, matplotlib), Jupyter
**Data:** Synthetic. Every effect in this project was planted by the data generator.

![Retention probability by psychological safety](figures/retention_probability_curve.png)

## Read this first

This is a **simulation study**, not a report of results at a real organization.

The questions are real. While I was a volunteer analyst in a multi-state internship program (Neighborhood Rescue of America, 2017 to 2020), retention and psychological safety were genuine concerns, and people asked whether structured support was worth its cost. The original data contains people's names and cannot be published, so I built synthetic data with known, planted effects and asked a narrower, honest question:

> **If these effects were real, would standard methods find them, and would the results support a decision?**

Because I know the true answer, I can check the methods against it. That is the main thing this project demonstrates.

## The questions

1. Does structured support raise productivity enough to pay for itself?
2. What predicts retention, and could a model flag people at risk in time to help?
3. Do program gains build over time, or fade after an initial bump?

## Methods

| Notebook | Method | Question |
| :--- | :--- | :--- |
| [`01_productivity_anova`](notebooks/01_productivity_anova.ipynb) | One-way ANOVA, Tukey post-hoc, OLS with controls | Do None, Light and Structured support differ? |
| [`02_retention_logistic_regression`](notebooks/02_retention_logistic_regression.ipynb) | Logistic regression, odds ratios, confusion matrix | What predicts staying, and who would the model miss? |
| [`03_time_series_impact`](notebooks/03_time_series_impact.ipynb) | Mixed-effects model, random intercept per person | Does the program group improve faster? |
| [`04_roi_model`](notebooks/04_roi_model.ipynb) | Break-even and sensitivity analysis | At what value per unit does support pay for itself? |

All four notebooks run top to bottom on a fresh kernel.

## Results

### 1. The methods recovered the planted productivity effects, but smaller

| Support type | Planted effect (vs None) | Recovered, controlling for tenure and workload | 95% CI |
| :--- | :--- | :--- | :--- |
| Light | +5 | +3.7 | +0.1 to +7.4 |
| Structured | +12 | +8.1 | +4.4 to +11.8 |

Both effects were detected and in the right order, but both estimates came in low, and the Structured interval does not reach the planted +12. With this sample size and noise, a real evaluation could understate the program's effect by about a third.

### 2. The retention model looks accurate but misses most of the people who leave

| | |
| :--- | :--- |
| Model accuracy | **90.8%** |
| Accuracy from predicting "everyone stays" | **88.4%** |
| Leavers the model correctly flagged | **8 of 29 (28%)** |
| Odds ratio for psychological safety | **2.66** per point on the scale |

The model beats doing nothing by 2.4 points of accuracy. Most of the 90.8% comes from the fact that most people stay. It caught 8 of the 29 people who left. For a retention program, those 29 are the people who matter, so accuracy is the wrong headline. A lower probability threshold would catch more leavers at the cost of more false alarms; that trade-off is a decision for the program owner, not the analyst.

Psychological safety was the strongest predictor, but the generator was built that way, so this confirms the code, not a fact about workplaces. The model was also scored on the data it was fit on, with no holdout set.

### 3. The time trend was recovered almost exactly

The generator gave the program group a steeper monthly gain (+2.0 per month) than control (+0.5). The mixed-effects model recovered a control slope of **+0.48** and an additional program slope of **+1.45 per month** (95% CI 1.11 to 1.79), against a planted +1.5. With 120 people measured six times, this design has enough data to detect the effect.

### 4. Whether support "pays for itself" depends on one assumption

The original version of this project reported a single ROI figure. That figure depended entirely on an assumed value of $150 per unit of output. So instead:

- Productivity lift, Structured vs None: **8.44 units per week** (about 439 per year)
- Program cost, assumed: **$3,000 per person per year**
- **Break-even value: $6.83 per unit of output**

| Assumed value per unit | Annual value | ROI |
| :--- | :--- | :--- |
| $5.00 | $2,196 | -27% |
| $6.83 | $3,000 | 0% |
| $10.00 | $4,391 | +46% |
| $25.00 | $10,978 | +266% |
| $150.00 | $65,869 | +2,096% |

The decision question for a program owner is not "what is the ROI?" but "is one unit of output worth more than about $7 to us?" That is a question they can answer and I cannot.

## Limitations

- **Synthetic data cannot tell you real effect sizes.** Every magnitude above is illustrative.
- **The generator has a flaw:** burnout is computed as 70 minus productivity, so by month 6 the program group's average burnout is negative (-1.5), which is impossible on a real scale. A bounded score would fix it.
- **No out-of-sample validation.** The retention model was evaluated on its own training data.
- **The causal structure is simple by design.** Each variable depends on one or two others in a straight line; real workplaces have feedback loops this generator does not model.

## What I learned

- **Plant the answer, then check whether you find it.** It is the fastest way to learn what a method can and cannot detect at a given sample size.
- **Always compare accuracy with the do-nothing baseline,** and report results for the group you actually care about.
- **When a result depends on one assumption, report the break-even point instead of the result.** It moves the conversation to the part only the decision-maker can answer.

## Decision logic

How the outputs would translate into program actions (support allocation, retention risk tiers, scale or redesign rules) is written up in [`docs/decision-logic.md`](docs/decision-logic.md). How the data were generated is in [`docs/methods.md`](docs/methods.md).

## Files

```
notebooks/   four analysis notebooks (each generates its data with a fixed seed)
data/        generated CSVs and the ROI sensitivity table
figures/     charts written by the notebooks
docs/        methods and decision logic
```

## Reproduce it

```bash
pip install -r ../requirements.txt
cd notebooks
jupyter nbconvert --to notebook --execute --inplace *.ipynb
```
