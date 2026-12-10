# Recurrent-event survival simulation: repeat involuntary examinations after discharge
# ------------------------------------------------------------------------------
# Purpose: test a study design BEFORE real data exists. Every effect below is
# planted by the generator. Results show whether the models can recover them at
# this sample size. They are NOT findings about any real population.
#
# Clock: starts at discharge. Event: readmission (a repeat involuntary exam).
# Death would be a competing risk; that analysis is drafted in Section 7 and
# is not yet run, because the generator does not simulate deaths.
#
# Run from the project folder:  Rscript R/pwp_simulation.R
# Requires: survival, dplyr

suppressPackageStartupMessages({
  library(survival)
  library(dplyr)
})

set.seed(42)
dir.create("data", showWarnings = FALSE)
dir.create("figures", showWarnings = FALSE)

## 1. Data generator ------------------------------------------------------------
# Planted hazard multipliers (the "truth" the models should recover):
#   afro_hisp 1.5, lep 1.3, high_risk_zip 1.4, extra x2.0 if all three are present,
#   and hazard rises 20 percent with each prior readmission.
# bp is a placeholder time-varying covariate with NO planted effect.

generate_pwp_data <- function(n_patients = 100, max_events = 5) {
  rows <- vector("list", n_patients * max_events)
  i <- 0
  for (p_id in seq_len(n_patients)) {
    afro_hisp     <- rbinom(1, 1, 0.3)
    lep           <- rbinom(1, 1, 0.4)
    high_risk_zip <- rbinom(1, 1, 0.3)
    t_now <- 0
    for (k in seq_len(max_events)) {
      hz <- 1.0
      if (afro_hisp == 1)     hz <- hz * 1.5
      if (lep == 1)           hz <- hz * 1.3
      if (high_risk_zip == 1) hz <- hz * 1.4
      if (afro_hisp == 1 && lep == 1 && high_risk_zip == 1) hz <- hz * 2.0
      hz <- hz * (1 + 0.2 * (k - 1))

      bp       <- rnorm(1, mean = 120 + 5 * k, sd = 10)
      base_gap <- 1000 / sqrt(k)
      gap      <- rexp(1, rate = hz / base_gap)
      event    <- rbinom(1, 1, 0.8)   # 20 percent of intervals end censored

      i <- i + 1
      rows[[i]] <- data.frame(patient_id = p_id, stratum = k,
                              start = t_now, stop = t_now + gap, event = event,
                              afro_hisp = afro_hisp, lep = lep,
                              high_risk_zip = high_risk_zip, bp = bp)
      t_now <- t_now + gap
      if (event == 0) break
    }
  }
  do.call(rbind, rows[seq_len(i)])
}

df <- generate_pwp_data()
cat("Patients:", length(unique(df$patient_id)), " Intervals:", nrow(df),
    " Readmissions:", sum(df$event), "\n")
all_three <- df |> distinct(patient_id, afro_hisp, lep, high_risk_zip) |>
  summarise(n = sum(afro_hisp * lep * high_risk_zip)) |> pull(n)
cat("Patients with all three risk factors:", all_three, "\n\n")

## 2. PWP total-time model (time since discharge) -------------------------------
fit_tt <- coxph(Surv(start, stop, event) ~ afro_hisp + lep + high_risk_zip + bp +
                  strata(stratum) + cluster(patient_id), data = df)

## 3. PWP gap-time model (time since previous readmission) ----------------------
fit_gt <- coxph(Surv(stop - start, event) ~ afro_hisp + lep + high_risk_zip + bp +
                  strata(stratum) + cluster(patient_id), data = df)

## 4. Planted versus recovered --------------------------------------------------
planted <- c(afro_hisp = 1.5, lep = 1.3, high_risk_zip = 1.4, bp = 1.0)
recovery <- function(fit, label) {
  ci <- exp(confint(fit))
  data.frame(model = label, term = names(planted), planted_HR = planted,
             recovered_HR = round(exp(coef(fit))[names(planted)], 2),
             ci_low = round(ci[names(planted), 1], 2),
             ci_high = round(ci[names(planted), 2], 2),
             row.names = NULL)
}
rec <- rbind(recovery(fit_tt, "PWP total time"), recovery(fit_gt, "PWP gap time"))
rec$planted_in_ci <- rec$planted_HR >= rec$ci_low & rec$planted_HR <= rec$ci_high
print(rec)
write.csv(rec, "data/parameter_recovery.csv", row.names = FALSE)

## 5. Can this sample detect the three-way interaction? -------------------------
fit_int <- coxph(Surv(stop - start, event) ~ afro_hisp * lep * high_risk_zip +
                   strata(stratum) + cluster(patient_id), data = df)
int_term <- "afro_hisp:lep:high_risk_zip"
cat("\nThree-way interaction (planted HR 2.0): recovered",
    round(exp(coef(fit_int))[int_term], 2), " 95% CI",
    paste(round(exp(confint(fit_int))[int_term, ], 2), collapse = " to "), "\n")

cat("\nProportional hazards check (gap-time model):\n")
print(cox.zph(fit_gt))

## 6. Risk tertiles and Kaplan-Meier curves -------------------------------------
df$risk_score_lp <- predict(fit_tt, type = "lp")
df$risk_score_hr <- exp(df$risk_score_lp)
df$risk_group <- cut(df$risk_score_lp,
                     breaks = quantile(df$risk_score_lp, c(0, 1/3, 2/3, 1)),
                     include.lowest = TRUE, labels = c("Low", "Medium", "High"))

# The Shiny app (app.R) reads this file
write.csv(df[, setdiff(names(df), "risk_group")], "data/pwp_tv_data.csv", row.names = FALSE)

km <- survfit(Surv(stop - start, event) ~ risk_group, data = df)
cols <- c("#7A9CC6", "#2F6DB5", "#16365C")
png("figures/km_by_risk_group.png", width = 1400, height = 1000, res = 200)
par(mar = c(5, 4.5, 4, 1), family = "sans")
plot(km, col = cols, lwd = 2, xlab = "Time since previous discharge (simulated days)",
     ylab = "Share not yet readmitted", main = "Time to readmission by modeled risk tertile",
     cex.main = 1, font.main = 1, bty = "l")
legend("topright", legend = levels(df$risk_group), col = cols, lwd = 2, bty = "n",
       title = "Risk tertile")
mtext("Simulated data: effects are planted by the generator, not observed.",
      side = 1, line = 4, adj = 0, cex = 0.7, col = "#6B6862")
invisible(dev.off())

## 7. DRAFT, not run: competing risk of death ------------------------------------
# Needs one row per discharge with: time, status (0 censored, 1 readmission,
# 2 death). The generator above does not simulate deaths yet.
# Note: status and time are outcomes and must NOT be passed as covariates.
if (FALSE) {
  library(cmprsk)
  fg_fit <- crr(ftime = df_cr$time, fstatus = df_cr$status,
                cov1 = df_cr[, c("afro_hisp", "lep", "high_risk_zip")],
                failcode = 1, cencode = 0)
  summary(fg_fit)
  cox_readmit <- coxph(Surv(time, status == 1) ~ afro_hisp + lep + high_risk_zip, data = df_cr)
  cox_death   <- coxph(Surv(time, status == 2) ~ afro_hisp + lep + high_risk_zip, data = df_cr)
}
