"""Check that every corner of the design space generates a valid geometry."""

from __future__ import annotations

import csv
from itertools import product
from pathlib import Path

from em_model import TransformerDesign


def read_space(path: Path) -> dict[str, tuple[float, float]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = csv.DictReader(handle)
        return {
            row["variable"]: (float(row["lower"]), float(row["upper"]))
            for row in rows
        }


def main() -> int:
    path = Path("data/design_space.csv")
    space = read_space(path)
    keys = ["core_w", "window_h", "turns", "wire_r", "h_conv"]
    failures: list[str] = []
    for values in product(*(space[key] for key in keys)):
        kwargs = dict(zip(keys, values))
        kwargs["turns"] = int(kwargs["turns"])
        try:
            TransformerDesign(**kwargs).validate()
        except ValueError as exc:
            failures.append(f"{kwargs}: {exc}")

    if failures:
        print(f"{len(failures)} invalid corner(s):")
        for failure in failures:
            print(f"  {failure}")
        return 1

    print(f"All {2 ** len(keys)} design-space corners are feasible.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
