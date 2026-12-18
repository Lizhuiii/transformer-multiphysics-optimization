"""Shared physics features, provenance guards, and synthetic pipeline helpers for Member C.

This module provides:
1. Analytical geometric, electromagnetic, and convective thermal features derived
   from ``em_model.TransformerDesign`` (50 Hz, 50 RMS A-turn, open secondary).
2. Strict provenance checks distinguishing real FEM/thermal datasets from
   explicitly tagged synthetic pipeline-test data.
3. A clearly marked synthetic benchmark generator (``SYNTHETIC_PIPELINE_TEST_NOT_FEM``)
   for end-to-end software and model-comparison verification while the 120-sample
   FEMM + coupled thermal batch is pending.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from em_model import TransformerDesign
from prepare_samples import DESIGN_FIELDS, VARIABLES


REAL_DATA_ORIGIN = "FEMM_THERMAL_COUPLED_VALIDATED"
SYNTHETIC_DATA_ORIGIN = "SYNTHETIC_PIPELINE_TEST_NOT_FEM"

PHYSICS_FEATURE_NAMES = (
    "core_w_m",
    "window_h_m",
    "turns",
    "wire_r_m",
    "h_conv_W_m2K",
    "core_volume_m3",
    "conv_area_m2",
    "inv_h_A_K_per_W",
    "p_cu_analytic_W",
    "j_est_A_m2",
    "mean_flux_path_m",
    "core_cross_section_m2",
)


def make_design(
    core_w: float,
    window_h: float,
    turns: int | float,
    wire_r: float,
    h_conv: float,
    mmf_rms: float = 50.0,
) -> TransformerDesign:
    """Construct a benchmark TransformerDesign at 50 Hz, 50 RMS A-turn, open secondary."""
    return TransformerDesign(
        core_w=float(core_w),
        window_h=float(window_h),
        turns=int(round(float(turns))),
        wire_r=float(wire_r),
        h_conv=float(h_conv),
        mmf_rms=mmf_rms,
        secondary_current_ratio=0.0,
    )


def core_volume_2d(design: TransformerDesign) -> float:
    """2D extruded core volume (outer core rectangle minus two windows)."""
    outer_area = design.core_outer_w * design.core_h
    windows_area = 2.0 * design.window_w * design.window_h
    return (outer_area - windows_area) * design.stack_depth


def outer_convection_area_2d(design: TransformerDesign) -> float:
    """Outer perimeter times stack depth for the 4-side 2D convection boundary."""
    return 2.0 * (design.core_outer_w + design.core_h) * design.stack_depth


def mean_flux_path_length(design: TransformerDesign) -> float:
    """Approximate mean magnetic path length around one shell-type window."""
    return 2.0 * (design.window_h + design.window_w + 0.8 * design.core_w)


def active_copper_loss_rect_open(design: TransformerDesign) -> float:
    """Full-winding DC copper loss at 50 RMS A-turn with open secondary (cu-rect-v1)."""
    delta = design.clearance + design.side_radial_build / 2.0
    mtl = 2.0 * ((design.core_w + 2.0 * delta) + (design.stack_depth + 2.0 * delta))
    r_turn = design.rho_cu * mtl / design.wire_area
    return (design.current_rms ** 2) * design.turns * r_turn


def compute_rect_copper_parts(x_raw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (P_cu_full_W, P_cu_active_W, P_cu_end_W) matching cu-rect-v1-constant-rho."""
    arr = np.asarray(x_raw, dtype=float)
    if arr.ndim == 1:
        arr = arr[None, :]
    core_w = arr[:, 0]
    turns = arr[:, 2]
    wire_r = arr[:, 3]

    window_w = 1.00 * core_w
    stack_depth = 0.12
    clearance = 0.010
    winding_gap = 0.004
    winding_width_fraction = 0.72
    mmf_rms = 50.0
    rho_cu = 1.72e-8

    side_radial_build = (winding_width_fraction * window_w - winding_gap) / 2.0
    delta = clearance + side_radial_build / 2.0
    mtl = 2.0 * ((core_w + 2.0 * delta) + (stack_depth + 2.0 * delta))

    wire_area = math.pi * (wire_r ** 2)
    i_rms = mmf_rms / np.maximum(turns, 1.0)
    coeff = (i_rms ** 2) * rho_cu * turns / np.maximum(wire_area, 1e-15)
    p_cu_full = coeff * mtl
    p_cu_active = coeff * (2.0 * stack_depth)
    p_cu_end = p_cu_full - p_cu_active
    return p_cu_full, p_cu_active, p_cu_end


def compute_physics_features(x_raw: np.ndarray) -> np.ndarray:
    """Compute the 12-dimensional physics-enhanced feature matrix for Nx5 raw inputs."""
    arr = np.asarray(x_raw, dtype=float)
    if arr.ndim == 1:
        arr = arr[None, :]
    if arr.shape[1] != 5:
        raise ValueError(f"Expected 5 raw design variables, got {arr.shape[1]}")

    core_w = arr[:, 0]
    window_h = arr[:, 1]
    turns = arr[:, 2]
    wire_r = arr[:, 3]
    h_conv = arr[:, 4]

    # Geometry ratios matching TransformerDesign defaults
    yoke_h = 0.60 * core_w
    outer_limb_w = 0.60 * core_w
    window_w = 1.00 * core_w
    core_h = window_h + 2.0 * yoke_h
    core_outer_w = core_w + 2.0 * (window_w + outer_limb_w)
    stack_depth = 0.12
    mmf_rms = 50.0

    core_vol = (core_outer_w * core_h - 2.0 * window_w * window_h) * stack_depth
    conv_area = 2.0 * (core_outer_w + core_h) * stack_depth
    inv_h_a = 1.0 / np.maximum(h_conv * conv_area, 1e-12)

    p_cu_full, _, _ = compute_rect_copper_parts(arr)
    wire_area = math.pi * (wire_r ** 2)
    i_rms = mmf_rms / np.maximum(turns, 1.0)
    j_est = i_rms / np.maximum(wire_area, 1e-15)
    flux_path = 2.0 * (window_h + window_w + 0.8 * core_w)
    core_cs = core_w * stack_depth

    return np.column_stack(
        [
            core_w,
            window_h,
            turns,
            wire_r,
            h_conv,
            core_vol,
            conv_area,
            inv_h_a,
            p_cu_full,
            j_est,
            flux_path,
            core_cs,
        ]
    )


def load_real_five_benchmark_summary(repo_root: Path) -> list[dict[str, Any]]:
    """Load the current 5-design A (11-26) + B (12-05) conditional outputs for auditing.

    Explicitly marks ``complete_training_label_available=False`` as recorded by A & B.
    """
    em_path = repo_root / "data/member_a_em_release_20261126/electromagnetic_design_dataset_MODEL_ESTIMATE.csv"
    th_path = repo_root / "results/thermal_core_copper_model_estimate_v1/summary.csv"
    with em_path.open(newline="", encoding="utf-8-sig") as f:
        em_rows = {r["sample_id"]: r for r in csv.DictReader(f)}
    with th_path.open(newline="", encoding="utf-8-sig") as f:
        th_rows = {r["sample_id"]: r for r in csv.DictReader(f)}

    merged = []
    for sid in sorted(em_rows):
        e = em_rows[sid]
        t = th_rows[sid]
        merged.append(
            {
                "sample_id": sid,
                "core_w": float(e["core_w"]),
                "core_h": float(e["core_h"]),
                "window_h": float(e["window_h"]),
                "turns": int(e["turns"]),
                "wire_r": float(e["wire_r"]),
                "h_conv": float(e["h_conv"]),
                "P_core_MODEL_ESTIMATE_W": float(e["P_core_MODEL_ESTIMATE_W"]),
                "P_cu_full_W": float(e["P_cu_full_W"]),
                "P_total_MODEL_ESTIMATE_W": float(e["P_total_MODEL_ESTIMATE_W"]),
                "conditional_max_rise_K": float(t["max_rise_K"]),
                "usable_for_physical_temperature_prediction": False,
                "complete_training_label_available": False,
            }
        )
    return merged


def evaluate_synthetic_benchmark_model(x_raw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Generate deterministic, physics-consistent SYNTHETIC targets for pipeline testing.

    WARNING: This is strictly a ``SYNTHETIC_PIPELINE_TEST_NOT_FEM`` function used only to
    test Member C's data splits, Pure-MLP vs Physics-MLP training, NSGA-II, and plotting
    before the 120-sample FEMM + coupled thermal batch is delivered by Members A and B.
    It does NOT represent validated FEMM or FVM results.
    """
    feats = compute_physics_features(x_raw)
    core_w = feats[:, 0]
    window_h = feats[:, 1]
    turns = feats[:, 2]
    wire_r = feats[:, 3]
    h_conv = feats[:, 4]
    core_vol = feats[:, 5]
    conv_area = feats[:, 6]

    # Calibrated smooth analytical response mimicking the 50 AT core-loss + copper-loss
    # and 2D convective+conductive thermal behavior observed on S001-S005 scales.
    # Specific core loss decreases as core_w grows (lower flux density) with mild window dependence.
    b_proxy = 1.90 * (0.12 / core_w) ** 0.14 * (0.24 / window_h) ** 0.04
    p_spec_vol = 5600.0 * (b_proxy / 1.90) ** 3.1
    p_core = p_spec_vol * core_vol

    # Rectangular winding DC copper loss (2*0.12 m active + end turns)
    i_rms = 50.0 / turns
    mtl_rect = 2.0 * (core_w + 0.12) + 4.0 * 0.010 + math.pi * 0.72 * core_w / 2.0
    p_cu = (i_rms ** 2) * turns * (1.72e-8 * mtl_rect / (math.pi * wire_r ** 2))

    # Mild temperature-feedback coupling factor (~0.3% copper resistance rise)
    dt_conv = (p_core + 0.35 * p_cu) / (h_conv * conv_area)
    dt_cond = 7.8 * (p_core / 90.0) * (0.12 / core_w) ** 0.25 + 1.5 * p_cu
    delta_t_max = dt_conv + dt_cond
    p_total = p_core + p_cu * (1.0 + 0.00393 * 0.5 * delta_t_max)
    return p_total, delta_t_max


def generate_synthetic_dataset(
    lhs_csv_path: Path,
    outdir: Path,
    seed: int = 42,
    ambient_c: float = 20.0,
) -> Path:
    """Create a clearly tagged synthetic dataset bundle matching prepare_samples.py schema."""
    with lhs_csv_path.open(newline="", encoding="utf-8-sig") as f:
        design_rows = list(csv.DictReader(f))

    x_raw = np.array(
        [[float(r[v]) for v in VARIABLES] for r in design_rows],
        dtype=float,
    )
    p_total, delta_t = evaluate_synthetic_benchmark_model(x_raw)

    rng = np.random.default_rng(seed)
    ids = sorted(r["sample_id"] for r in design_rows)
    rng.shuffle(ids)
    holdout = max(1, round(len(ids) * 0.15))
    split_map = {}
    for sid in ids[:holdout]:
        split_map[sid] = "validation"
    for sid in ids[holdout : 2 * holdout]:
        split_map[sid] = "test"
    for sid in ids[2 * holdout :]:
        split_map[sid] = "train"

    outdir.mkdir(parents=True, exist_ok=True)
    dataset_path = outdir / "dataset.csv"
    with dataset_path.open("w", newline="", encoding="utf-8") as f:
        fields = list(DESIGN_FIELDS) + ["P_total", "delta_T_max"]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row, pt, dt in zip(design_rows, p_total, delta_t):
            writer.writerow(
                {
                    "sample_id": row["sample_id"],
                    "core_w": row["core_w"],
                    "core_h": row["core_h"],
                    "window_h": row["window_h"],
                    "turns": row["turns"],
                    "wire_r": row["wire_r"],
                    "h_conv": row["h_conv"],
                    "P_total": f"{pt:.8f}",
                    "delta_T_max": f"{dt:.8f}",
                }
            )

    split_path = outdir / "split_indices.csv"
    with split_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["sample_id", "split"], lineterminator="\n")
        writer.writeheader()
        for sid in sorted(split_map):
            writer.writerow({"sample_id": sid, "split": split_map[sid]})

    quality_path = outdir / "sample_quality.csv"
    with quality_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["sample_id", "eligible", "reason"], lineterminator="\n"
        )
        writer.writeheader()
        for row in design_rows:
            writer.writerow(
                {
                    "sample_id": row["sample_id"],
                    "eligible": 1,
                    "reason": SYNTHETIC_DATA_ORIGIN,
                }
            )

    metadata = {
        "data_origin": SYNTHETIC_DATA_ORIGIN,
        "usable_for_physical_claims": False,
        "complete_training_label_available": False,
        "expected_working_condition": {"frequency_hz": 50, "mmf_rms_aturn": 50, "mesh": "medium"},
        "ambient_c": ambient_c,
        "seed": seed,
        "eligible": len(design_rows),
        "split_counts": {
            "train": sum(v == "train" for v in split_map.values()),
            "validation": sum(v == "validation" for v in split_map.values()),
            "test": sum(v == "test" for v in split_map.values()),
        },
        "note": (
            "Synthetic pipeline-test dataset calibrated only for Member C software and "
            "model-comparison verification. Do NOT cite as real FEMM/thermal results."
        ),
    }
    (outdir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return outdir


def load_prepared_dataset(
    dataset_dir: Path,
    allow_synthetic: bool = False,
) -> tuple[np.ndarray, np.ndarray, list[str], dict[str, str], dict[str, Any]]:
    """Load dataset.csv, split_indices.csv, and metadata.json with provenance guard."""
    meta_path = dataset_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Missing metadata.json in {dataset_dir}")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))

    origin = metadata.get("data_origin", "REAL_PREPARE_SAMPLES")
    if origin == SYNTHETIC_DATA_ORIGIN and not allow_synthetic:
        raise ValueError(
            f"{dataset_dir} is tagged {SYNTHETIC_DATA_ORIGIN}. Pass --allow-synthetic "
            "explicitly to run pipeline tests on synthetic data."
        )

    dataset_path = dataset_dir / "dataset.csv"
    split_path = dataset_dir / "split_indices.csv"
    if not dataset_path.exists() or not split_path.exists():
        raise FileNotFoundError("Expected dataset.csv and split_indices.csv in dataset directory")

    with split_path.open(newline="", encoding="utf-8-sig") as f:
        split_map = {r["sample_id"]: r["split"] for r in csv.DictReader(f)}

    with dataset_path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    if len(rows) < 10:
        raise ValueError(f"Dataset has only {len(rows)} rows; need >= 10 for train/val/test split")

    sample_ids = [r["sample_id"] for r in rows]
    x_raw = np.array([[float(r[v]) for v in VARIABLES] for r in rows], dtype=float)
    y_true = np.array([[float(r["P_total"]), float(r["delta_T_max"])] for r in rows], dtype=float)

    if not np.all(np.isfinite(x_raw)) or not np.all(np.isfinite(y_true)):
        raise ValueError("Dataset contains NaN or Inf values")

    return x_raw, y_true, sample_ids, split_map, metadata
