"""Audit the archived active-copper thermal tests without exporting training labels."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from prepare_samples import DESIGN_FIELDS, join_labels, read_by_id, write_csv


def matches_hash(content: bytes, expected: str) -> bool:
    # Git can convert text line endings at checkout.
    lf = content.replace(b"\r\n", b"\n")
    return any(hashlib.sha256(data).hexdigest() == expected
               for data in (content, lf, lf.replace(b"\n", b"\r\n")))


def audit(repo: Path, archive: Path) -> list[dict]:
    data = repo / "data"
    benchmark = json.loads((data / "benchmark_conditions.json").read_bytes())
    conditions_path = data / "thermal_test_conditions.json"
    conditions_bytes = conditions_path.read_bytes()
    ambient = float(json.loads(conditions_bytes)["ambient_C"])
    designs = read_by_id(data / "design_samples.csv", DESIGN_FIELDS)
    results = read_by_id(data / "fem_results_v2_benchmark50.csv",
                         ("sample_id", "P_total", "T_max", "valid"))
    _, quality = join_labels(designs, results, ambient)
    quality_by_id = {row["sample_id"]: row for row in quality}

    rows = []
    with ZipFile(archive) as zipped:
        with zipped.open("results/summary.csv") as binary:
            summaries = list(csv.DictReader(io.TextIOWrapper(binary, encoding="utf-8-sig")))
        summary_by_id = {row["sample"]: row for row in summaries}
        expected_ids = set(benchmark["sample_ids"])
        if (not expected_ids or len(summaries) != len(summary_by_id)
                or set(summary_by_id) != expected_ids
                or results.keys() != expected_ids
                or designs.keys() != expected_ids):
            raise ValueError("benchmark, design, FEM and thermal sample IDs must match uniquely")

        for sample_id, thermal in sorted(summary_by_id.items()):
            source_file = f"{sample_id}.json"
            source_bytes = (data / "thermal_active_copper_v2_50" / source_file).read_bytes()
            handoff = json.loads(source_bytes)
            manifest = json.loads(zipped.read(f"results/{sample_id}/run_manifest.json"))
            source = handoff["source"]
            excitation = handoff["excitation"]
            test_conditions = manifest["conditions"]
            issues = []
            if handoff["sample_id"] != sample_id or manifest["case_id"] != sample_id:
                issues.append("sample_id_mismatch")
            if (excitation["mmf_rms_Aturn"] != benchmark["mmf_rms_Aturn"]
                    or excitation["frequency_Hz"] != benchmark["frequency_Hz"]
                    or manifest["model_revision"] != handoff["magnetic_revision"]
                    or manifest["copper_revision"] != handoff["copper_revision"]
                    or manifest["interface_version"] != handoff["interface_version"]):
                issues.append("configuration_mismatch")
            mapped = float(source["mapped_active_copper_W"])
            loaded = float(thermal["Q_loaded_W"])
            power_matches = math.isclose(mapped, loaded, rel_tol=1e-9, abs_tol=1e-12)
            if not power_matches:
                issues.append("active_copper_power_mismatch")
            if not math.isclose(float(thermal["conditional_T_max_C"]) - test_conditions["ambient_C"],
                                float(thermal["max_rise_K"]), abs_tol=1e-9):
                issues.append("conditional_temperature_mismatch")
            if (test_conditions["ambient_C"] != ambient
                    or float(thermal["h"]) != test_conditions["h_outer_W_m2K"]
                    or float(thermal["h"]) != float(designs[sample_id]["h_conv"])):
                issues.append("thermal_conditions_mismatch")
            if (thermal["thermal_solved"] != "True"
                    or thermal["complete_heat_available"] != "False"
                    or thermal["usable_for_physical_temperature_prediction"] != "False"):
                issues.append("unexpected_thermal_test_flags")
            hashes = manifest["input_sha256"]
            source_hash_ok = matches_hash(source_bytes, hashes[source_file])
            if not source_hash_ok:
                issues.append("source_hash_mismatch")
            if not matches_hash(conditions_bytes, hashes[conditions_path.name]):
                issues.append("conditions_hash_mismatch")

            label_quality = quality_by_id[sample_id]
            rows.append({
                "sample_id": sample_id,
                "mapped_active_copper_W": mapped,
                "thermal_loaded_W": loaded,
                "active_copper_power_matches": int(power_matches),
                "source_hash_matches": int(source_hash_ok),
                "source_transcribed": int(bool(manifest["input_validity"].get(
                    "input_transcribed_from_repository"))),
                "conditional_T_max_C": thermal["conditional_T_max_C"],
                "conditional_max_rise_K": thermal["max_rise_K"],
                "handoff_issues": "|".join(issues),
                "formal_labels_eligible": label_quality["eligible"],
                "formal_label_issues": label_quality["reason"],
            })
    return rows


def main():
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path,
                        default=repo / "paper/S001_S005_active_copper_v2_results.zip")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        rows = audit(repo, args.archive)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_csv(args.output, tuple(rows[0]), rows)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Samples: {len(rows)}")
    print(f"Power matches: {sum(row['active_copper_power_matches'] for row in rows)}")
    print(f"Source hashes match: {sum(row['source_hash_matches'] for row in rows)}")
    print(f"Formal label pairs eligible: {sum(row['formal_labels_eligible'] for row in rows)}")
    print(f"Audit report: {args.output}")


if __name__ == "__main__":
    main()
