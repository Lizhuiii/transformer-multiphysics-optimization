"""Build Member C's V1 training dataset from the 114-design course batch.

The 114-design course batch is the only source of official training labels:

* design inputs   -> ``data/member_a_remaining114_v1/remaining_designs.csv``
* EM loss ledger  -> ``results/member_a_remaining114_v1/em_loss_accounting.csv``
* thermal labels  -> ``data/member_b_v1_delivery_20261210/v1_max_temperature_labels_114.csv``
* raw thermal     -> ``results/thermal_member_a_batch114_v1/summary.csv``
* power mapping   -> ``data/member_a_power_mapping_20261214/power_mapping_114.csv``

The six development pilots (LHS009/082/083/086/095/114) are deliberately absent
from the 114 designs: ``dataset_policy.pilot_samples_role`` in
``data/course_model_oneway_v1/contract.json`` is ``development_only; never final
validation or test``. Five S001-S005 engineering baselines are likewise excluded.

This script is a provenance-gated adapter. It refuses to write a dataset when:

1. the sample IDs of designs, EM ledger, thermal labels and raw thermal summary disagree;
2. any row leaves the frozen numerical protocol (``frozen_no_epsilon``);
3. any row claims physical validation or a complete training label;
4. ``P_total`` no longer equals ``P_core + P_cu_full`` or ``P_mapped_2D``;
5. ``T_max`` no longer equals ambient + ``delta_T_max``;
6. the thermal summary disagrees with the delivered label table;
7. the energy, residual or 4/2 mm gates are breached;
8. the design inputs leave the frozen design space or ``h_conv`` disagrees with the batch.

Outputs mirror ``prepare_samples.py`` so downstream ``surrogate.py`` and
``optimize.py`` need no schema changes::

    dataset.csv        sample_id, core_w, core_h, window_h, turns, wire_r, h_conv,
                       P_total, delta_T_max
    sample_quality.csv sample_id, eligible, reason
    split_indices.csv  sample_id, split
    metadata.json      contract/version/provenance/role + split counts

Usage::

    python code/build_v1_dataset_114.py --outdir results/member_c_v1_dataset_114
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESIGNS = ROOT / "data/member_a_remaining114_v1/remaining_designs.csv"
DEFAULT_EM = ROOT / "results/member_a_remaining114_v1/em_loss_accounting.csv"
DEFAULT_LABELS = ROOT / "data/member_b_v1_delivery_20261210/v1_max_temperature_labels_114.csv"
DEFAULT_THERMAL = ROOT / "results/thermal_member_a_batch114_v1/summary.csv"
DEFAULT_POWER_MAPPING = ROOT / "data/member_a_power_mapping_20261214/power_mapping_114.csv"
DEFAULT_CONTRACT = ROOT / "data/course_model_oneway_v1/contract.json"
DEFAULT_PILOTS = ROOT / "data/course_model_oneway_v1/pilot_designs.csv"

DEVELOPMENT_PILOT_IDS = ("LHS082", "LHS009", "LHS086", "LHS095", "LHS114", "LHS083")
BASELINE_IDS = tuple(f"S{i:03}" for i in range(1, 6))
PROTOCOL = "frozen_no_epsilon"
DECLARED_ORIGIN = "DECLARED_COURSE_MODEL_ESTIMATE"
FALSE_FLAGS = (
    "physical_validation_passed",
    "complete_training_label_available",
    "usable_for_physical_temperature_prediction",
)
DESIGN_FIELDS = ("sample_id", "core_w", "core_h", "window_h", "turns", "wire_r", "h_conv")
TARGETS = ("P_total", "delta_T_max")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def by_id(path: Path) -> dict[str, dict[str, str]]:
    rows = read_csv(path)
    keyed: dict[str, dict[str, str]] = {}
    for row in rows:
        sample_id = (row.get("sample_id") or "").strip()
        if not sample_id or sample_id in keyed:
            raise ValueError(f"{path.name}: blank or duplicate sample_id {sample_id!r}")
        keyed[sample_id] = row
    return keyed


def number(row: dict[str, str], key: str) -> float:
    value = float(row[key])
    if not math.isfinite(value):
        raise ValueError(f"{row.get('sample_id')}: non-finite {key}")
    return value


def close(left: float, right: float, rtol: float = 1e-8, atol: float = 1e-10) -> bool:
    return math.isclose(left, right, rel_tol=rtol, abs_tol=atol)


def _relative(path: Path) -> str:
    """Record a source path relative to the repository when possible."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def group_split(sample_ids: list[str], designs: dict[str, dict[str, str]], seed: int) -> list[dict[str, str]]:
    """Deterministic 70/15/15 split by structural design group.

    ``contract.dataset_policy.group_split_key`` keeps ``h_conv`` variants of the same
    structure in one group, so the split key is the four structural inputs.
    """
    groups: dict[tuple, list[str]] = {}
    for sample_id in sample_ids:
        design = designs[sample_id]
        key = tuple(round(float(design[name]), 12) for name in ("core_w", "window_h", "turns", "wire_r"))
        groups.setdefault(key, []).append(sample_id)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    holdout = max(1, round(len(keys) * 0.15))
    assignment = {"train": keys[2 * holdout:], "validation": keys[:holdout], "test": keys[holdout:2 * holdout]}
    return [
        {"sample_id": sample_id, "split": split}
        for split, members in assignment.items()
        for key in sorted(members)
        for sample_id in sorted(groups[key])
    ]


def build(designs_path: Path, em_path: Path, labels_path: Path, thermal_path: Path,
          contract_path: Path, pilots_path: Path, seed: int | None = None,
          power_mapping_path: Path | None = DEFAULT_POWER_MAPPING) -> dict:
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    designs = by_id(designs_path)
    em = by_id(em_path)
    labels = by_id(labels_path)
    thermal = by_id(thermal_path)
    power_mapping = by_id(power_mapping_path) if power_mapping_path is not None else None
    pilots = set(by_id(pilots_path))
    seed = contract["dataset_policy"]["proposed_seed"] if seed is None else seed

    failures: list[str] = []

    # ---- pool structure -------------------------------------------------------
    ids = set(designs)
    check_tables = [("EM ledger", em), ("thermal labels", labels), ("thermal summary", thermal)]
    if power_mapping is not None:
        check_tables.append(("power mapping", power_mapping))
    for name, other in check_tables:
        missing = ids - set(other)
        extra = set(other) - ids
        if missing:
            failures.append(f"{name}: missing {sorted(missing)[:5]}")
        if extra:
            failures.append(f"{name}: unexpected {sorted(extra)[:5]}")
    leaked = ids & (set(DEVELOPMENT_PILOT_IDS) | set(BASELINE_IDS))
    if leaked:
        failures.append(f"development/baseline IDs must not enter the training pool: {sorted(leaked)}")
    if ids & pilots:
        failures.append(f"pilot IDs present in candidate set: {sorted(ids & pilots)}")
    if len(ids) != 114:
        failures.append(f"expected 114 designs, found {len(ids)}")

    # ---- design space ---------------------------------------------------------
    space = contract["inputs"]["design_space"]
    for sample_id in sorted(ids):
        design = designs[sample_id]
        for name in contract["inputs"]["features"]:
            value = number(design, name)
            bounds = space[name]
            if not (bounds["lower"] <= value <= bounds["upper"]):
                failures.append(f"{sample_id}: design_out_of_range:{name} = {value}")
        if not float(design["turns"]).is_integer():
            failures.append(f"{sample_id}: turns_not_integer")
        derived = number(design, "window_h") + 1.2 * number(design, "core_w")
        if not math.isclose(number(design, "core_h"), derived, rel_tol=1e-12):
            failures.append(f"{sample_id}: derived_geometry:core_h")

    # ---- per-row provenance and objectives ------------------------------------
    rows: list[dict] = []
    quality: list[dict] = []
    for sample_id in sorted(ids):
        reasons: list[str] = []
        design = designs[sample_id]
        ledger = em.get(sample_id)
        label = labels.get(sample_id)
        raw = thermal.get(sample_id)
        if ledger is None or label is None or raw is None:
            missing = [name for name, value in (("em", ledger), ("labels", label), ("thermal", raw)) if value is None]
            reasons.append(f"missing_source:{'+'.join(missing)}")
            quality.append({"sample_id": sample_id, "eligible": 0, "reason": "|".join(reasons)})
            failures.extend(f"{sample_id}: {reason}" for reason in reasons)
            continue

        for flag in FALSE_FLAGS:
            if flag in label and label[flag] not in ("False", "false", ""):
                reasons.append(f"forbidden_true:{flag}")
        for flag in ("physical_validation_passed", "complete_training_label_available",
                     "usable_for_physical_temperature_prediction"):
            if flag in raw and raw[flag] not in ("False", "false", ""):
                reasons.append(f"forbidden_true:thermal.{flag}")

        if raw["grid_rounding_mode"] != PROTOCOL:
            reasons.append(f"protocol:{raw['grid_rounding_mode']}")
        if label["course_model_version"] != contract["upstream"]["em_revision"]:
            reasons.append("course_model_version")
        if label["data_origin"] != DECLARED_ORIGIN:
            reasons.append(f"data_origin:{label['data_origin']}")
        if label["acceptance_status"] != "PASS" or raw["acceptance_status"] != "PASS":
            reasons.append("acceptance_status")
        if raw["mesh_1pct_criterion_passed"] not in ("True", "true"):
            reasons.append("mesh_1pct_flag")
        if raw["failure_reason"].strip():
            reasons.append("failure_reason_present")

        # Gates from the frozen contract.
        if number(raw, "energy_relative_error") > contract["admission"]["max_energy_relative_error"]:
            reasons.append("energy_gate")
        if number(raw, "linear_relative_residual") > contract["admission"]["max_linear_relative_residual"]:
            reasons.append("residual_gate")
        if number(raw, "medium_fine_max_rise_delta_pct") > contract["admission"]["max_medium_fine_temperature_difference_percent"]:
            reasons.append("mesh_gate")

        # Loss accounting: A's ledger & power_mapping_114 must match B's 2D loaded power,
        # while the optimization objective P_total uses P_total_model_W = P_core + P_cu_full.
        p_core = number(ledger, "P_core_MODEL_ESTIMATE_W")
        p_cu_full = number(ledger, "P_cu_full_W")
        p_cu_end = number(ledger, "P_cu_end_unmapped_W")
        p_total_a = number(ledger, "P_total_MODEL_ESTIMATE_W")
        p_mapped_a = number(ledger, "P_mapped_2D_MODEL_ESTIMATE_W")
        p_loaded_b = number(label, "P_total")
        if not close(p_core + p_cu_full, p_total_a):
            reasons.append("A.power_identity_core+copper")
        if not close(p_mapped_a + p_cu_end, p_total_a):
            reasons.append("A.power_identity_2d+end")
        if not close(p_loaded_b, p_mapped_a):
            reasons.append("P_loaded_2d_vs_A_mapped_2D")
        if not close(p_loaded_b, number(label, "Q_loaded_W")):
            reasons.append("B.P_total_vs_Q_loaded")
        if not close(number(raw, "Q_loaded_W"), p_mapped_a):
            reasons.append("thermal.Q_loaded_vs_A_mapped")
        if power_mapping is not None:
            pm = power_mapping.get(sample_id)
            if pm is None:
                reasons.append("missing_power_mapping")
            else:
                if pm.get("power_mapping_check_passed") not in ("true", "True"):
                    reasons.append("power_mapping_check_not_passed")
                if not close(number(pm, "P_total_model_W"), p_total_a):
                    reasons.append("power_mapping.P_total_model_W")
                if not close(number(pm, "P_loaded_2d_W"), p_loaded_b):
                    reasons.append("power_mapping.P_loaded_2d_W")
                if not close(number(pm, "P_cu_end_W"), p_cu_end):
                    reasons.append("power_mapping.P_cu_end_W")
                if not math.isclose(number(pm, "delta_T_cross_section_K"), number(label, "delta_T_max"), rel_tol=1e-12, abs_tol=1e-15):
                    reasons.append("power_mapping.delta_T_cross_section_K")

        delta = number(label, "delta_T_max")
        t_max = number(label, "T_max")
        ambient = contract["thermal"]["ambient_C"]
        if not math.isclose(t_max, ambient + delta, abs_tol=contract["admission"]["fine_field_table_agreement_atol_K"]):
            reasons.append("temperature_unit_or_offset")
        if delta <= 0:
            reasons.append("nonpositive_temperature_rise")

        # Delivered label table must match the raw thermal summary bit for bit.
        for key in ("max_rise_K", "Q_loaded_W"):
            if not math.isclose(number(raw, key), number(label, "delta_T_max" if key == "max_rise_K" else key), rel_tol=1e-12, abs_tol=1e-15):
                reasons.append(f"label_vs_raw:{key}")
        if not math.isclose(number(raw, "h_outer_W_m2K"), number(label, "h_conv_W_m2K"), rel_tol=1e-12):
            reasons.append("h_outer_vs_h_conv")
        if not math.isclose(number(design, "h_conv"), number(label, "h_conv_W_m2K"), rel_tol=1e-12):
            reasons.append("design_h_conv_vs_label")

        if reasons:
            quality.append({"sample_id": sample_id, "eligible": 0, "reason": "|".join(reasons)})
            failures.extend(f"{sample_id}: {reason}" for reason in reasons)
            continue
        quality.append({"sample_id": sample_id, "eligible": 1, "reason": ""})
        rows.append({
            **{name: design[name] for name in DESIGN_FIELDS},
            "P_total": p_total_a,
            "delta_T_max": delta,
        })

    assignments = group_split([row["sample_id"] for row in rows], designs, seed) if len(rows) >= 3 else []
    counts = {split: sum(a["split"] == split for a in assignments) for split in ("train", "validation", "test")}
    metadata = {
        "data_origin": DECLARED_ORIGIN,
        "dataset_role": "official_training_pool",
        "course_model_version": contract["contract_version"],
        "numerical_protocol": contract["numerical_protocol"],
        "grid_rounding_mode": PROTOCOL,
        "em_revision": contract["upstream"]["em_revision"],
        "expected_working_condition": {
            "frequency_hz": contract["inputs"]["frequency_Hz"],
            "mmf_rms_aturn": contract["inputs"]["mmf_rms_Aturn"],
            "secondary_current_rms_A": contract["inputs"]["secondary_current_rms_A"],
            "mesh": "fine 2 mm thermal, frozen_no_epsilon",
        },
        "ambient_c": contract["thermal"]["ambient_C"],
        "seed": seed,
        "eligible": len(rows),
        "excluded": {
            "development_pilots": list(DEVELOPMENT_PILOT_IDS),
            "engineering_baselines": list(BASELINE_IDS),
        },
        "split_counts": counts,
        "group_split_key": contract["dataset_policy"]["group_split_key"],
        "physical_validation_passed": False,
        "complete_training_label_available": False,
        "usable_for_physical_claims": False,
        "P_total_definition": "P_total_model_W = P_core_model_W + P_cu_full_W (includes end-turn copper)",
        "thermal_balance_definition": "P_loaded_2d_W = P_core_model_W + P_cu_active_W (excludes end-turn copper)",
        "sources": {
            "designs": _relative(designs_path),
            "em_loss_accounting": _relative(em_path),
            "thermal_labels": _relative(labels_path),
            "thermal_summary": _relative(thermal_path),
            "power_mapping": _relative(power_mapping_path) if power_mapping_path else None,
            "contract": _relative(contract_path),
        },
    }
    return {
        "status": "PASS_V1_DATASET_114" if not failures else "FAIL_V1_DATASET_114",
        "failures": failures,
        "rows": rows,
        "quality": quality,
        "assignments": assignments,
        "metadata": metadata,
    }


def write_csv(path: Path, fields, rows) -> None:
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_bundle(result: dict, outdir: Path) -> None:
    if outdir.exists():
        raise FileExistsError(f"output directory already exists: {outdir}")
    outdir.mkdir(parents=True)
    write_csv(outdir / "dataset.csv", (*DESIGN_FIELDS, *TARGETS), result["rows"])
    write_csv(outdir / "sample_quality.csv", ("sample_id", "eligible", "reason"), result["quality"])
    if result["assignments"]:
        write_csv(outdir / "split_indices.csv", ("sample_id", "split"), result["assignments"])
    (outdir / "metadata.json").write_text(
        json.dumps(result["metadata"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--designs", type=Path, default=DEFAULT_DESIGNS)
    parser.add_argument("--em", type=Path, default=DEFAULT_EM)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--thermal", type=Path, default=DEFAULT_THERMAL)
    parser.add_argument("--power-mapping", type=Path, default=DEFAULT_POWER_MAPPING)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument("--pilots", type=Path, default=DEFAULT_PILOTS)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--outdir", type=Path, help="Write the dataset bundle here")
    parser.add_argument("--check-only", action="store_true", help="Validate without writing")
    args = parser.parse_args(argv)

    result = build(args.designs, args.em, args.labels, args.thermal, args.contract, args.pilots, args.seed, args.power_mapping)
    summary = {key: result[key] for key in ("status", "failures")}
    summary["eligible"] = len(result["rows"])
    summary["split_counts"] = result["metadata"]["split_counts"]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not args.check_only and result["status"].startswith("PASS"):
        write_bundle(result, args.outdir or (ROOT / "results/member_c_v1_dataset_114"))
    return 0 if result["status"].startswith("PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
