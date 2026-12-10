"""Draw the two figures for the README from synthetic_kpi_submissions.csv."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

INK, MUTED, GRID, BAR = "#28251D", "#6B6862", "#E4E1DA", "#2F6DB5"
CAPTION = "Synthetic data built to reproduce the original program totals at each cutoff."
CUTOFFS = [("Apr 24\nofficial cutoff", "2018-04-24"),
           ("Apr 30\nmonth-end", "2018-04-30"),
           ("May 5\nlate submissions", "2018-05-05")]

df = pd.read_csv("synthetic_kpi_submissions.csv", parse_dates=["date"])
totals = [int(df.loc[df.date <= d, "kpi"].sum()) for _, d in CUTOFFS]

def style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)

# Figure 1: one program, three totals
fig, ax = plt.subplots(figsize=(6, 4), dpi=200)
bars = ax.bar([c[0] for c in CUTOFFS], totals, width=0.5, color=BAR)
for b, t in zip(bars, totals):
    pct = "" if t == totals[0] else f"  (+{t / totals[0] - 1:.0%})"
    ax.text(b.get_x() + b.get_width() / 2, t + 12, f"{t}{pct}",
            ha="center", va="bottom", color=INK, fontsize=10, fontweight="bold")
style(ax)
ax.set_ylim(0, 850)
ax.set_ylabel("Program total (KPI units)", color=MUTED, fontsize=9)
ax.set_title("Program KPI total by reporting cutoff", color=INK, fontsize=12,
             fontweight="bold", loc="left", pad=12)
fig.text(0.01, 0.01, CAPTION, color=MUTED, fontsize=7.5)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig("../figures/cutoff_totals.png")

# Figure 2: cumulative total over time, cutoffs marked
daily = df.groupby("date")["kpi"].sum().cumsum()
fig, ax = plt.subplots(figsize=(7, 4), dpi=200)
ax.plot(daily.index, daily.values, color=BAR, linewidth=2, marker="o", markersize=4)
for label, d in CUTOFFS:
    ts = pd.Timestamp(d)
    ax.axvline(ts, color=MUTED, linewidth=1, linestyle=(0, (3, 3)))
    ax.text(ts, 30, label.replace("\n", " "), rotation=90, va="bottom", ha="right",
            color=MUTED, fontsize=8)
style(ax)
ax.set_ylim(0, 1250)
ax.set_ylabel("Cumulative KPI units", color=MUTED, fontsize=9)
ax.set_title("Cumulative program total, with the three cutoffs", color=INK,
             fontsize=12, fontweight="bold", loc="left", pad=12)
import matplotlib.dates as mdates
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
fig.text(0.01, 0.01, CAPTION, color=MUTED, fontsize=7.5)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig("../figures/cumulative_with_cutoffs.png")
print("totals:", totals)
