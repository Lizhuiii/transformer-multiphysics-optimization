"""Render the 2D transformer cross-section from the shared design model."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle

from build_femm_model import build_geometry
from em_model import TransformerDesign

plt.rcParams.update(
    {
        "font.family": "Times New Roman",
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "legend.fontsize": 7.5,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
    }
)


def draw(design: TransformerDesign, output: Path) -> None:
    geometry = build_geometry(design)
    fig, (ax, detail) = plt.subplots(
        1,
        2,
        figsize=(8.6, 5.0),
        gridspec_kw={"width_ratios": [1.65, 1.0]},
    )

    air = geometry["air"]
    core = geometry["core"]
    left_window = geometry["left_window"]
    right_window = geometry["right_window"]
    regions = geometry["winding_regions"]

    def rect(region, **kwargs):
        x1, y1, x2, y2 = region
        ax.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, **kwargs))

    rect(air, facecolor="white", edgecolor="0.45", linewidth=1.2, linestyle="--")
    rect(core, facecolor="0.82", edgecolor="black", linewidth=1.2)
    rect(left_window, facecolor="white", edgecolor="black", linewidth=0.9)
    rect(right_window, facecolor="white", edgecolor="black", linewidth=0.9)

    colors = {
        "primary_left": "#2f75b5",
        "primary_right": "#2f75b5",
        "secondary_left": "#c55a11",
        "secondary_right": "#c55a11",
    }
    for name, region in regions.items():
        rect(region, facecolor=colors[name], edgecolor="black", linewidth=0.6, alpha=0.88)

    ax.annotate("core", (-0.10, design.core_h / 2.0 - design.yoke_h / 2.0),
                ha="center", va="center", fontsize=10, color="black")
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(air[0] - 0.015, air[2] + 0.015)
    ax.set_ylim(air[1] - 0.015, air[3] + 0.015)
    ax.set_anchor("C")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_title("Transformer cross-section")
    ax.grid(True, linewidth=0.3, alpha=0.35)
    ax.legend(
        handles=[
            Patch(facecolor="0.82", edgecolor="black", label="core"),
            Patch(facecolor="#2f75b5", edgecolor="black", label="primary"),
            Patch(facecolor="#c55a11", edgecolor="black", label="secondary"),
        ],
        loc="upper right",
        fontsize=7.5,
        frameon=True,
    )
    detail.add_patch(
        Rectangle(
            (right_window[0], right_window[1]),
            right_window[2] - right_window[0],
            right_window[3] - right_window[1],
            facecolor="white",
            edgecolor="black",
            linewidth=0.8,
        )
    )
    for name in ("primary_right", "secondary_right"):
        region = regions[name]
        detail.add_patch(
            Rectangle(
                (region[0], region[1]),
                region[2] - region[0],
                region[3] - region[1],
                facecolor=colors[name],
                edgecolor="black",
                linewidth=0.5,
                alpha=0.9,
            )
        )
    detail.set_xlim(right_window[0] - 0.003, right_window[2] + 0.003)
    detail.set_ylim(right_window[1] - 0.005, right_window[3] + 0.005)
    detail.set_aspect("equal", adjustable="box")
    detail.set_xlabel("x (m)")
    detail.set_ylabel("y (m)")
    detail.grid(True, linewidth=0.3, alpha=0.35)
    detail.set_title("Winding detail")
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot the transformer 2D geometry")
    parser.add_argument("--output", type=Path, default=Path("figures/fig_03_01_geometry.png"))
    parser.add_argument("--core-w", type=float, default=0.12)
    parser.add_argument("--window-h", type=float, default=0.24)
    parser.add_argument("--turns", type=int, default=300)
    parser.add_argument("--wire-r", type=float, default=0.001)
    parser.add_argument("--h-conv", type=float, default=10.0)
    args = parser.parse_args()

    design = TransformerDesign(
        core_w=args.core_w,
        window_h=args.window_h,
        turns=args.turns,
        wire_r=args.wire_r,
        h_conv=args.h_conv,
    )
    design.validate()
    draw(design, args.output)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
