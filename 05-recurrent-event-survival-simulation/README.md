# Repeat Involuntary Examinations After Discharge: A Survival-Analysis Design Study

**Domain:** Health services research, study design
**Tools:** R (survival, dplyr), Shiny
**Data:** Simulated. Every effect below was planted by the generator. Nothing here is a finding about real patients.

![Time to readmission by modeled risk tertile](figures/km_by_risk_group.png)

## What this is

This is part of my independent research on repeat involuntary psychiatric examinations (in Florida, Baker Act examinations). Before analyzing real records, I wanted to know whether my planned method could detect the effects I care about at a realistic sample size. So I simulated data with known effects, fitted the models, and checked what came back.

## The design

- **Clock:** starts at discharge.
- **Event:** readmission for another involuntary examination.
- **Repeat events:** one person can be readmitted several times, and each readmission may change the risk of the next. I used **Prentice-Williams-Peterson (PWP) models**, which handle ordered repeat events by stratifying on event number.
- **Two time scales:** *total time* (since the first discharge) and *gap time* (since the most recent discharge). I fit both because they answer different questions: how fast people return overall, versus how fast they return after each stay.
- **Competing risk:** death ends follow-up and would bias a naive model. A Fine-Gray model is drafted in the script but not yet run, because the generator does not simulate deaths yet.

## What I planted

| Factor | Planted hazard ratio |
| :--- | :--- |
| Black or Hispanic patient (`afro_hisp`) | 1.5 |
| Limited English proficiency (`lep`) | 1.3 |
| High-risk ZIP code (`high_risk_zip`) | 1.4 |
| All three together | extra x2.0 |
| Each prior readmission | +20 percent |
| Blood pressure (`bp`, placeholder) | no effect |

## Results (100 simulated patients, 355 intervals, 294 readmissions)

| Model | Factor | Planted | Recovered | 95% CI |
| :--- | :--- | :--- | :--- | :--- |
| PWP total time | afro_hisp | 1.5 | 1.74 | 1.28 to 2.36 |
| | lep | 1.3 | 1.66 | 1.29 to 2.13 |
| | high_risk_zip | 1.4 | 1.53 | 1.16 to 2.01 |
| | bp | 1.0 | 0.99 | 0.98 to 1.01 |
| PWP gap time | afro_hisp | 1.5 | 1.77 | 1.36 to 2.31 |
| | lep | 1.3 | 1.69 | 1.32 to 2.17 |
| | high_risk_zip | 1.4 | 1.56 | 1.19 to 2.04 |
| | bp | 1.0 | 1.00 | 0.98 to 1.01 |

**Three-way interaction** (planted 2.0): recovered **0.82**, 95% CI 0.27 to 2.47.

Proportional hazards held for every term (global test p = 0.53).

## What the simulation taught me

1. **The main effects were detected but overstated.** All three came in above their planted values. The likely cause: the extra risk for people with all three factors was not in these models, so it leaked into the main effects. For lep in the gap-time model, the planted value fell outside the interval. A real analysis that leaves out a true interaction would overstate the separate effects.
2. **The interaction cannot be estimated at this size.** With prevalences of 30, 40 and 30 percent, about 3.6 percent of patients carry all three factors. That is **4 people out of 100**. The estimate pointed the wrong way, with an interval covering everything from strongly protective to more than double the risk. Studying that subgroup needs a much larger sample, or a design that oversamples it.
3. **The placeholder behaved correctly.** Blood pressure had no planted effect and came back at 1.0, so the model is not inventing effects.

## Limitations

- Simulated data only. The hazard ratios are inputs I chose, not estimates of anything real.
- Time is in simulated units scaled to resemble days.
- The competing-risk section (death) is a draft and is not run.
- In a real study, race, ethnicity and language would come from recorded data with documented definitions, and the analysis would need to separate the effect of group membership from the effect of how the system treats that group.

## Run it

```bash
Rscript R/pwp_simulation.R     # writes data/ and figures/, prints the recovery table
```

`app.R` is a Shiny dashboard for exploring the simulated data (`shiny::runApp()` from this folder). It needs the shiny, bslib, DT, dplyr and survival packages. It has not been tested since the reorganization.

## Files

```
R/pwp_simulation.R        generator, models, recovery check, KM figure, drafted competing-risk code
app.R                     Shiny explorer
data/pwp_tv_data.csv      simulated intervals with risk scores
data/parameter_recovery.csv   planted vs recovered table
figures/                  Kaplan-Meier curves
```
