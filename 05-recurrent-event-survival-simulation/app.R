
# ── PWP Risk Score Dashboard ──────────────────────────────────────────────────
# Visualizes risk_score_hr distributions across strata from a PWP time-varying
# Cox model, with covariate filters and patient drill-down.
# ──────────────────────────────────────────────────────────────────────────────

.libPaths(c("~/R/library", .libPaths()))

library(shiny)
library(bslib)
library(ggplot2)
library(dplyr)
library(DT)
library(survival)

# ── Palette ──────────────────────────────────────────────────────────────────
pal <- list(
  teal      = "#20808D",
  terra     = "#A84B2F",
  dk_teal   = "#1B474D",
  cyan      = "#BCE2E7",
  mauve     = "#944454",
  gold      = "#FFC553",
  olive     = "#848456",
  brown     = "#6E522B",
  bg        = "#F7F6F2",
  surface   = "#FFFFFF",
  text      = "#28251D",
  muted     = "#7A7974"
)
stratum_colors <- c(
  "1" = pal$teal, "2" = pal$terra, "3" = pal$dk_teal,
  "4" = pal$mauve, "5" = pal$gold
)

# ── Load and prepare data ────────────────────────────────────────────────────
raw <- read.csv("data/pwp_tv_data.csv")

# Fit PWP-TV Cox model
fit <- coxph(
  Surv(start, stop, event) ~ afro_hisp + lep + high_risk_zip + bp + strata(stratum),
  data = raw
)

raw$risk_score_lp <- predict(fit, type = "lp")
raw$risk_score_hr <- exp(raw$risk_score_lp)
raw$stratum_f     <- factor(raw$stratum, levels = 1:5,
                            labels = paste("Event", 1:5))

# Patient-level summary
patient_summary <- raw %>%
  group_by(patient_id) %>%
  summarise(
    n_events      = sum(event),
    max_stratum   = max(stratum),
    mean_hr       = round(mean(risk_score_hr), 3),
    max_hr        = round(max(risk_score_hr), 3),
    afro_hisp     = first(afro_hisp),
    lep           = first(lep),
    high_risk_zip = first(high_risk_zip),
    mean_bp       = round(mean(bp), 1),
    total_time    = round(max(stop), 1),
    .groups = "drop"
  )

# ── Shared ggplot theme ──────────────────────────────────────────────────────
theme_pwp <- function() {
  theme_minimal(base_size = 13, base_family = "sans") +
    theme(
      plot.background   = element_rect(fill = pal$bg, color = NA),
      panel.background  = element_rect(fill = pal$bg, color = NA),
      panel.grid.major  = element_line(color = "#E0DDD6", linewidth = 0.3),
      panel.grid.minor  = element_blank(),
      plot.title        = element_text(size = 15, face = "bold", color = pal$text,
                                       margin = margin(b = 4)),
      plot.subtitle     = element_text(size = 11, color = pal$muted,
                                       margin = margin(b = 12)),
      axis.title        = element_text(size = 11, color = pal$muted),
      axis.text         = element_text(size = 10, color = pal$text),
      legend.position   = "top",
      legend.title      = element_text(size = 10, face = "bold"),
      legend.text       = element_text(size = 9),
      strip.text        = element_text(size = 11, face = "bold", color = pal$text),
      plot.margin       = margin(16, 16, 16, 16)
    )
}

# ── UI ───────────────────────────────────────────────────────────────────────
ui <- page_navbar(
  title = "PWP Risk Score Explorer",
  theme = bs_theme(
    version    = 5,
    bg         = pal$bg,
    fg         = pal$text,
    primary    = pal$teal,
    base_font  = font_google("Inter"),
    heading_font = font_google("Inter"),
    font_scale = 0.95
  ),

  # ── Tab 1: Overview ──────────────────────────────────────────────────────
  nav_panel("Overview",
    layout_sidebar(
      sidebar = sidebar(
        title = "Filters",
        width = 280,
        checkboxGroupInput("strata_sel", "Event strata",
          choices  = setNames(1:5, paste("Event", 1:5)),
          selected = 1:5
        ),
        hr(),
        checkboxGroupInput("afro_hisp_sel", "Afro-Hispanic",
          choices  = c("Yes" = 1, "No" = 0),
          selected = c(0, 1)
        ),
        checkboxGroupInput("lep_sel", "LEP status",
          choices  = c("Yes" = 1, "No" = 0),
          selected = c(0, 1)
        ),
        checkboxGroupInput("zip_sel", "High-risk ZIP",
          choices  = c("Yes" = 1, "No" = 0),
          selected = c(0, 1)
        ),
        hr(),
        sliderInput("bp_range", "BP range",
          min = floor(min(raw$bp)), max = ceiling(max(raw$bp)),
          value = c(floor(min(raw$bp)), ceiling(max(raw$bp))),
          step = 1
        ),
        hr(),
        tags$small(
          style = paste0("color:", pal$muted),
          "PWP time-varying Cox model",
          tags$br(),
          paste0("n = ", nrow(raw), " intervals, ",
                 length(unique(raw$patient_id)), " patients")
        )
      ),

      # ── KPI row ──────────────────────────────────────────────────────────
      layout_columns(
        col_widths = c(3, 3, 3, 3),
        value_box(
          title = "Intervals shown",
          value = textOutput("kpi_n", inline = TRUE),
          theme = "primary",
          showcase = icon("layer-group")
        ),
        value_box(
          title = "Patients",
          value = textOutput("kpi_patients", inline = TRUE),
          theme = "primary",
          showcase = icon("users")
        ),
        value_box(
          title = "Median HR",
          value = textOutput("kpi_median", inline = TRUE),
          theme = "primary",
          showcase = icon("chart-line")
        ),
        value_box(
          title = "IQR",
          value = textOutput("kpi_iqr", inline = TRUE),
          theme = "primary",
          showcase = icon("arrows-left-right")
        )
      ),

      # ── Plots ────────────────────────────────────────────────────────────
      layout_columns(
        col_widths = c(6, 6),
        card(
          card_header("Risk Score Distribution"),
          card_body(plotOutput("hist_plot", height = "360px"))
        ),
        card(
          card_header("Distribution by Stratum"),
          card_body(plotOutput("box_plot", height = "360px"))
        )
      ),
      layout_columns(
        col_widths = c(6, 6),
        card(
          card_header("Density by Stratum (overlay)"),
          card_body(plotOutput("density_plot", height = "340px"))
        ),
        card(
          card_header("Risk by Covariate Group"),
          card_body(plotOutput("covariate_plot", height = "340px"))
        )
      )
    )
  ),

  # ── Tab 2: Patient Drill-Down ──────────────────────────────────────────
  nav_panel("Patient Drill-Down",
    layout_sidebar(
      sidebar = sidebar(
        title = "Select Patient",
        width = 280,
        selectInput("patient_id", "Patient ID",
          choices = sort(unique(raw$patient_id)),
          selected = 1
        ),
        hr(),
        uiOutput("patient_info")
      ),
      layout_columns(
        col_widths = c(6, 6),
        card(
          card_header("Risk Trajectory"),
          card_body(plotOutput("trajectory_plot", height = "320px"))
        ),
        card(
          card_header("Patient vs. Population"),
          card_body(plotOutput("compare_plot", height = "320px"))
        )
      ),
      card(
        card_header("Interval Detail"),
        card_body(DT::dataTableOutput("patient_table"))
      )
    )
  ),

  # ── Tab 3: Patient Ranking ─────────────────────────────────────────────
  nav_panel("Patient Ranking",
    card(
      card_header("All Patients — sorted by mean risk score"),
      card_body(DT::dataTableOutput("ranking_table"))
    )
  ),

  # ── Tab 4: Model Summary ──────────────────────────────────────────────
  nav_panel("Model",
    layout_columns(
      col_widths = c(6, 6),
      card(
        card_header("Cox Model Coefficients"),
        card_body(DT::dataTableOutput("coef_table"))
      ),
      card(
        card_header("Forest Plot"),
        card_body(plotOutput("forest_plot", height = "300px"))
      )
    )
  )
)

# ── Server ───────────────────────────────────────────────────────────────────
server <- function(input, output, session) {

  # Filtered data (reactive)
  filt <- reactive({
    raw %>%
      filter(
        stratum      %in% as.integer(input$strata_sel),
        afro_hisp    %in% as.integer(input$afro_hisp_sel),
        lep          %in% as.integer(input$lep_sel),
        high_risk_zip %in% as.integer(input$zip_sel),
        bp >= input$bp_range[1],
        bp <= input$bp_range[2]
      )
  })

  # ── KPIs ─────────────────────────────────────────────────────────────────
  output$kpi_n       <- renderText(nrow(filt()))
  output$kpi_patients <- renderText(length(unique(filt()$patient_id)))
  output$kpi_median  <- renderText(round(median(filt()$risk_score_hr), 3))
  output$kpi_iqr     <- renderText({
    q <- quantile(filt()$risk_score_hr, c(0.25, 0.75))
    paste0(round(q[1], 2), " - ", round(q[2], 2))
  })

  # ── Overview plots ───────────────────────────────────────────────────────
  output$hist_plot <- renderPlot({
    d <- filt()
    req(nrow(d) > 0)
    ggplot(d, aes(x = risk_score_hr)) +
      geom_histogram(bins = 30, fill = pal$teal, color = "white",
                     linewidth = 0.3, alpha = 0.85) +
      geom_vline(aes(xintercept = median(risk_score_hr)),
                 linetype = "dashed", color = pal$terra, linewidth = 0.7) +
      labs(title = "Overall risk_score_hr distribution",
           subtitle = "Dashed line = median",
           x = "Relative Hazard", y = "Count") +
      theme_pwp()
  })

  output$box_plot <- renderPlot({
    d <- filt()
    req(nrow(d) > 0)
    ggplot(d, aes(x = stratum_f, y = risk_score_hr, fill = stratum_f)) +
      geom_boxplot(alpha = 0.8, outlier.size = 1.2, outlier.alpha = 0.5) +
      scale_fill_manual(values = stratum_colors, guide = "none") +
      labs(title = "Risk scores by event stratum",
           subtitle = "Box = IQR, whiskers = 1.5×IQR",
           x = NULL, y = "Relative Hazard") +
      theme_pwp()
  })

  output$density_plot <- renderPlot({
    d <- filt()
    req(nrow(d) > 0)
    ggplot(d, aes(x = risk_score_hr, fill = stratum_f, color = stratum_f)) +
      geom_density(alpha = 0.25, linewidth = 0.6) +
      scale_fill_manual(values = stratum_colors) +
      scale_color_manual(values = stratum_colors) +
      labs(title = "Density of risk scores by stratum",
           x = "Relative Hazard", y = "Density",
           fill = "Stratum", color = "Stratum") +
      theme_pwp()
  })

  output$covariate_plot <- renderPlot({
    d <- filt()
    req(nrow(d) > 0)
    d_long <- d %>%
      mutate(
        `Afro-Hispanic` = ifelse(afro_hisp == 1, "Yes", "No"),
        `LEP`           = ifelse(lep == 1, "Yes", "No"),
        `High-risk ZIP` = ifelse(high_risk_zip == 1, "Yes", "No")
      ) %>%
      tidyr::pivot_longer(
        cols = c(`Afro-Hispanic`, `LEP`, `High-risk ZIP`),
        names_to  = "Covariate",
        values_to = "Level"
      )
    ggplot(d_long, aes(x = Level, y = risk_score_hr, fill = Level)) +
      geom_boxplot(alpha = 0.8) +
      facet_wrap(~Covariate, scales = "free_x") +
      scale_fill_manual(values = c("Yes" = pal$terra, "No" = pal$dk_teal),
                        guide = "none") +
      labs(title = "Risk scores by covariate group",
           x = NULL, y = "Relative Hazard") +
      theme_pwp()
  })

  # ── Patient drill-down ────────────────────────────────────────────────────
  pt_data <- reactive({
    raw %>% filter(patient_id == as.integer(input$patient_id))
  })

  output$patient_info <- renderUI({
    d <- pt_data()
    s <- patient_summary %>% filter(patient_id == as.integer(input$patient_id))
    tags$div(
      style = paste0("font-size: 13px; color:", pal$text),
      tags$p(tags$strong("Events: "),       s$n_events),
      tags$p(tags$strong("Max stratum: "),  s$max_stratum),
      tags$p(tags$strong("Afro-Hispanic: "),ifelse(s$afro_hisp == 1, "Yes", "No")),
      tags$p(tags$strong("LEP: "),          ifelse(s$lep == 1, "Yes", "No")),
      tags$p(tags$strong("High-risk ZIP: "),ifelse(s$high_risk_zip == 1, "Yes", "No")),
      tags$p(tags$strong("Mean BP: "),      s$mean_bp),
      tags$p(tags$strong("Mean HR: "),      s$mean_hr),
      tags$p(tags$strong("Max HR: "),       s$max_hr),
      tags$p(tags$strong("Follow-up: "),    paste0(s$total_time, " time units"))
    )
  })

  output$trajectory_plot <- renderPlot({
    d <- pt_data()
    req(nrow(d) > 0)
    ggplot(d, aes(x = stratum, y = risk_score_hr)) +
      geom_line(color = pal$teal, linewidth = 1) +
      geom_point(aes(shape = factor(event)), color = pal$teal, size = 3.5) +
      scale_shape_manual(values = c("0" = 4, "1" = 16),
                         labels = c("Censored", "Event"),
                         name   = "Status") +
      scale_x_continuous(breaks = 1:5) +
      labs(title = paste("Patient", input$patient_id, "— risk trajectory"),
           subtitle = "Circle = event, X = censored",
           x = "Event Number (stratum)", y = "Relative Hazard") +
      theme_pwp()
  })

  output$compare_plot <- renderPlot({
    d <- pt_data()
    req(nrow(d) > 0)
    ggplot() +
      geom_boxplot(data = raw, aes(x = stratum_f, y = risk_score_hr),
                   fill = pal$cyan, alpha = 0.5, outlier.alpha = 0.3) +
      geom_point(data = d, aes(x = stratum_f, y = risk_score_hr),
                 color = pal$terra, size = 4, shape = 18) +
      labs(title = paste("Patient", input$patient_id, "vs. population"),
           subtitle = "Diamond = patient, box = all patients",
           x = NULL, y = "Relative Hazard") +
      theme_pwp()
  })

  output$patient_table <- DT::renderDataTable({
    d <- pt_data() %>%
      select(stratum, start, stop, event, afro_hisp, lep, high_risk_zip,
             bp, risk_score_lp, risk_score_hr) %>%
      mutate(across(c(start, stop, bp, risk_score_lp, risk_score_hr),
                    ~round(., 3)))
    DT::datatable(d, rownames = FALSE,
      options = list(pageLength = 10, dom = "tip",
                     columnDefs = list(list(className = "dt-center", targets = "_all"))),
      class = "compact stripe"
    )
  })

  # ── Patient ranking table ──────────────────────────────────────────────────
  output$ranking_table <- DT::renderDataTable({
    d <- patient_summary %>%
      arrange(desc(mean_hr)) %>%
      mutate(
        rank = row_number(),
        afro_hisp     = ifelse(afro_hisp == 1, "Yes", "No"),
        lep           = ifelse(lep == 1, "Yes", "No"),
        high_risk_zip = ifelse(high_risk_zip == 1, "Yes", "No")
      ) %>%
      select(rank, patient_id, n_events, max_stratum, mean_hr, max_hr,
             afro_hisp, lep, high_risk_zip, mean_bp, total_time)

    DT::datatable(d, rownames = FALSE,
      colnames = c("Rank", "Patient", "Events", "Max Stratum", "Mean HR",
                    "Max HR", "Afro-Hisp", "LEP", "High-risk ZIP",
                    "Mean BP", "Follow-up"),
      options = list(pageLength = 20, dom = "ftip",
                     columnDefs = list(list(className = "dt-center", targets = "_all"))),
      class = "compact stripe"
    ) %>%
      DT::formatStyle("mean_hr",
        background = DT::styleColorBar(range(patient_summary$mean_hr), pal$cyan),
        backgroundSize = "98% 80%", backgroundRepeat = "no-repeat",
        backgroundPosition = "left"
      )
  })

  # ── Model tab ──────────────────────────────────────────────────────────────
  output$coef_table <- DT::renderDataTable({
    s <- summary(fit)
    cf <- as.data.frame(s$coefficients)
    cf$Variable <- rownames(cf)
    cf <- cf %>%
      select(Variable, coef, `exp(coef)`, `se(coef)`, z, `Pr(>|z|)`) %>%
      mutate(across(where(is.numeric), ~round(., 4)))

    DT::datatable(cf, rownames = FALSE,
      options = list(dom = "t", pageLength = 10,
                     columnDefs = list(list(className = "dt-center", targets = "_all"))),
      class = "compact stripe"
    )
  })

  output$forest_plot <- renderPlot({
    s <- summary(fit)
    cf <- as.data.frame(s$conf.int)
    cf$Variable <- rownames(cf)
    names(cf) <- c("HR", "inv_HR", "lower", "upper", "Variable")
    cf <- cf %>% select(Variable, HR, lower, upper)

    ggplot(cf, aes(x = HR, y = reorder(Variable, HR))) +
      geom_vline(xintercept = 1, linetype = "dashed", color = pal$muted) +
      geom_errorbarh(aes(xmin = lower, xmax = upper),
                     height = 0.2, color = pal$dk_teal, linewidth = 0.7) +
      geom_point(color = pal$teal, size = 3.5) +
      labs(title = "Forest plot — hazard ratios",
           subtitle = "95% confidence intervals, dashed line = HR of 1",
           x = "Hazard Ratio", y = NULL) +
      theme_pwp()
  })
}

# ── Launch ───────────────────────────────────────────────────────────────────
shinyApp(ui, server)
