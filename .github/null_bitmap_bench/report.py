# Merge the interleaved rounds, then write the markdown tables (report.md) and the
# chart (null_bitmap.png) in the same format as the Apple M4 figures.
import glob
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator
import numpy as np

out = sys.argv[1]


def load(v):
    merged = {}
    for path in sorted(glob.glob(f"{out}/{v}_round*.json")):
        for k, samples in json.load(open(path))["res"].items():
            merged.setdefault(k, []).extend(samples)
    return merged


before, after = load("before"), load("after")
env = open(f"{out}/env.txt").read().strip()
cpu = env.splitlines()[0].removeprefix("cpu: ")
n_runs = len(next(iter(before.values())))

cases = [("float64 from_pandas", "`float64`, `from_pandas=True`", "float64, from_pandas=True"),
         ("datetime64", "`datetime64` (NaT)", "datetime64 (NaT)"),
         ("float64 mask=", "`float64`, `mask=`", "float64, mask=")]
rates = [("0", "0%"), ("0.01", "1%"), ("0.05", "5%"), ("0.5", "50%"),
         ("0.9", "90%"), ("1.0", "100%"), ("sparse", "10 nulls")]
layouts = [("", "Contiguous"), (" strided", "Strided (stride of 2 elements)")]


def fmt(x):
    return f"{x:.1f}" if x >= 10 else f"{x:.2f}"


lines = [f"Benchmark: `pa.array(...)` on 25,920,000 values, {cpu}, median of {n_runs} runs.",
         "Before: pyarrow 26.0.1. After: 26.0.1 with this patch. Both built from source "
         "in the same job against the same Arrow C++.", ""]
for suffix, title in layouts:
    lines += [f"**{title}**: median ms, before → after (speedup)", "",
              "| Null ratio | " + " | ".join(c[1] for c in cases) + " |",
              "|---|" + "---|" * len(cases)]
    for r, label in rates:
        cells = []
        for key, _, _ in cases:
            mb = np.median(before[f"{key}{suffix}|{r}"])
            ma = np.median(after[f"{key}{suffix}|{r}"])
            cells.append(f"{fmt(mb)} → {fmt(ma)} (×{mb / ma:.1f})")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append("")
lines += ["Strided `float64` and `datetime64` times include copying the values to a "
          "contiguous buffer. In the `mask=` case only the mask is strided.", "",
          "```", env, "```"]
open(f"{out}/report.md", "w").write("\n".join(lines) + "\n")

# Chart: same layout as the M4 one.
rng = np.random.default_rng(0)


def median_ci(samples, n_boot=10_000):
    s = np.asarray(samples)
    boots = np.median(rng.choice(s, (n_boot, s.size)), axis=1)
    return np.median(s), *np.percentile(boots, [2.5, 97.5])


plot_rates = [r for r, _ in rates if r != "sparse"]
x = np.array([float(r) * 100 for r in plot_rates])
TEXT, TEXT2, GRID, SURF = "#191919", "#666666", "#e6e6e6", "#ffffff"
series = [("before (pyarrow 26.0.1)", before, "#f47230"),
          ("after (patched)", after, "#257de0")]
plt.rcParams.update({"font.size": 10, "text.color": TEXT, "axes.labelcolor": TEXT2,
                     "xtick.color": TEXT2, "ytick.color": TEXT2})
fig, axes = plt.subplots(2, 3, figsize=(15, 8.4), sharey=True, facecolor=SURF)
all_meds = []
for row, (suffix, row_title) in enumerate(layouts):
    for col, (key, _, col_title) in enumerate(cases):
        ax = axes[row, col]
        meds = []
        for label, data, color in series:
            med, lo, hi = np.array([median_ci(data[f"{key}{suffix}|{r}"])
                                    for r in plot_rates]).T
            meds.append(med)
            ax.errorbar(x, med, yerr=[med - lo, hi - med], fmt="none", ecolor=color,
                        alpha=0.5, elinewidth=1.2, capsize=4, capthick=1.2, zorder=2)
            ax.plot(x, med, color=color, linewidth=2, marker="o", markersize=7,
                    markeredgecolor=SURF, markeredgewidth=1.5, zorder=3, label=label,
                    clip_on=False)
        all_meds += [*meds[0], *meds[1]]
        for i in (0, 3, 4, 5):
            sp = meds[0][i] / meds[1][i]
            ax.text(x[i], meds[0][i] * 1.35, f"×{sp:.0f}" if sp >= 10 else f"×{sp:.1f}",
                    ha="center", va="bottom", fontsize=8.5, color=TEXT2)
        ax.set_yscale("log")
        ax.set_xticks(range(0, 101, 10), [f"{t}%" for t in range(0, 101, 10)], fontsize=8.5)
        ax.set_xlim(-4, 104)
        ax.set_title(f"{col_title}\n{row_title}", fontsize=10.5, color=TEXT, loc="left")
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
        ax.tick_params(length=0)
        if col == 0:
            ax.set_ylabel("time (ms, log scale, lower is better)")
        if row == 1:
            ax.set_xlabel("null ratio")
ticks = [t for t in (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500)
         if min(all_meds) / 2 <= t <= max(all_meds) * 2]
for ax in axes.flat:
    ax.set_ylim(min(all_meds) * 0.7, max(all_meds) * 2.4)
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_major_formatter(FixedFormatter([f"{t:g}" for t in ticks]))
    ax.yaxis.set_minor_locator(NullLocator())
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper left", ncol=2, frameon=False,
           bbox_to_anchor=(0.01, 0.955))
fig.suptitle(f"pa.array() null bitmap: before vs after, 25.9M values ({cpu}, "
             f"{n_runs} runs per point)", x=0.01, ha="left", fontsize=13, color=TEXT)
fig.text(0.01, 0.003,
         "Dot = median; error bar = 95% bootstrap confidence interval of the median. "
         "×N = median speedup (at 0%, 50%, 90%, 100%).\n"
         "Strided float64 and datetime64 times also include copying the values to a "
         "contiguous buffer; in the mask= case only the mask is strided.",
         fontsize=8.5, color=TEXT2)
fig.tight_layout(rect=(0, 0.035, 1, 0.94))
fig.savefig(f"{out}/null_bitmap.png", dpi=150, facecolor=SURF)
print("\n".join(lines))
