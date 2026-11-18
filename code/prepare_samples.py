"""Generate Latin hypercube designs and prepare a labelled surrogate dataset."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from check_design_space import read_space
from em_model import TransformerDesign


VARIABLES = ("core_w", "window_h", "turns", "wire_r", "h_conv")
DESIGN_FIELDS = ("sample_id", "core_w", "core_h", *VARIABLES[1:])
TARGETS = ("P_total", "delta_T_max")
BASELINE = {"frequency_hz": 50, "mmf_rms_aturn": 50, "mesh": "medium"}


def latin_hypercube(space, count, seed):
    rng = random.Random(seed)
    columns = []
    for name in VARIABLES:
        lower, upper = space[name]
        if not (math.isfinite(lower) and math.isfinite(upper) and lower < upper):
            raise ValueError(f"invalid bounds for {name}")
        strata = list(range(count))
        rng.shuffle(strata)
        positions = [(stratum + rng.random()) / count for stratum in strata]
        if name == "turns":
            if not lower.is_integer() or not upper.is_integer():
                raise ValueError("turns requires integer bounds")
            # Equal-width bins give each allowed integer the same probability.
            columns.append([int(lower) + int(p * (upper - lower + 1)) for p in positions])
        else:
            columns.append([lower + p * (upper - lower) for p in positions])

    rows = []
    for index, values in enumerate(zip(*columns), start=1):
        design = TransformerDesign(**dict(zip(VARIABLES, values)))
        sample_id = f"LHS{index:03d}"
        try:
            design.validate()
        except ValueError as exc:
            raise ValueError(f"{sample_id}: {exc}") from exc
        rows.append(design.design_row(sample_id))
    return rows


def read_by_id(path, required_fields):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = set(required_fields) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
        rows = {}
        for row in reader:
            sample_id = (row["sample_id"] or "").strip()
            if not sample_id or sample_id in rows:
                raise ValueError(f"{path}:{reader.line_num}: blank or duplicate sample_id {sample_id!r}")
            row["sample_id"] = sample_id
            rows[sample_id] = row
    return rows


def write_csv(path, fields, rows):
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def finite_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def join_labels(designs, results, ambient_c):
    unknown_ids = results.keys() - designs.keys()
    if unknown_ids:
        raise ValueError(f"result IDs absent from design table: {', '.join(sorted(unknown_ids))}")

    eligible = []
    quality = []
    seen_designs = set()
    for sample_id, design in sorted(designs.items()):
        features = tuple(finite_float(design[name]) for name in VARIABLES)
        if None in features or finite_float(design["core_h"]) is None:
            raise ValueError(f"{sample_id}: non-finite design input")
        if features in seen_designs:
            raise ValueError(f"{sample_id}: duplicate design inputs could leak across splits")
        seen_designs.add(features)

        result = results.get(sample_id)
        reasons = []
        if result is None:
            reasons.append("missing_result")
        else:
            loss = finite_float(result["P_total"])
            temperature = finite_float(result["T_max"])
            if result["valid"] != "1":
                reasons.append("valid_not_1")
            if loss is None or loss < 0:
                reasons.append("invalid_total_loss")
            if temperature is None or temperature < ambient_c:
                reasons.append("invalid_max_temperature")
            if not reasons:
                row = {name: design[name] for name in DESIGN_FIELDS}
                eligible.append({**row, "P_total": loss, "delta_T_max": temperature - ambient_c})
        quality.append({"sample_id": sample_id, "eligible": int(not reasons),
                        "reason": "|".join(reasons)})
    return eligible, quality


def split_ids(sample_ids, seed):
    ids = sorted(sample_ids)
    if len(ids) < 3:
        return []
    random.Random(seed).shuffle(ids)
    holdout_size = max(1, round(len(ids) * 0.15))
    groups = {
        "train": ids[2 * holdout_size:],
        "validation": ids[:holdout_size],
        "test": ids[holdout_size:2 * holdout_size],
    }
    return [
        {"sample_id": sample_id, "split": split}
        for split, members in groups.items()
        for sample_id in sorted(members)
    ]


def prepare_dataset(args):
    designs = read_by_id(args.samples, DESIGN_FIELDS)
    results = read_by_id(args.results, ("sample_id", "valid", "P_total", "T_max"))
    dataset, quality = join_labels(designs, results, args.ambient_c)
    assignments = split_ids((row["sample_id"] for row in dataset), args.seed)
    counts = {
        split: sum(row["split"] == split for row in assignments)
        for split in ("train", "validation", "test")
    }
    metadata = {
        "expected_working_condition": BASELINE,
        "ambient_c": args.ambient_c,
        "seed": args.seed,
        "eligible": len(dataset),
        "split_counts": counts,
    }
    # Publish the complete bundle together. An existing split is never replaced.
    if args.outdir.exists():
        raise FileExistsError(f"output directory already exists: {args.outdir}")
    args.outdir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.outdir.parent) as temporary:
        staged = Path(temporary) / "dataset"
        staged.mkdir()
        write_csv(staged / "dataset.csv", DESIGN_FIELDS + TARGETS, dataset)
        write_csv(staged / "sample_quality.csv", ("sample_id", "eligible", "reason"), quality)
        if assignments:
            write_csv(staged / "split_indices.csv", ("sample_id", "split"), assignments)
        (staged / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        staged.rename(args.outdir)
    print(f"Eligible designs: {len(dataset)}/{len(designs)}")
    if assignments:
        print(f"Train/validation/test: {counts['train']}/{counts['validation']}/{counts['test']}")
    else:
        print("Fewer than three eligible designs; no split was written.")


def main():
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="write a new LHS input table")
    sample.add_argument("--space", type=Path, default=repo / "data/design_space.csv")
    sample.add_argument("--count", type=int, default=120)
    sample.add_argument("--seed", type=int, default=42)
    sample.add_argument("--output", type=Path, required=True)
    prepare = commands.add_parser("prepare", help="join complete labels and save split IDs")
    prepare.add_argument("--samples", type=Path, required=True)
    prepare.add_argument("--results", type=Path, required=True)
    prepare.add_argument("--ambient-c", type=float, required=True)
    prepare.add_argument("--seed", type=int, default=42)
    prepare.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "sample":
            if args.count < 1:
                parser.error("--count must be positive")
            designs = latin_hypercube(read_space(args.space), args.count, args.seed)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_csv(args.output, DESIGN_FIELDS, designs)
            print(f"Wrote {len(designs)} designs to {args.output}")
        else:
            if not math.isfinite(args.ambient_c):
                parser.error("--ambient-c must be finite")
            prepare_dataset(args)
    except (KeyError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
