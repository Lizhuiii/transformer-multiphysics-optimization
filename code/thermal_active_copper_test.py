"""Read A's handoff and verify copper-source mapping and a conditional thermal solve."""
import argparse
import csv
import hashlib
import json
import platform
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import scipy
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def inside(x, y, box):
    return (x > box[0]) & (x < box[2]) & (y > box[1]) & (y < box[3])


def aligned_axis(edges, max_step):
    edges = np.unique(edges)
    segments = [
        np.linspace(a, b, max(1, int(np.ceil((b - a) / max_step))) + 1)[:-1]
        for a, b in zip(edges, edges[1:])
    ]
    return np.concatenate([*segments, edges[-1:]])


def validate(handoff, sources, conditions):
    if handoff["interface_version"] != "thermal-handoff-v1":
        raise ValueError("Unsupported handoff version")
    if handoff["units"] != {
        "length": "m", "power": "W", "volume_heat_source": "W/m^3", "volume": "m^3"
    }:
        raise ValueError("Unexpected source units")
    geometry = handoff["geometry"]
    expected = geometry["winding_regions"]
    if len(sources) != len(expected) or {r["region"] for r in sources} != set(expected):
        raise ValueError("Missing or repeated winding region")
    depth = handoff["design"]["stack_depth"]
    for row in sources:
        box = [float(row[key]) for key in ("x_min_m", "y_min_m", "x_max_m", "y_max_m")]
        if not np.allclose(box, expected[row["region"]], rtol=0, atol=1e-12):
            raise ValueError("CSV and JSON geometry differ")
        volume = (box[2] - box[0]) * (box[3] - box[1]) * depth
        if not np.isclose(float(row["depth_m"]), depth):
            raise ValueError("Depth mismatch")
        if not np.isclose(volume, float(row["region_volume_m3"]), rtol=1e-10, atol=1e-15):
            raise ValueError("Source volume mismatch")
        power = float(row["q_W_m3"]) * volume
        if not np.isclose(power, float(row["allocated_power_W"]), rtol=1e-10, atol=1e-15):
            raise ValueError("q times volume differs from allocated power")
        if row["distribution"] != "uniform_over_homogenized_winding_block":
            raise ValueError("Unsupported source distribution")
    for key in ("k_core_W_mK", "k_winding_W_mK", "k_window_W_mK", "h_outer_W_m2K"):
        if not np.isfinite(conditions[key]) or conditions[key] <= 0:
            raise ValueError("Invalid thermal coefficient")
    if not np.isfinite(conditions["ambient_C"]):
        raise ValueError("Invalid ambient temperature")
    if conditions["temperature_feedback_enabled"] or conditions["radiation_enabled"]:
        raise ValueError("This solver implements fixed source and convection")
    if conditions["convection_surfaces"] != "four_outer_sides_of_core_rectangle":
        raise ValueError("Unsupported convection surface")
    if conditions["front_back"] != "adiabatic" or conditions["window_model"] != "stationary_conduction":
        raise ValueError("Unsupported thermal model")
    if conditions["thermal_contact"] != "perfect_temperature_and_flux_continuity":
        raise ValueError("Unsupported interface condition")


def solve(handoff, sources, conditions, max_step):
    geometry = handoff["geometry"]
    boxes = [geometry["core"], geometry["left_window"], geometry["right_window"],
             *geometry["winding_regions"].values()]
    x = aligned_axis([value for box in boxes for value in (box[0], box[2])], max_step)
    y = aligned_axis([value for box in boxes for value in (box[1], box[3])], max_step)
    dx, dy = np.diff(x), np.diff(y)
    xx, yy = np.meshgrid((x[:-1] + x[1:]) / 2, (y[:-1] + y[1:]) / 2)
    window = inside(xx, yy, geometry["left_window"]) | inside(xx, yy, geometry["right_window"])
    regions = np.where(window, 1, 0)
    depth = handoff["design"]["stack_depth"]
    volume = dy[:, None] * dx[None, :] * depth
    heat = np.zeros_like(xx)
    occupied = np.zeros_like(xx, dtype=bool)
    mapping = []
    for row in sources:
        mask = inside(xx, yy, geometry["winding_regions"][row["region"]])
        if np.any(mask & occupied) or np.any(mask & ~window):
            raise ValueError("Winding overlap or winding outside window")
        occupied |= mask
        regions[mask] = 2 if row["region"].startswith("primary") else 3
        heat[mask] = float(row["q_W_m3"]) * volume[mask]
        mapped = float(heat[mask].sum())
        expected_power = float(row["allocated_power_W"])
        if not np.isclose(mapped, expected_power, rtol=1e-10, atol=1e-15):
            raise ValueError("Discrete source integral mismatch")
        mapping.append({
            "max_step_mm": max_step * 1000, "region": row["region"],
            "cells": int(mask.sum()), "volume_m3": float(volume[mask].sum()),
            "input_W": expected_power, "mapped_W": mapped,
            "absolute_error_W": abs(mapped - expected_power),
            "relative_error": abs(mapped - expected_power) / expected_power if expected_power else None,
        })
    winding = occupied
    k = np.where(winding, conditions["k_winding_W_mK"],
                 np.where(window, conditions["k_window_W_mK"], conditions["k_core_W_mK"]))
    target = handoff["heat_source"]["P_cu_formula_W"]
    if not np.isclose(heat.sum(), target, rtol=1e-10, atol=1e-15):
        raise ValueError("Total copper-source integral mismatch")
    if not np.isclose(volume[~window].sum(), handoff["heat_source"]["core_volume_m3"], rtol=1e-10):
        raise ValueError("Discrete core volume mismatch")
    nx, ny = len(dx), len(dy)
    rows, cols, entries = [], [], []
    boundary = np.zeros_like(k)
    for j in range(ny):
        for i in range(nx):
            cell = j * nx + i
            diagonal = 0.0
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ni, nj = i + di, j + dj
                area = depth * (dy[j] if di else dx[i])
                distance = dx[i] if di else dy[j]
                resistance = distance / (2 * k[j, i])
                if 0 <= ni < nx and 0 <= nj < ny:
                    adjacent = dx[ni] if di else dy[nj]
                    conductance = area / (resistance + adjacent / (2 * k[nj, ni]))
                    rows.append(cell)
                    cols.append(nj * nx + ni)
                    entries.append(-conductance)
                else:
                    conductance = area / (resistance + 1 / conditions["h_outer_W_m2K"])
                    boundary[j, i] += conductance
                diagonal += conductance
            rows.append(cell)
            cols.append(cell)
            entries.append(diagonal)

    matrix = coo_matrix((entries, (rows, cols)), shape=(nx * ny, nx * ny)).tocsc()
    rise = spsolve(matrix, heat.ravel()).reshape(k.shape)
    rejected = float(np.sum(boundary * rise))
    generated = float(heat.sum())
    if not np.isclose(generated, rejected, rtol=1e-8, atol=1e-8):
        raise RuntimeError("Heat generation and rejection do not balance")
    if np.allclose(dx, dx[::-1]) and not np.allclose(rise, rise[:, ::-1], atol=1e-7):
        raise RuntimeError("Left and right temperature fields do not match")

    relative_residual = float(np.linalg.norm(matrix @ rise.ravel() - heat.ravel())
                              / np.linalg.norm(heat.ravel()))
    average = float(np.average(rise[~window | winding], weights=volume[~window | winding]))
    summary = {
        "max_step_mm": max_step * 1000, "cells": nx * ny,
        "max_rise_K": float(rise.max()), "solid_mean_rise_K": average,
        "conditional_T_max_C": float(conditions["ambient_C"] + rise.max()),
        "Q_loaded_W": generated, "Q_out_W": rejected,
        "energy_relative_error": abs(generated - rejected) / generated,
        "linear_relative_residual": relative_residual,
        "thermal_solved": True, "usable_for_physical_temperature_prediction": False,
        "complete_heat_available": handoff["heat_source"]["complete_transformer_heat_available"],
        "feedback_enabled": False,
    }
    if relative_residual > 1e-7:
        raise RuntimeError("Excessive linear residual")
    return summary, mapping, x, y, rise, regions


def load_active(path):
    original = json.loads(path.read_text(encoding="utf-8"))
    if (original["interface_version"] != "thermal-active-copper-v2"
            or original["scope"] != "open_secondary_active_z_segments_only"):
        raise ValueError("Expected open-secondary active copper v2 input")
    geometry = original["geometry"]
    source = original["source"]
    regions = source["regions"]
    depth = float(regions[0]["depth_m"])
    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])
    if any(r["allocated_power_W"] < 0 or r["q_W_m3"] < 0
           or (r["region"].startswith("secondary") and r["allocated_power_W"] != 0)
           for r in regions):
        raise ValueError("Invalid open-secondary block power")
    if not np.isclose(source["full_winding_copper_W"],
                      source["mapped_active_copper_W"] + source["endturn_copper_not_mapped_W"],
                      rtol=1e-10, atol=1e-15):
        raise ValueError("Active and end-turn power mismatch")
    # Adapt the input to the existing finite-volume solver's internal format.
    handoff = {
        "interface_version": "thermal-handoff-v1", "case_id": original["sample_id"],
        "model_revision": original["magnetic_revision"], "geometry": geometry,
        "design": {"stack_depth": depth}, "validity": original["validity"],
        "units": {"length": "m", "power": "W", "volume_heat_source": "W/m^3", "volume": "m^3"},
        "heat_source": {
            "P_cu_formula_W": source["mapped_active_copper_W"],
            "core_volume_m3": depth * (area(geometry["core"]) - area(geometry["left_window"])
                                      - area(geometry["right_window"])),
            "complete_transformer_heat_available": False,
        },
    }
    return original, handoff, [dict(row, distribution="uniform_over_homogenized_winding_block")
                               for row in regions]


def run_case(input_file, conditions_file, output_dir):
    original, handoff, sources = load_active(input_file)
    conditions = json.loads(conditions_file.read_text(encoding="utf-8"))
    conditions["h_outer_W_m2K"] = original["thermal_conditions"]["h_conv_scenario_W_m2K"]
    validate(handoff, sources, conditions)
    args = argparse.Namespace(out=output_dir)
    summaries, mapping = [], []
    for step in (0.008, 0.004, 0.002):
        summary, rows, x, y, rise, regions = solve(handoff, sources, conditions, step)
        summaries.append(summary)
        mapping.extend(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "mesh_and_energy.csv", summaries)
    write_csv(args.out / "source_mapping.csv", mapping)
    np.savez_compressed(args.out / "field.npz", x_m=x, y_m=y, rise_K=rise, region=regions)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), layout="constrained")
    colors = ["#596c7a", "#e2e8ef", "#a95027", "#dca35e"]
    axes[0].pcolormesh(x * 1000, y * 1000, regions,
                      cmap=matplotlib.colors.ListedColormap(colors), vmin=-0.5, vmax=3.5)
    axes[0].legend(handles=[Patch(color=color, label=label) for color, label in
                           zip(colors, ["Core", "Window", "Primary", "Secondary"])],
                   loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2, frameon=False)
    axes[0].set_title("Handoff geometry")
    field = axes[1].pcolormesh(x * 1000, y * 1000, rise, cmap="inferno")
    axes[1].set_title("Active copper only · conditional rise")
    fig.colorbar(field, ax=axes[1], label="Conditional temperature rise (K)")
    for ax in axes:
        ax.set(xlabel="x (mm)", ylabel="y (mm)", aspect="equal")
    fig.savefig(args.out / "geometry_and_rise.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 3.5), layout="constrained")
    ax.plot([r["max_step_mm"] for r in summaries],
            [r["max_rise_K"] for r in summaries], "o-")
    ax.set(xlabel="Maximum cell size (mm)", ylabel="Conditional maximum rise (K)")
    ax.invert_xaxis()
    fig.savefig(args.out / "mesh_refinement.png", dpi=180)
    plt.close(fig)

    # A second documented assumption tests the sensitivity to window heat transfer.
    alternative = dict(conditions, k_window_W_mK=0.1)
    comparison, *_ = solve(handoff, sources, alternative, 0.002)
    write_csv(args.out / "window_sensitivity.csv", [
        dict(k_window_W_mK=conditions["k_window_W_mK"], **summaries[-1]),
        dict(k_window_W_mK=alternative["k_window_W_mK"], **comparison),
    ])
    manifest = {
        "case_id": handoff["case_id"], "model_revision": handoff["model_revision"],
        "conditions": conditions, "input_validity": handoff["validity"],
        "thermal_solved": True, "usable_for_physical_temperature_prediction": False,
        "core_heat_W": original["source"]["core_heat_W"],
        "total_transformer_heat_W": original["source"]["total_transformer_heat_W"],
        "endturn_copper_not_mapped_W": original["source"]["endturn_copper_not_mapped_W"],
        "interface_version": original["interface_version"],
        "copper_revision": original["copper_revision"],
        "input_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (input_file, conditions_file)},
        "software": {"python": platform.python_version(), "numpy": np.__version__,
                     "scipy": scipy.__version__, "matplotlib": matplotlib.__version__},
    }
    (args.out / "run_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return dict(sample=original["sample_id"], h=conditions["h_outer_W_m2K"],
                endturn_W=original["source"]["endturn_copper_not_mapped_W"],
                medium_fine_max_rise_delta_pct=100 * abs(summaries[1]["max_rise_K"]
                    - summaries[2]["max_rise_K"]) / summaries[2]["max_rise_K"],
                **summaries[-1])


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=root / "data/thermal_active_copper_v2_50")
    parser.add_argument("--conditions", type=Path, default=root / "data/thermal_test_conditions.json")
    parser.add_argument("--out", type=Path, default=root / "results/thermal_active_copper_v2_50")
    parser.add_argument("--sample", choices=[f"S{i:03}" for i in range(1, 6)])
    args = parser.parse_args()
    samples = [args.sample] if args.sample else [f"S{i:03}" for i in range(1, 6)]
    results = [run_case(args.inputs / f"{sample}.json", args.conditions, args.out / sample)
               for sample in samples]
    write_csv(args.out / ("summary.csv" if not args.sample else f"{args.sample}_summary.csv"), results)
    for result in results:
        print(result["sample"], result["Q_loaded_W"], result["max_rise_K"])


if __name__ == "__main__":
    main()
