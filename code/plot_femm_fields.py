"""Plot FEMM mesh, flux density and current density from exported CSV data.

The FEMM case must have been generated with ``--figures`` so that
``export/fields.csv``, ``export/mesh_nodes.csv`` and
``export/mesh_elements.csv`` exist.

Example:
    python code/plot_femm_fields.py --case results/femm/S001
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

plt.rcParams.update(
    {
        "font.family": "Times New Roman",
        "mathtext.fontset": "stix",
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "legend.fontsize": 9,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
    }
)


def read_design(case_dir: Path) -> dict[str, object]:
    return json.loads((case_dir / "design.json").read_text(encoding="utf-8"))


def read_fields(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rows: list[tuple[float, float, float, float]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows.append(
                (
                    float(row["x"]),
                    float(row["y"]),
                    complex_phase(row["A"]),
                    float(row["Bmag"]),
                )
            )
    data = np.asarray(rows, dtype=float)
    x = data[:, 0]
    y = data[:, 1]
    xs = np.unique(x)
    ys = np.unique(y)
    shape = (len(xs), len(ys))
    return (
        x.reshape(shape).T,
        y.reshape(shape).T,
        data[:, 2].reshape(shape).T,
        data[:, 3].reshape(shape).T,
    )


def complex_phase(text: str) -> float:
    """Return the real part of a FEMM complex string such as '1.2e-3+I*4.5e-4'."""

    value = text.strip()
    if "+I*" in value:
        return float(value.split("+I*", 1)[0])
    if "-I*" in value:
        return float(value.split("-I*", 1)[0])
    return float(value)


def draw_geometry(ax: plt.Axes, geometry: dict[str, object], linewidth: float = 1.0) -> None:
    for key in ("air", "core", "left_window", "right_window"):
        x1, y1, x2, y2 = geometry[key]
        ax.add_patch(
            Rectangle(
                (x1, y1),
                x2 - x1,
                y2 - y1,
                facecolor="none",
                edgecolor="black",
                linewidth=linewidth,
                linestyle="--" if key == "air" else "-",
            )
        )
    for region in geometry["winding_regions"].values():
        x1, y1, x2, y2 = region
        ax.add_patch(
            Rectangle(
                (x1, y1),
                x2 - x1,
                y2 - y1,
                facecolor="none",
                edgecolor="0.25",
                linewidth=0.6 * linewidth,
            )
        )


def finish_axes(ax: plt.Axes, geometry: dict[str, object], zoom: bool = True) -> None:
    if zoom:
        x1, y1, x2, y2 = geometry["core"]
        margin = 0.12 * max(x2 - x1, y2 - y1)
        ax.set_xlim(x1 - margin, x2 + margin)
        ax.set_ylim(y1 - margin, y2 + margin)
    else:
        air = geometry["air"]
        ax.set_xlim(air[0], air[2])
        ax.set_ylim(air[1], air[3])
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")


def plot_mesh(case_dir: Path, output: Path) -> None:
    geometry = read_design(case_dir)["geometry"]
    nodes = np.loadtxt(case_dir / "export/mesh_nodes.csv", delimiter=",", skiprows=1)
    elements = np.loadtxt(case_dir / "export/mesh_elements.csv", delimiter=",", skiprows=1)
    triangles = elements[:, :3].astype(int) - 1

    fig, ax = plt.subplots(figsize=(5.8, 5.0))
    ax.triplot(nodes[:, 1], nodes[:, 2], triangles, color="0.35", linewidth=0.18)
    draw_geometry(ax, geometry, linewidth=0.9)
    finish_axes(ax, geometry, zoom=False)
    ax.set_title(f"Finite-element mesh ({len(elements):,} elements)".replace(",", " "))
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_field(
    case_dir: Path,
    output: Path,
    component: str,
    title: str,
    label: str,
    cmap: str,
    zoom: bool = True,
) -> None:
    geometry = read_design(case_dir)["geometry"]
    x, y, _, bmag = read_fields(case_dir / "export/fields.csv")
    values = bmag

    fig, ax = plt.subplots(figsize=(5.8, 5.0))
    contour = ax.contourf(x, y, values, levels=48, cmap=cmap, vmin=0.0)
    ax.contour(x, y, values, levels=[0.5, 1.0, 1.5, 2.0], colors="white",
               linewidths=0.6, alpha=0.75)
    draw_geometry(ax, geometry, linewidth=0.8)
    finish_axes(ax, geometry, zoom=zoom)
    colorbar = fig.colorbar(contour, ax=ax, shrink=0.86, pad=0.02)
    colorbar.set_label(label)
    ax.set_title(title)
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_flux_lines(case_dir: Path, output: Path) -> None:
    geometry = read_design(case_dir)["geometry"]
    x, y, a, _ = read_fields(case_dir / "export/fields.csv")
    core_x1, core_y1, core_x2, core_y2 = geometry["core"]
    outside_core = ~(
        (x >= core_x1) & (x <= core_x2) & (y >= core_y1) & (y <= core_y2)
    )
    for key in ("left_window", "right_window"):
        x1, y1, x2, y2 = geometry[key]
        inside_window = (x >= x1) & (x <= x2) & (y >= y1) & (y <= y2)
        outside_core |= inside_window
    a = np.where(outside_core, np.nan, a)

    fig, ax = plt.subplots(figsize=(5.8, 5.0))
    contour = ax.contour(
        x,
        y,
        a,
        levels=np.linspace(-0.115, 0.115, 17),
        colors="0.15",
        linewidths=1.05,
    )
    draw_geometry(ax, geometry, linewidth=0.7)
    finish_axes(ax, geometry, zoom=True)
    ax.set_title("Magnetic flux lines ($A_z$ equipotentials)")
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_eddy_density(case_dir: Path, output: Path) -> None:
    """Normalized eddy-loss density p_e ~ f^2 B^2; coefficients not applied."""

    geometry = read_design(case_dir)["geometry"]
    x, y, _, bmag = read_fields(case_dir / "export/fields.csv")
    density = bmag**2
    peak = float(np.nanmax(density))
    normalized = density / peak if peak > 0.0 else density

    fig, ax = plt.subplots(figsize=(5.8, 5.0))
    contour = ax.contourf(x, y, normalized, levels=48, cmap="inferno", vmin=0.0, vmax=1.0)
    draw_geometry(ax, geometry, linewidth=0.7)
    finish_axes(ax, geometry)
    colorbar = fig.colorbar(contour, ax=ax, shrink=0.86, pad=0.02)
    colorbar.set_label("$p_e / p_{e,\\max}$ (-)")
    ax.set_title("Normalized eddy-loss density ($B^2$ proxy)")
    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot FEMM field exports")
    parser.add_argument("--case", type=Path, default=Path("results/femm/S001"))
    parser.add_argument("--figure-dir", type=Path, default=Path("figures"))
    args = parser.parse_args()

    plot_mesh(args.case, args.figure_dir / "fig_03_02_mesh.png")
    plot_field(
        args.case,
        args.figure_dir / "fig_03_03_bfield.png",
        component="B",
        title="Flux density magnitude",
        label="|B| (T)",
        cmap="viridis",
    )
    plot_flux_lines(args.case, args.figure_dir / "fig_03_04_fluxlines.png")
    plot_eddy_density(args.case, args.figure_dir / "fig_03_05_eddy_density.png")
    for name in (
        "fig_03_02_mesh.png",
        "fig_03_03_bfield.png",
        "fig_03_04_fluxlines.png",
        "fig_03_05_eddy_density.png",
    ):
        print((args.figure_dir / name).resolve())


if __name__ == "__main__":
    main()
