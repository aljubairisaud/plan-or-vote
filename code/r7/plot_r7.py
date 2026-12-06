"""Main figure (C4): tokens per run vs reliability, one row per experiment.
Usage: python plot_r7.py out.pdf r7_cal_m1 r7_meet_m1 [r7_cal_m2s300 ...]"""
import json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).parent / "results"
TITLES = {"np_calendar": "Calendar", "np_meeting": "Meeting"}
COL = {"B": "#1f77b4", "C": "#d62728", "D": "#2ca02c", "Bb": "#9467bd", "T0": "#8c564b", "S5": "#e377c2"}
METRICS = [("pass_run", "pass/run"), ("pass3", r"pass$^3$")]

out, exps = sys.argv[1], sys.argv[2:]
fig, axes = plt.subplots(len(exps), 2, figsize=(7, 2.6 * len(exps)), squeeze=False)
for row, exp in zip(axes, exps):
    d = json.loads((R / f"analysis_{exp}.json").read_text())
    c = d["curve"]
    model = "Qwen2.5-7B" if "m2" in exp else "gpt-4o-mini"
    vk = sorted((k for k in c if k.startswith("V")), key=lambda k: int(k[1:]))
    for ax, (m, lab) in zip(row, METRICS):
        x = [c[k]["tokens"] for k in vk]
        ax.plot(x, [c[k][m] for k in vk], "-o", color="0.3", ms=4, label="vote $V_k$")
        ax.fill_between(x, [c[k][m + "_ci"][0] for k in vk], [c[k][m + "_ci"][1] for k in vk], color="0.3", alpha=0.15, lw=0)
        for k in vk:
            ax.annotate(k, (c[k]["tokens"], c[k][m]), textcoords="offset points", xytext=(3, -10), fontsize=7, color="0.3")
        for a, col in COL.items():
            if a in c:
                v = c[a]
                ax.errorbar(v["tokens"], v[m], yerr=[[v[m] - v[m + "_ci"][0]], [v[m + "_ci"][1] - v[m]]],
                            fmt="s", color=col, ms=5, capsize=2, label=a)
        ax.set_title(f"{TITLES.get(d['family'], d['family'])}, {model}", fontsize=9)
        ax.set_xlabel("mean tokens per run", fontsize=8)
        ax.set_ylabel(lab, fontsize=8)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)
handles, labels = {}, {}
for ax in axes.flat:
    for h, l in zip(*ax.get_legend_handles_labels()):
        handles.setdefault(l, h)
fig.legend(handles.values(), handles.keys(), loc="lower center", ncol=len(handles), fontsize=7, frameon=False)
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(out)
print("wrote", out)
