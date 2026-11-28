"""Generate the figures from the same data used to write the study tables."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.dates import DateFormatter, MonthLocator, YearLocator
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import dendrogram

COLORS = ["#344b70", "#e07a43", "#00937d"]
NAMES = ["Equal weight", "Inverse volatility", "ERC"]


def figures(out, corr, clusters, rolling, metrics, nav, allocation):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.labelcolor": "#16283e",
                         "text.color": "#16283e", "figure.facecolor": "white"})

    def save(fig, name):
        fig.savefig(out / f"{name}.png", dpi=165, bbox_inches="tight", pad_inches=.18)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.0), gridspec_kw={"wspace": .38})
    tree = dendrogram(clusters, labels=corr.index.tolist(), ax=axes[1], color_threshold=0,
                      link_color_func=lambda _: "#344b70")
    axes[1].set(title="Average-linkage clustering", ylabel="Correlation distance")
    ordered = corr.iloc[tree["leaves"], tree["leaves"]]
    axes[0].imshow(ordered, cmap="RdBu_r", vmin=-1, vmax=1)
    axes[0].set(xticks=range(4), yticks=range(4), xticklabels=ordered.columns,
                yticklabels=ordered.index, title="Pearson correlation · 2022–2025")
    for i, row in enumerate(ordered.to_numpy()):
        for j, value in enumerate(row):
            axes[0].text(j, i, f"{value:.2f}", ha="center", va="center",
                         color="white" if abs(value) > .63 else "#16283e")
    save(fig, "correlation_clusters")

    fig, ax = plt.subplots(figsize=(11.2, 3.7))
    for column, color in zip(rolling, ["#bb561e", "#7b8690", "#9babc1", "#60839c", "#2d689c", "#008674"]):
        ax.plot(pd.to_datetime(rolling.index), rolling[column], lw=1.3, label=column, color=color)
    ax.axhline(0, color=".65", lw=.8)
    ax.set(ylim=(-1, 1), ylabel="Pearson r", title="60-session rolling correlation")
    ax.legend(ncol=6, loc="upper center", bbox_to_anchor=(.5, -.14), frameon=False, fontsize=10)
    save(fig, "rolling_correlation")

    fig, axes = plt.subplots(2, 2, figsize=(11.2, 5.2), sharex="col")
    for col, split in enumerate(["IS", "OOS"]):
        for (method, frame), color, name in zip(nav[nav.split.eq(split)].groupby("method", sort=False),
                                                 COLORS, NAMES):
            dates = pd.to_datetime(frame.date)
            axes[0, col].plot(dates, frame.nav/100000, color=color, label=name)
            axes[1, col].plot(dates, frame.drawdown*100, color=color)
        axes[0, col].set_title(["2022–2024 · In sample", "2025 · Holdout"][col])
        axes[1, col].xaxis.set_major_locator(YearLocator() if col == 0 else MonthLocator(bymonth=[1, 4, 7, 10]))
        axes[1, col].xaxis.set_major_formatter(DateFormatter("%Y" if col == 0 else "%Y-%m"))
        for ax in axes[:, col]:
            ax.grid(alpha=.18)
    axes[0, 0].set_ylabel("NAV (initial = 1)")
    axes[1, 0].set_ylabel("Drawdown (%)")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=3, loc="lower center", frameon=False)
    fig.subplots_adjust(bottom=.16, hspace=.15, wspace=.25)
    save(fig, "nav_drawdown")

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.5))
    for ax, field, title, factor in zip(axes, ["total_return", "ann_vol", "max_drawdown"],
                                      ["Total return (%)", "Annualized vol. (%)", "Max. drawdown (%)"], [100]*3):
        for i, ((_, frame), color, name) in enumerate(zip(metrics.groupby("method", sort=False),
                                                          COLORS, NAMES)):
            ax.bar(np.arange(4)+(i-1)*.24, frame[field]*factor, width=.22, color=color, label=name)
        ax.axhline(0, color=".6", linewidth=.8)
        ax.set(xticks=range(4), xticklabels=["2022", "2023", "2024", "2025"], title=title)
        ax.grid(axis="y", alpha=.18)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
    fig.subplots_adjust(bottom=.21, wspace=.32)
    save(fig, "annual_comparison")

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.7), sharey=True)
    frame = allocation[allocation.split.eq("OOS")]
    for ax, field, title in zip(axes, ["weight", "risk_share"],
                                ["Initial capital weight (%)", "Estimated variance contribution (%)"]):
        for i, ((_, group), color, name) in enumerate(zip(frame.groupby("method", sort=False), COLORS, NAMES)):
            ax.bar(np.arange(4)+(i-1)*.24, group[field]*100, width=.22, color=color, label=name)
        ax.set(xticks=range(4), xticklabels=group.asset, title=title, ylim=(0, 65))
        ax.grid(axis="y", alpha=.18)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
    fig.subplots_adjust(bottom=.21)
    save(fig, "allocation_2025")
