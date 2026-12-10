# Decision Logic: From Model Output to Program Action

The models in this project are only useful if their outputs map to something a program owner would do. This document sets out those rules. The thresholds are starting points for a real program to adjust, not findings.

## 1. Allocating support (notebook 01)

**Model:** ANOVA with Tukey post-hoc, then OLS controlling for tenure and workload.

| If | Then |
| :--- | :--- |
| Structured support beats None, the effect holds after controls, and the confidence interval excludes zero | Offer Structured support first to teams where output matters most |
| Light support beats None but Structured does not beat Light | Use Light support; the extra cost of Structured is not justified |
| No support type beats None after controls | Do not scale; look for what the raw difference was really measuring (tenure, workload) |

Note from the simulation: the methods detected the planted effects but estimated them about a third too low. A real evaluation should expect to understate effects at this sample size.

## 2. Flagging retention risk (notebook 02)

**Model:** logistic regression on training hours, psychological safety and performance.

| Predicted probability of staying | Tier | Action |
| :--- | :--- | :--- |
| 0.80 or higher | Low risk | Normal check-ins |
| 0.60 to 0.80 | Moderate | Manager conversation this month |
| 0.40 to 0.60 | Elevated | Targeted support: workload review, mentoring |
| Below 0.40 | High | Retention plan within two weeks |

**Before using these tiers:** at the default 0.5 threshold the model caught only 8 of 29 people who left. Set the threshold by how many missed leavers the program can accept, then check recall again. A tier system built on a model that misses most leavers will look reassuring and be wrong.

## 3. Deciding whether to fund the program (notebook 04)

**Calculation:** break-even value per unit = program cost / (weekly lift x 52).

| If | Then |
| :--- | :--- |
| The program owner values one unit of output well above the break-even value (here about $6.83), and the time trend is rising | Scale the program |
| Value per unit is close to break-even, or the time trend is flat | Keep the program but cut delivery cost |
| Value per unit is below break-even, or there is no measurable lift | Redesign or stop |

## 4. Order of questions

1. **Does support change output?** (notebook 01)
2. **Do the gains last or grow?** (notebook 03)
3. **Is it worth the cost?** (notebook 04)
4. **Who is at risk regardless?** (notebook 02)

The order matters: there is no point modeling ROI for a lift that disappears after three months.
