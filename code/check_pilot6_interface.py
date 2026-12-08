"""Member C interface acceptance check for the six LHS thermal pilot designs.

This module is the C-side adapter and provenance gate for the six development
pilot runs produced by Member B's ``run_pilot6_thermal.py`` and published under
``results/thermal_core_copper_model_estimate_v1/thermal_pilot6_model_estimate_v1``.

Scope of the check (no FEMM, no thermal solve, read-only):

1. Schema adapter: join ``pilot_designs.csv`` (design inputs) with ``summary.csv``
   (thermal results) and derive the two contracted objectives
   ``P_total_model_W`` and ``delta_T_cross_section_K``.
2. Numeric gates from ``data/course_model_oneway_v1/contract.json``:
   energy balance, linear residual and 4/2 mm mesh criterion.
3. Loss accounting: ``P_total = P_mapped_2D + P_cu_end_unmapped`` is checked
   against Member A's ``completed_loss_accounting_20261208.csv``.
4. Provenance / version gates: the six rows must all be ``frozen_no_epsilon``,
   declared model estimate, end-turn excluded from the nominal 2D load, and must
   keep every physical-validation flag false. Mixing grid protocols is rejected.
5. Role gate: these six designs are ``development_only``; this script never
   promotes them to a training, validation or hold-out set.

The output is a JSON report plus a design/objective CSV that can later be fed to
``prepare_samples.py``/``surrogate.py`` once a real training pool exists.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PILOT_DIR = ROOT / "results/thermal_core_copper_model_estimate_v1/thermal_pilot6_model_estimate_v1"
DEFAULT_DESIGNS = ROOT / "data/course_model_oneway_v1/pilot_designs.csv"
DEFAULT_CONTRACT = ROOT / "data/course_model_oneway_v1/contract.json"
DEFAULT_LOSS = ROOT / "data/member_a_lhs_pilot_20261207/completed_loss_accounting_20261208.csv"

EXPECTED_PILOT_IDS = ("LHS082", "LHS009", "LHS086", "LHS095", "LHS114", "LHS083")
EXPECTED_ROLE = "development_only"
V1_PROTOCOL = "frozen_no_epsilon"
DECLARED_ORIGIN = "DECLARED_COURSE_MODEL_ESTIMATE"
EXPECTED_ENDTURN = "excluded_from_2d_cross_section_tracked_separately"

# Inputs that Member B has not yet archived inside the repository. They are listed
# as warnings (not failures) so the report records the provenance gap explicitly.
UNARCHIVED_INPUTS = (
    "em_sources/<ID>_MODEL_ESTIMATE.json",
    "em_sources/fields/<ID>_core_MODEL_ESTIMATE.npz",
    "copper/<ID>.json (hash recorded in each run_manifest.json)",
)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def as_bool(value: str) -> bool:
    if value in ("True", "true"):
        return True
    if value in ("False", "false"):
        return False
    raise ValueError(f"Expected explicit boolean, got {value!r}")


def finite(row: dict[str, str], key: str) -> float:
    value = float(row[key])
    if not math.isfinite(value):
        raise ValueError(f"Non-finite value in {key}")
    return value


def close(left: float, right: float, contract: dict) -> bool:
    admission = contract["admission"]
    return math.isclose(left, right, rel_tol=admission["power_balance_rtol"], abs_tol=admission["power_balance_atol_W"])


def check_pilot(directory: Path = DEFAULT_PILOT_DIR, designs: Path = DEFAULT_DESIGNS,
                contract_path: Path = DEFAULT_CONTRACT, loss_path: Path = DEFAULT_LOSS) -> dict:
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    summaries = {row["sample_id"]: row for row in read_csv(directory / "summary.csv")}
    design_rows = {row["sample_id"]: row for row in read_csv(designs)}
    loss_rows = {row["sample_id"]: row for row in read_csv(loss_path)}

    failures: list[str] = []
    warnings: list[str] = []
    cases: list[dict] = []

    # ---- pool-level structure -------------------------------------------------
    if set(summaries) != set(EXPECTED_PILOT_IDS):
        failures.append(f"pilot ids mismatch: {sorted(summaries)}")
    if set(design_rows) != set(EXPECTED_PILOT_IDS):
        failures.append(f"design ids mismatch: {sorted(design_rows)}")
    if set(loss_rows) != set(EXPECTED_PILOT_IDS):
        failures.append(f"loss-accounting ids mismatch: {sorted(loss_rows)}")

    protocols = {row["grid_rounding_mode"] for row in summaries.values()}
    if protocols != {V1_PROTOCOL}:
        failures.append(f"mixed/unsupported grid protocol: {sorted(protocols)}")
    roles = {design_rows[sid]["reserved_role"] for sid in EXPECTED_PILOT_IDS if sid in design_rows}
    if roles != {EXPECTED_ROLE}:
        failures.append(f"pilot role must stay {EXPECTED_ROLE}, got {sorted(roles)}")

    # ---- per-design checks ----------------------------------------------------
    for sample_id in EXPECTED_PILOT_IDS:
        row = summaries.get(sample_id)
        design = design_rows.get(sample_id)
        loss = loss_rows.get(sample_id)
        if row is None or design is None or loss is None:
            continue

        errors: list[str] = []

        if row["course_model_version"] != contract["upstream"]["em_revision"]:
            errors.append("course_model_version mismatch")
        if row["data_origin"] != DECLARED_ORIGIN:
            errors.append(f"unexpected data_origin {row['data_origin']}")
        if row["endturn_treatment"] != EXPECTED_ENDTURN:
            errors.append("end-turn treatment mismatch")
        if as_bool(row["usable_for_physical_temperature_prediction"]):
            errors.append("forbidden_true:usable_for_physical_temperature_prediction")
        if as_bool(row["physical_validation_passed"]):
            errors.append("forbidden_true:physical_validation_passed")
        if as_bool(row["complete_training_label_available"]):
            errors.append("forbidden_true:complete_training_label_available")

        # Design inputs must satisfy the frozen design space.
        space = contract["inputs"]["design_space"]
        for key in contract["inputs"]["features"]:
            value = float(design[key])
            bounds = space[key]
            if not (bounds["lower"] <= value <= bounds["upper"]):
                errors.append(f"design_out_of_range:{key}")
        turns = float(design["turns"])
        if not turns.is_integer():
            errors.append("turns_not_integer")
        expected_core_h = float(design["window_h"]) + 1.2 * float(design["core_w"])
        if not math.isclose(float(design["core_h"]), expected_core_h, rel_tol=1e-12):
            errors.append("derived_geometry:core_h")

        # h_conv is the scenario feature and must equal the thermal h_outer.
        if not math.isclose(float(design["h_conv"]), finite(row, "h_outer_W_m2K"), rel_tol=1e-12):
            errors.append("h_conv_vs_h_outer_mismatch")

        # Numeric gates from the contract.
        energy = finite(row, "energy_relative_error")
        residual = finite(row, "linear_relative_residual")
        if energy > contract["admission"]["max_energy_relative_error"]:
            errors.append(f"energy_gate:{energy:.3e}")
        if residual > contract["admission"]["max_linear_relative_residual"]:
            errors.append(f"residual_gate:{residual:.3e}")

        if not as_bool(row["mesh_1pct_criterion_passed"]):
            errors.append("mesh_1pct_flag_false")
        if row["acceptance_status"] != "PASS":
            errors.append(f"acceptance_status:{row['acceptance_status']}")
        if row["failure_reason"].strip():
            errors.append(f"failure_reason:{row['failure_reason']}")

        mesh_pct = finite(row, "medium_fine_max_rise_delta_pct")
        if mesh_pct > contract["admission"]["max_medium_fine_temperature_difference_percent"]:
            errors.append(f"mesh_gate:{mesh_pct:.3f}%")

        # Loss accounting and objective derivation.
        p_core = finite(row, "P_core_loaded_W")
        p_cu_active = finite(row, "P_cu_loaded_W")
        p_cu_end = finite(row, "P_cu_end_unmapped_W")
        p_loaded = finite(row, "Q_loaded_W")
        p_out = finite(row, "Q_out_W")
        p_cu_full = p_cu_active + p_cu_end
        p_total = p_core + p_cu_full
        p_mapped = p_core + p_cu_active

        if not close(p_loaded, p_mapped, contract):
            errors.append("loaded_power_identity")
        if not close(p_out, p_loaded, contract):
            errors.append("thermal_energy_balance")

        a_core = finite(loss, "P_core_MODEL_ESTIMATE_W")
        a_cu_active = finite(loss, "P_cu_active_W")
        a_cu_end = finite(loss, "P_cu_end_unmapped_W")
        a_cu_full = finite(loss, "P_cu_full_W")
        a_total = finite(loss, "P_total_MODEL_ESTIMATE_W")
        a_mapped = finite(loss, "P_mapped_2D_MODEL_ESTIMATE_W")
        for name, mine, theirs in (
            ("P_core", p_core, a_core),
            ("P_cu_active", p_cu_active, a_cu_active),
            ("P_cu_end", p_cu_end, a_cu_end),
            ("P_cu_full", p_cu_full, a_cu_full),
            ("P_total", p_total, a_total),
            ("P_loaded_2d", p_loaded, a_mapped),
        ):
            if not close(mine, theirs, contract):
                errors.append(f"loss_accounting_vs_A:{name}")
        if not close(p_total, p_mapped + p_cu_end, contract):
            errors.append("power_identity_total = mapped + end")

        max_rise = finite(row, "max_rise_K")
        ambient = contract["thermal"]["ambient_C"]
        t_max = finite(row, "conditional_T_max_C")
        if not math.isclose(t_max, ambient + max_rise, abs_tol=contract["admission"]["fine_field_table_agreement_atol_K"]):
            errors.append("temperature_unit_or_offset")
        if max_rise <= 0:
            errors.append("nonpositive_temperature_rise")

        # Cross-check the fine row against the per-design 8/4/2 mm table.
        per_design = directory / sample_id
        if not per_design.is_dir():
            errors.append(f"missing_run_directory:{sample_id}")
            cases.append({
                "sample_id": sample_id,
                "grid_rounding_mode": row["grid_rounding_mode"],
                "P_total_model_W": p_total,
                "delta_T_cross_section_K": max_rise,
                "data_origin": row["data_origin"],
                "reserved_role": EXPECTED_ROLE,
                "complete_training_label_available": False,
                "physical_validation_passed": False,
                "adapter_status": "FAIL",
                "errors": errors,
            })
            failures.extend(f"{sample_id}: {error}" for error in errors)
            continue
        mesh_rows = {float(r["max_step_mm"]): r for r in read_csv(per_design / "mesh_and_energy.csv")}
        if sorted(mesh_rows) != [2.0, 4.0, 8.0]:
            errors.append(f"mesh_steps:{sorted(mesh_rows)}")
        else:
            for step, mesh_row in mesh_rows.items():
                if mesh_row["grid_rounding_mode"] != V1_PROTOCOL:
                    errors.append(f"mesh_row_protocol:{step}")
                if as_bool(mesh_row["physical_validation_passed"]):
                    errors.append(f"mesh_row_forbidden_true:{step}")
            fine = mesh_rows[2.0]
            for key in ("cells", "max_rise_K", "Q_loaded_W", "Q_out_W", "energy_relative_error"):
                if not math.isclose(float(fine[key]), float(row[key]), rel_tol=1e-12, abs_tol=1e-15):
                    errors.append(f"summary_vs_mesh_table:{key}")
            recomputed = 100.0 * abs(float(mesh_rows[4.0]["max_rise_K"]) - max_rise) / max_rise
            if not math.isclose(recomputed, mesh_pct, rel_tol=1e-6, abs_tol=1e-9):
                errors.append("mesh_pct_recompute")

        cases.append({
            "sample_id": sample_id,
            "core_w": float(design["core_w"]),
            "core_h": float(design["core_h"]),
            "window_h": float(design["window_h"]),
            "turns": int(turns),
            "wire_r": float(design["wire_r"]),
            "h_conv": float(design["h_conv"]),
            "grid_rounding_mode": row["grid_rounding_mode"],
            "mesh_cells": int(row["cells"]),
            "P_core_MODEL_ESTIMATE_W": p_core,
            "P_cu_full_W": p_cu_full,
            "P_cu_active_W": p_cu_active,
            "P_cu_end_unmapped_W": p_cu_end,
            "P_total_model_W": p_total,
            "P_loaded_2d_W": p_loaded,
            "Q_out_W": p_out,
            "delta_T_cross_section_K": max_rise,
            "T_max_cross_section_C": t_max,
            "energy_relative_error": energy,
            "linear_relative_residual": residual,
            "medium_fine_max_rise_delta_pct": mesh_pct,
            "data_origin": row["data_origin"],
            "reserved_role": EXPECTED_ROLE,
            "complete_training_label_available": False,
            "physical_validation_passed": False,
            "adapter_status": "PASS" if not errors else "FAIL",
            "errors": errors,
        })
        failures.extend(f"{sample_id}: {error}" for error in errors)

    for missing in UNARCHIVED_INPUTS:
        warnings.append(f"not archived in repository: {missing}")

    return {
        "status": "PASS_PILOT6_INTERFACE_DEVELOPMENT_ONLY" if not failures else "FAIL_PILOT6_INTERFACE",
        "contract_version": contract["contract_version"],
        "numerical_protocol": contract["numerical_protocol"],
        "grid_rounding_mode": V1_PROTOCOL,
        "pilot_ids": list(EXPECTED_PILOT_IDS),
        "checked_pilots": len(cases),
        "role": EXPECTED_ROLE,
        "training_pool_size": 0,
        "formal_validation_size": 0,
        "formal_holdout_size": 0,
        "physical_validation_passed": False,
        "new_solves_performed": 0,
        "warnings": warnings,
        "failures": failures,
        "cases": cases,
    }


OBJECTIVE_FIELDS = (
    "sample_id", "core_w", "core_h", "window_h", "turns", "wire_r", "h_conv",
    "grid_rounding_mode", "P_total_model_W", "delta_T_cross_section_K",
    "T_max_cross_section_C", "reserved_role", "complete_training_label_available",
    "physical_validation_passed",
)


def write_objectives(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OBJECTIVE_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for case in report["cases"]:
            writer.writerow(case)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-dir", type=Path, default=DEFAULT_PILOT_DIR)
    parser.add_argument("--designs", type=Path, default=DEFAULT_DESIGNS)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument("--loss-accounting", type=Path, default=DEFAULT_LOSS)
    parser.add_argument("--out", type=Path, help="Write the JSON report to this path")
    parser.add_argument("--objectives-csv", type=Path, help="Write the derived design/objective CSV")
    args = parser.parse_args(argv)

    report = check_pilot(args.pilot_dir, args.designs, args.contract, args.loss_accounting)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    if args.objectives_csv:
        write_objectives(report, args.objectives_csv)
    print(text)
    return 0 if report["status"].startswith("PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
