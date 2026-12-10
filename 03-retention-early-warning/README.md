# Retention Early Warning: A Risk Score a Decision-Maker Can Defend

**Domain:** People analytics, decision analysis
**Tools:** Python (LightGBM, scikit-learn, pandas, matplotlib)
**Data:** Synthetic. 5,000 simulated employees over 24 months, generated inside the script.

![Retention model diagnostics](output/retention_diagnostics.png)

## The question

Most attrition models end with an accuracy score and a list of "high-risk" people. That list is hard to act on: how many people can you actually help, how sure is each score, and is the program worth paying for?

This project builds the model so that **every number it gives a manager can be defended**: probabilities that mean what they say, a threshold set by the real intervention budget, honest about where the model should not be trusted, and an economic case stated as a break-even point rather than an ROI headline.

It is the follow-up to the [workforce simulation study](../04-workforce-simulation-study/), which showed that a simple retention model looked accurate but caught only 8 of 29 leavers.

## How it works

| Step | What it does | Why |
| :--- | :--- | :--- |
| 1. Time-ordered split | Train on months 0 to 14, calibrate on the next slice, test on months 20 to 23 | Attrition data is ordered in time; a random split lets the model peek at the future |
| 2. Leakage guard | Refuses to run if any post-exit field is present (exit interview, notice given, replacement requisition) | Those fields predict leaving perfectly because they happen after it |
| 3. Gradient-boosted model with direction constraints | Risk may only rise with overtime and slow accommodation fixes, and only fall with psychological safety and relative pay | Stops the model learning directions no one could defend to a reviewer |
| 4. Calibration on held-out data | Isotonic calibration on a slice the model never trained on | Raw model scores are not probabilities; a threshold on uncalibrated scores is guesswork |
| 5. Decision curve | Net benefit across thresholds, with bootstrapped intervals | Shows where using the model beats "help everyone" and "help no one" |
| 6. Budget-derived threshold | 300 interventions per cycle sets the cut-off | The threshold comes from the constraint, not from a default of 0.5 |
| 7. Coverage check | Scores only where the model is calibrated; sends the rest to human review | A model should say when it does not know |
| 8. Break-even | The intervention success rate at which the program pays for itself | Avoids an ROI figure that depends on guessed effectiveness |

## Results (held-out test months)

| | |
| :--- | :--- |
| Base rate of leaving within 90 days | 6.4% |
| AUC | **0.734** |
| PR-AUC | **0.186** (about 3x the base rate) |
| Calibration error (ECE) after calibration | **0.0070** |
| Threshold implied by a 300-intervention budget | **0.222** |
| People flagged / actually at risk | **300 / 88** (precision 29.3%) |
| Range where the model beats both defaults (90% confidence) | thresholds **0.04 to 0.44** |
| Share of people the model is entitled to score | **80%**; the other 20% go to human review |
| **Break-even intervention success rate** | **10.9%**: the program pays for itself if it keeps 10 of the 88 correctly flagged people |

**What the direction constraints bought:** without them, 83 to 100 percent of individual risk curves moved the wrong way on at least one feature (for example, more psychological safety raising predicted risk). With them, 0 percent did, and AUC was essentially unchanged (0.731 to 0.734).

## Team mode

Setting `UNIT = "team"` moves the decision from individuals to teams: which teams' working conditions should be fixed first. Team results are reported only for teams of 10 or more people, because a small team's leaving rate can identify individuals. The team ranking is in [`output/team_report.csv`](output/team_report.csv).

On the test window, predicted and actual team leaving rates had a rank correlation of **0.45**, and ranking teams by expected value captured **36%** of the gain available between choosing teams at random and choosing with perfect hindsight. Of 117 teams, 15 were too small to report on their own and are pooled with a sibling team.

## The economics are inputs, not findings

The cost of an exit ($75,000), the cost of one intervention ($250), the annual cost of the tool ($250,000) and the share of exits an intervention could prevent (45%) are assumptions set at the top of the script. They drive the break-even figure far more than the model does. Change them to match a real organization before reading anything into the economics.

## Limitations

- **Synthetic data.** The relationships were written into the generator, including threshold effects (overtime above 45 hours, accommodation fixes slower than 30 days). The model finding them shows the pipeline works, not that these effects exist anywhere.
- **The "energy balance" measure is experimental.** The script tests whether a self-reported energy measure could stand in for exits when judging an intervention. It passed for overtime fixes and failed for accommodation fixes, and the test is associational, not experimental.
- **Self-report undercounts strain.** In the simulation, 15% of people under-report; among them, self-report caught 5% of those truly drained versus 28% in reality.
- **No fairness audit yet.** Before real use, error rates should be compared across groups.

## Privacy and use

Risk scores are for deciding where to offer support and where to fix working conditions, never for performance management. Individual energy scores are reported only as team averages and shares.

## What I learned

- **Calibration is what licenses a threshold.** A ranked list is not enough when the budget is fixed.
- **Let the budget set the cut-off.** The threshold then has a meaning a manager can follow: "these are the 300 people we can reach."
- **Break-even beats ROI.** Nobody knows how well an intervention works before trying it; everybody can judge whether 11% is plausible.

## Run it

```bash
pip install -r ../requirements.txt
python retention_early_warning.py     # writes output/
```

Runs in a few minutes. If LightGBM is not installed, the script falls back to scikit-learn's gradient boosting.
