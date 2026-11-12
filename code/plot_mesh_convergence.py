"""Plot the S001 mesh-convergence check from data/mesh_convergence.csv."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Plot mesh convergence")
    parser.add_argument("--input", type=Path, default=repo_root / "data/mesh_convergence.csv")
    parser.add_argument(
        "--output", type=Path, default=repo_root / "figures/fig_03_06_mesh_convergence.png"
    )
    args = parser.parse_args()

    rows = read_rows(args.input)
    reference = next(row for row in rows if row["mesh"] == "fine")
    labels = []
    b_max_error = []
    b_rms_error = []
    for row in rows:
        labels.append(row["mesh"])
        b_max_error.append(
            100.0
            * abs(float(row["B_max_T"]) - float(reference["B_max_T"]))
            / float(reference["B_max_T"])
        )
        b_rms_error.append(
            100.0
            * abs(float(row["B_rms_T"]) - float(reference["B_rms_T"]))
            / float(reference["B_rms_T"])
        )

    plt.rcParams["font.family"] = "Times New Roman"
    plt.rcParams["mathtext.fontset"] = "stix"
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    positions = range(len(labels))
    ax.plot(positions, b_max_error, "o-", label=r"$B_{\max}$", color="#c0504d",
            markersize=6, linewidth=1.6)
    ax.plot(positions, b_rms_error, "s-", label=r"$B_{\mathrm{rms}}$", color="#2f75b5",
            markersize=6, linewidth=1.6)
    ax.axhline(3.0, color="0.35", linestyle="--", linewidth=1.1, label="3% criterion")
    ax.set_xticks(list(positions), labels)
    ax.set_xlabel("Mesh level")
    ax.set_ylabel("Deviation from fine mesh (%)")
    ax.set_ylim(0.0, 3.4)
    ax.tick_params(labelsize=10)
    ax.grid(True, linewidth=0.3, alpha=0.4)
    ax.legend(frameon=True, fontsize=10)
    fig.tight_layout()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=220)
    plt.close(fig)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
