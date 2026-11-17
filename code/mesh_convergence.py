"""Run one design on coarse/medium/fine meshes and report the differences.

Example:
    python code/mesh_convergence.py --sample-id S001
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
from pathlib import Path

from run_batch import build_command, read_csv


MESHES = ("coarse", "medium", "fine")
CONVERGENCE_FIELDS = [
    "sample_id",
    "mesh",
    "core_volume_m3",
    "B_max_T",
    "B_rms_T",
    "P_cu_W",
    "P_hyst_W",
    "P_eddy_W",
    "P_total_W",
    "valid",
]


def read_diagnostics(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return {row["quantity"]: row["value"] for row in csv.DictReader(handle)}


def relative_difference(a: float, b: float) -> float:
    scale = max(abs(a), abs(b), 1e-12)
    return abs(a - b) / scale


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="FEMM mesh convergence check")
    parser.add_argument("--sample-id", default="S001")
    parser.add_argument("--samples", type=Path, default=repo_root / "data/design_samples.csv")
    parser.add_argument("--workdir", type=Path, default=repo_root / "results/mesh_convergence_v2")
    parser.add_argument("--output", type=Path, default=repo_root / "data/mesh_convergence_v2.csv")
    parser.add_argument("--mmf", type=float, default=1500.0)
    parser.add_argument("--core-kh", default=None)
    parser.add_argument("--core-alpha", default=None)
    parser.add_argument("--core-ke", default=None)
    args = parser.parse_args()

    loss_values = (args.core_kh, args.core_alpha, args.core_ke)
    if any(value is not None for value in loss_values) and not all(
        value is not None for value in loss_values
    ):
        parser.error("--core-kh, --core-alpha and --core-ke must be supplied together")
    core_loss = tuple(loss_values) if all(value is not None for value in loss_values) else None

    samples = {row["sample_id"]: row for row in read_csv(args.samples)}
    if args.sample_id not in samples:
        parser.error(f"sample {args.sample_id} not found in {args.samples}")
    sample = samples[args.sample_id]
    script = repo_root / "code/build_femm_model.py"
    rows: list[dict[str, str]] = []

    for mesh in MESHES:
        outdir = args.workdir / mesh
        print(f"Running {args.sample_id} on {mesh} mesh")
        command = build_command(sample, script, outdir, mesh, core_loss, figures=False, mmf=args.mmf)
        subprocess.run(command, cwd=repo_root, check=True)
        diagnostics = read_diagnostics(outdir / args.sample_id / "diagnostics.csv")
        rows.append(
            {
                "sample_id": args.sample_id,
                "mesh": mesh,
                "core_volume_m3": diagnostics["core_volume_m3"],
                "B_max_T": diagnostics["B_max_T"],
                "B_rms_T": diagnostics["B_rms_T"],
                "P_cu_W": diagnostics["P_cu_W"],
                "P_hyst_W": diagnostics["P_hyst_W"],
                "P_eddy_W": diagnostics["P_eddy_W"],
                "P_total_W": diagnostics["P_total_W"],
                "valid": diagnostics["valid"],
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CONVERGENCE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    by_mesh = {row["mesh"]: row for row in rows}
    medium = by_mesh["medium"]
    fine = by_mesh["fine"]
    print("\nMedium vs fine relative difference:")
    for field in ("B_max_T", "B_rms_T", "P_cu_W"):
        difference = relative_difference(float(medium[field]), float(fine[field]))
        print(f"  {field}: {difference:.2%}")
    print(f"\nSaved: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
