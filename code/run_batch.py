"""Run every design sample through FEMM and merge the result rows.

The script is intentionally small: it reads ``data/design_samples.csv``, calls
``build_femm_model.py`` for each row, then updates ``data/fem_results.csv`` by
``sample_id``. Existing thermal columns (``T_max``, ``T_avg``) are preserved so
member B can fill them without the electromagnetic batch overwriting them.

Examples:
    python code/run_batch.py
    python code/run_batch.py --mesh coarse --limit 2
    python code/run_batch.py --core-kh KH --core-alpha ALPHA --core-ke KE
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
from pathlib import Path


RESULT_FIELDS = [
    "sample_id",
    "P_core",
    "P_eddy",
    "P_cu",
    "P_total",
    "B_max",
    "T_max",
    "T_avg",
    "J_max",
    "valid",
]

SAMPLE_FIELDS = [
    "sample_id",
    "core_w",
    "core_h",
    "window_h",
    "turns",
    "wire_r",
    "h_conv",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def read_results(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return read_csv(path)


def write_results(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(rows, key=lambda row: row["sample_id"])
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in ordered:
            writer.writerow({field: row.get(field, "") for field in RESULT_FIELDS})


def merge_row(existing: dict[str, str] | None, new: dict[str, str]) -> dict[str, str]:
    """Update EM fields while keeping thermal fields already filled by B."""

    merged = dict(existing or {})
    for field in RESULT_FIELDS:
        value = new.get(field, "")
        if field in ("T_max", "T_avg"):
            if value not in ("", None):
                merged[field] = value
            else:
                merged.setdefault(field, "")
        else:
            merged[field] = value
    return merged


def build_command(
    sample: dict[str, str],
    script: Path,
    outdir: Path,
    mesh: str,
    core_loss: tuple[str, str, str] | None,
    figures: bool,
    mmf: float = 1500.0,
) -> list[str]:
    command = [
        sys.executable,
        str(script),
        "--sample-id",
        sample["sample_id"],
        "--outdir",
        str(outdir),
        "--mesh",
        mesh,
        "--core-w",
        sample["core_w"],
        "--window-h",
        sample["window_h"],
        "--turns",
        sample["turns"],
        "--wire-r",
        sample["wire_r"],
        "--h-conv",
        sample["h_conv"],
        "--mmf",
        str(mmf),
        "--run",
    ]
    if core_loss:
        command += [
            "--core-kh",
            core_loss[0],
            "--core-alpha",
            core_loss[1],
            "--core-ke",
            core_loss[2],
        ]
    if figures:
        command.append("--figures")
    return command


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Batch FEMM runs and result merge")
    parser.add_argument("--samples", type=Path, default=repo_root / "data/design_samples.csv")
    parser.add_argument("--results", type=Path, default=repo_root / "data/fem_results_v2.csv")
    parser.add_argument("--outdir", type=Path, default=repo_root / "results/femm_v2")
    parser.add_argument("--mmf", type=float, default=1500.0)
    parser.add_argument("--mesh", choices=("coarse", "medium", "fine"), default="medium")
    parser.add_argument("--core-kh", default=None)
    parser.add_argument("--core-alpha", default=None)
    parser.add_argument("--core-ke", default=None)
    parser.add_argument("--figures", action="store_true")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--keep-going", action="store_true")
    args = parser.parse_args()
    if args.skip_existing:
        parser.error("--skip-existing is disabled until revision/configuration-aware caching is implemented")

    loss_values = (args.core_kh, args.core_alpha, args.core_ke)
    if any(value is not None for value in loss_values) and not all(
        value is not None for value in loss_values
    ):
        parser.error("--core-kh, --core-alpha and --core-ke must be supplied together")
    core_loss = tuple(loss_values) if all(value is not None for value in loss_values) else None

    samples = read_csv(args.samples)
    if args.limit is not None:
        samples = samples[: args.limit]
    if not samples:
        parser.error(f"no samples found in {args.samples}")

    existing_rows = {row["sample_id"]: row for row in read_results(args.results)}
    script = repo_root / "code/build_femm_model.py"
    failures: list[str] = []

    for index, sample in enumerate(samples, start=1):
        sample_id = sample["sample_id"]
        case_result = args.outdir / sample_id / "fem_results.csv"
        if args.skip_existing and case_result.exists() and case_result.stat().st_size > 0:
            print(f"[{index}/{len(samples)}] {sample_id}: existing result, skipped")
        else:
            print(f"[{index}/{len(samples)}] {sample_id}: running FEMM ({args.mesh})")
            command = build_command(sample, script, args.outdir, args.mesh, core_loss, args.figures, mmf=args.mmf)
            try:
                subprocess.run(command, cwd=repo_root, check=True)
            except subprocess.CalledProcessError as exc:
                failures.append(sample_id)
                message = f"{sample_id}: FEMM exited with code {exc.returncode}"
                print(message, file=sys.stderr)
                if not args.keep_going:
                    return exc.returncode or 1
                continue

        rows = read_csv(case_result)
        if len(rows) != 1:
            failures.append(sample_id)
            message = f"{sample_id}: expected one result row, found {len(rows)}"
            print(message, file=sys.stderr)
            if not args.keep_going:
                return 1
            continue

        existing_rows[sample_id] = merge_row(existing_rows.get(sample_id), rows[0])
        write_results(args.results, list(existing_rows.values()))
        row = existing_rows[sample_id]
        print(
            f"    B_max={row.get('B_max', '')} T, P_cu={row.get('P_cu', '')} W, "
            f"valid={row.get('valid', '')}"
        )

    print(f"Results: {args.results.resolve()}")
    if failures:
        print("Failed samples: " + ", ".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
