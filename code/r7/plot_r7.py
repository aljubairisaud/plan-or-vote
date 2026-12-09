"""Main figure (C4): tokens per run vs reliability, one row per experiment.
Journal style (Pattern Analysis and Applications): no titles inside the figure (panel letters only, rows are
explained in the caption), Arial 8 pt, 174 mm wide, every method has its own marker so the figure works
in black and white and for colour-blind readers.
Usage: python plot_r7.py out.pdf r7_cal_m1 r7_meet_m1 [r7_cal_m2full ...]"""
import json, string, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
                     "font.size": 8, "pdf.fonttype": 42, "mathtext.fontset": "custom",
                     "mathtext.rm": "Arial", "mathtext.it": "Arial:italic", "mathtext.bf": "Arial:bold"})  # fonttype 42 embeds TrueType fonts
R = Path(__file__).parent / "results"
STYLE = {"B": ("#1f77b4", "s"), "C": ("#d62728", "^"), "D": ("#2ca02c", "D"),
         "Bb": ("#9467bd", "v"), "T0": ("#8c564b", "P"), "S5": ("#e377c2", "X")}
NAMES = {"B": "B plan-then-act", "C": "C check-and-replan", "D": "D decompose",
         "Bb": "Bb blind planner", "T0": "T0 temperature 0", "S5": "S5 5-shot"}
METRICS = [("pass_run", "pass/run"), ("pass3", r"pass$^3$")]

out, exps = sys.argv[1], sys.argv[2:]
fig, axes = plt.subplots(len(exps), 2, figsize=(174 / 25.4, 2.3 * len(exps)), squeeze=False)
for row, exp in zip(axes, exps):
    c = json.loads((R / f"analysis_{exp}.json").read_text())["curve"]
    vk = sorted((k for k in c if k.startswith("V")), key=lambda k: int(k[1:]))
    for ax, (m, lab) in zip(row, METRICS):
        x = [c[k]["tokens"] for k in vk]
        ax.plot(x, [c[k][m] for k in vk], "-o", color="0.25", ms=4, mfc="white", label="vote $V_k$ (95% band)")
        ax.fill_between(x, [c[k][m + "_ci"][0] for k in vk], [c[k][m + "_ci"][1] for k in vk], color="0.25", alpha=0.15, lw=0)
        for k in vk:
            ax.annotate(k, (c[k]["tokens"], c[k][m]), textcoords="offset points", xytext=(3, -10), fontsize=7, color="0.25")
        for a, (col, mk) in STYLE.items():
            if a in c:
                v = c[a]
                ax.errorbar(v["tokens"], v[m], yerr=[[v[m] - v[m + "_ci"][0]], [v[m + "_ci"][1] - v[m]]],
                            fmt=mk, color=col, ms=5, capsize=2, label=NAMES[a])
        ax.set_xlabel("mean tokens per run")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
for i, ax in enumerate(axes.flat):
    ax.text(-0.16, 1.02, f"({string.ascii_lowercase[i]})", transform=ax.transAxes, fontweight="bold", va="bottom")
handles = {}
for ax in axes.flat:
    for h, l in zip(*ax.get_legend_handles_labels()):
        handles.setdefault(l, h)
fig.legend(handles.values(), handles.keys(), loc="lower center", ncol=4, frameon=False)
fig.tight_layout(rect=(0, 0.07, 1, 1))
fig.savefig(out)
print("wrote", out)
