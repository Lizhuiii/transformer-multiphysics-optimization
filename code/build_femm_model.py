"""Generate a FEMM Lua model for one transformer design.

The script writes a complete FEMM build script, a JSON description of the
generated geometry and a short run note. It does not require FEMM to generate
the files; pass ``--run`` to launch FEMM when it is installed.

Examples:
    python code/build_femm_model.py --sample-id S001
    python code/build_femm_model.py --sample-id S001 --run
    python code/build_femm_model.py --sample-id S001 \
        --core-w 0.12 --window-h 0.24 --turns 300 --wire-r 0.001 --h-conv 10
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

try:
    from em_model import TransformerDesign
except ImportError:  # Allows importing as ``code.build_femm_model``.
    from code.em_model import TransformerDesign


MODEL_REVISION = "em-v2-peak-full-turns"

MESH_PRESETS: dict[str, dict[str, float]] = {
    "coarse": {"core": 0.008, "winding": 0.008, "window_air": 0.015, "air": 0.025},
    "medium": {"core": 0.004, "winding": 0.004, "window_air": 0.010, "air": 0.020},
    "fine": {"core": 0.002, "winding": 0.0025, "window_air": 0.007, "air": 0.015},
}


@dataclass(frozen=True)
class CoreLossParameters:
    """Steinmetz coefficients for P_hyst + P_eddy post-processing.

    The coefficients must be calibrated from the lamination datasheet. They are
    intentionally not filled with guesses in this repository.
    """

    kh: float
    alpha: float
    ke: float

    def validate(self) -> None:
        if self.kh < 0.0 or self.ke < 0.0:
            raise ValueError("core-loss coefficients must be non-negative")
        if self.alpha <= 0.0:
            raise ValueError("Steinmetz exponent alpha must be positive")

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def resolve_core_loss(
    kh: float | None, alpha: float | None, ke: float | None
) -> CoreLossParameters | None:
    """Return a complete parameter set, or None when loss calibration is absent."""

    values = (kh, alpha, ke)
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise ValueError("--core-kh, --core-alpha and --core-ke must be supplied together")
    params = CoreLossParameters(kh=float(kh), alpha=float(alpha), ke=float(ke))
    params.validate()
    return params


def _n(value: float) -> str:
    """Format a number for Lua without locale-dependent separators."""
    if value == 0.0:
        value = 0.0
    return f"{value:.12g}"


def _rect(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def build_geometry(design: TransformerDesign) -> dict[str, object]:
    """Return geometry, labels and winding data for the FEMM script."""

    hw = design.core_w / 2.0
    core_w = design.core_outer_w
    core_h = design.core_h
    yoke_h = design.yoke_h
    outer_limb_w = design.outer_limb_w
    window_w = design.window_w
    margin = max(0.10, 0.80 * design.core_w)

    air = _rect(-core_w / 2.0 - margin, -core_h / 2.0 - margin,
                core_w / 2.0 + margin, core_h / 2.0 + margin)
    core = _rect(-core_w / 2.0, -core_h / 2.0, core_w / 2.0, core_h / 2.0)
    left_window = _rect(
        -core_w / 2.0 + outer_limb_w,
        -core_h / 2.0 + yoke_h,
        -hw,
        core_h / 2.0 - yoke_h,
    )
    right_window = _rect(
        hw,
        -core_h / 2.0 + yoke_h,
        core_w / 2.0 - outer_limb_w,
        core_h / 2.0 - yoke_h,
    )

    y0 = -design.winding_height / 2.0
    y1 = design.winding_height / 2.0
    x0 = hw + design.clearance
    side = design.side_radial_build
    x1 = x0 + side + design.winding_gap

    primary_right = _rect(x0, y0, x0 + side, y1)
    secondary_right = _rect(x1, y0, x1 + side, y1)
    primary_left = _rect(-x0 - side, y0, -x0, y1)
    secondary_left = _rect(-x1 - side, y0, -x1, y1)

    winding_regions = {
        "primary_left": primary_left,
        "secondary_left": secondary_left,
        "primary_right": primary_right,
        "secondary_right": secondary_right,
    }

    for name, region in winding_regions.items():
        if region[0] < left_window[0] or region[2] > right_window[2]:
            raise ValueError(f"{name} exceeds the available window width")
        if region[1] < -design.window_h / 2.0 or region[3] > design.window_h / 2.0:
            raise ValueError(f"{name} exceeds the available window height")

    labels = {
        "air_outside": (0.0, air[3] - margin / 2.0),
        "core": (0.0, core_h / 2.0 - yoke_h / 2.0),
        "window_air_left": (-hw - design.clearance / 2.0, 0.0),
        "window_air_right": (hw + design.clearance / 2.0, 0.0),
        "primary_left": ((primary_left[0] + primary_left[2]) / 2.0, 0.0),
        "secondary_left": ((secondary_left[0] + secondary_left[2]) / 2.0, 0.0),
        "primary_right": ((primary_right[0] + primary_right[2]) / 2.0, 0.0),
        "secondary_right": ((secondary_right[0] + secondary_right[2]) / 2.0, 0.0),
    }

    return {
        "air": air,
        "core": core,
        "left_window": left_window,
        "right_window": right_window,
        "winding_regions": winding_regions,
        "labels": labels,
        "air_margin_m": margin,
    }


def _lua_rect(name: str, rect: tuple[float, float, float, float]) -> str:
    x1, y1, x2, y2 = rect
    return f"add_rect({_n(x1)}, {_n(y1)}, {_n(x2)}, {_n(y2)})  -- {name}"


def build_lua(
    design: TransformerDesign,
    geometry: dict[str, object],
    fem_path: Path,
    result_path: Path,
    sample_id: str,
    diagnostics_path: Path | None = None,
    mesh_level: str = "medium",
    core_loss: CoreLossParameters | None = None,
    export_data_dir: Path | None = None,
) -> str:
    """Build a complete FEMM Lua script for one operating point."""
    if mesh_level not in MESH_PRESETS:
        raise ValueError(f"unknown mesh level: {mesh_level}; choose {sorted(MESH_PRESETS)}")
    mesh = MESH_PRESETS[mesh_level]
    core_loss_enabled = core_loss is not None
    kh = core_loss.kh if core_loss else 0.0
    alpha = core_loss.alpha if core_loss else 0.0
    ke = core_loss.ke if core_loss else 0.0
    diag_target = diagnostics_path or result_path.with_name("diagnostics.csv")
    labels = geometry["labels"]
    regions = geometry["winding_regions"]
    air = geometry["air"]
    core = geometry["core"]
    left_window = geometry["left_window"]
    right_window = geometry["right_window"]
    # Each planar block is one cross-section of ALL N turns of a closed coil.
    # The return side carries the same N conductors, not N/2.
    turns_per_side = design.turns

    def lua_point(point: tuple[float, float]) -> str:
        return f"{_n(point[0])}, {_n(point[1])}"

    def set_label(key: str, material: str, circuit: str = "<None>",
                  turns: float = 0.0, group: int = 0,
                  mesh_size: float = 0.0) -> str:
        x, y = labels[key]
        return (
            f"add_block_label({_n(x)}, {_n(y)}, {json.dumps(material)}, "
            f"{json.dumps(circuit)}, {_n(mesh_size)}, {group}, {_n(turns)})"
        )

    lines: list[str] = [
        "-- Generated by code/build_femm_model.py. Do not edit by hand.",
        "-- Transformer 2D shell-type model with two windings.",
        f"-- sample_id: {sample_id}",
        "",
        "newdocument(0)",
        f"local sample_id = {json.dumps(sample_id)}",
        f"mi_probdef({_n(design.frequency)}, \"meters\", \"planar\", 1e-8, "
        f"{_n(design.stack_depth)}, 30)",
        "",
        "nodes = {}",
        "segments = {}",
        "",
        "function key(x, y)",
        "  if abs(x) < 1e-12 then x = 0.0 end",
        "  if abs(y) < 1e-12 then y = 0.0 end",
        "  return format(\"%.12f,%.12f\", x, y)",
        "end",
        "",
        "function add_node(x, y)",
        "  local k = key(x, y)",
        "  if not nodes[k] then",
        "    nodes[k] = true",
        "    mi_addnode(x, y)",
        "  end",
        "end",
        "",
        "function add_segment(x1, y1, x2, y2)",
        "  add_node(x1, y1); add_node(x2, y2)",
        "  local a = key(x1, y1); local b = key(x2, y2)",
        "  local k = a < b and (a .. \"|\" .. b) or (b .. \"|\" .. a)",
        "  if not segments[k] then",
        "    segments[k] = true",
        "    mi_addsegment(x1, y1, x2, y2)",
        "  end",
        "end",
        "",
        "function add_rect(x1, y1, x2, y2)",
        "  add_segment(x1, y1, x2, y1)",
        "  add_segment(x2, y1, x2, y2)",
        "  add_segment(x2, y2, x1, y2)",
        "  add_segment(x1, y2, x1, y1)",
        "end",
        "",
        "function add_block_label(x, y, material, circuit, mesh_size, group, turns)",
        "  mi_clearselected()",
        "  mi_addblocklabel(x, y)",
        "  mi_selectlabel(x, y)",
        "  mi_setblockprop(material, 0, mesh_size, circuit, 0, group, turns)",
        "  mi_clearselected()",
        "end",
        "",
        "-- Outer air boundary",
        _lua_rect("air", air),
        "",
        "-- Core outer boundary and the two window holes",
        _lua_rect("core", core),
        _lua_rect("left_window", left_window),
        _lua_rect("right_window", right_window),
        "",
        "-- Winding blocks: primary is the inner radial layer on each side.",
    ]

    for name, region in regions.items():
        lines.append(_lua_rect(name, region))

    lines += [
        "",
        "-- Materials: Cduct is in MS/m. M-19 Steel carries the FEMM library",
        "-- nonlinear B-H curve; the reported field is therefore saturation-aware.",
        "-- mi_addmaterial(name, mu_x, mu_y, H_c, J, Cduct, Lam_d, Phi_hmax,",
        "--                Lam_fill, Phi_hx, Phi_hy, NStrands, wire_d)",
        "mi_addmaterial(\"Air\", 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)",
        "mi_addmaterial(\"Copper\", 1, 1, 0, 0, 58, 0, 0, 0, 0, 0, 0, 0)",
        f"mi_getmaterial({json.dumps(design.core_material)})",
        "",
        "-- FEMM AC currents are PEAK per-turn currents; both sides contain N turns.",
        "-- The secondary is open for core-field extraction; rated-load copper",
        "-- loss is still reported separately by the I^2 R post-processing.",
        f"mi_addcircprop(\"primary_left\", {_n(design.current_peak)}, 1)",
        f"mi_addcircprop(\"primary_right\", {_n(-design.current_peak)}, 1)",
        f"mi_addcircprop(\"secondary_left\", {_n(-design.current_peak * design.secondary_current_ratio)}, 1)",
        f"mi_addcircprop(\"secondary_right\", {_n(design.current_peak * design.secondary_current_ratio)}, 1)",
        "",
        "-- A_z = 0 on the outer boundary.",
        "-- mi_addboundprop(name, A0, A1, A2, Phi, Mu, Sig, c0, c1, w, h)",
        "mi_addboundprop(\"A0\", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)",
        "mi_clearselected()",
        f"mi_selectsegment({_n(air[0])}, {_n((air[1] + air[3]) / 2.0)})",
        f"mi_selectsegment({_n(air[2])}, {_n((air[1] + air[3]) / 2.0)})",
        f"mi_selectsegment({_n((air[0] + air[2]) / 2.0)}, {_n(air[3])})",
        f"mi_selectsegment({_n((air[0] + air[2]) / 2.0)}, {_n(air[1])})",
        "mi_setsegmentprop(\"A0\", 0, 0, 0, 0)",
        "mi_clearselected()",
        "",
        "-- Block labels",
        set_label("air_outside", "Air", mesh_size=mesh["air"]),
        set_label("core", design.core_material, group=1, mesh_size=mesh["core"]),
        set_label("window_air_left", "Air", mesh_size=mesh["window_air"]),
        set_label("window_air_right", "Air", mesh_size=mesh["window_air"]),
        set_label("primary_left", "Copper", "primary_left", turns_per_side,
                  group=2, mesh_size=mesh["winding"]),
        set_label("secondary_left", "Copper", "secondary_left", turns_per_side,
                  group=3, mesh_size=mesh["winding"]),
        set_label("primary_right", "Copper", "primary_right", turns_per_side,
                  group=4, mesh_size=mesh["winding"]),
        set_label("secondary_right", "Copper", "secondary_right", turns_per_side,
                  group=5, mesh_size=mesh["winding"]),
        "",
        "mi_createmesh()",
        f"mi_saveas({json.dumps(str(fem_path))})",
        "mi_analyze()",
        "mi_loadsolution()",
        "mo_smooth(\"off\")",
        "",
        "-- Post-processing: FEMM uses complex values for time-harmonic fields;",
        "-- abs() returns the PEAK phasor magnitude. Each triangle contributes",
        "-- area * depth to the volume integral, using values at its centroid.",
        f"local mesh_level = {json.dumps(mesh_level)}",
        f"local core_loss_calibrated = {'true' if core_loss_enabled else 'false'}",
        f"local kh = {_n(kh)}",
        f"local alpha = {_n(alpha)}",
        f"local ke = {_n(ke)}",
        f"local frequency_hz = {_n(design.frequency)}",
        f"local p_cu_dc = {_n(design.copper_loss_estimate)}",
        f"local j_max = {_n(design.current_density)}",
        "",
        "function fmt(x)",
        "  if x == nil then return \"nan\" end",
        "  return format(\"%.12g\", x)",
        "end",
        "",
        "function write_quantity(handle, name, value, unit)",
        "  write(handle, name .. \",\" .. fmt(value) .. \",\" .. unit .. \"\\n\")",
        "end",
        "",
        "local problem_type, problem_freq, depth = mo_getprobleminfo()",
        "local core_volume = 0.0",
        "local core_b2 = 0.0",
        "local core_b_alpha = 0.0",
        "local b_max = 0.0",
        "for k = 1, mo_numelements() do",
        "  local p1, p2, p3, x, y, area, group = mo_getelement(k)",
        "  if group == 1 then",
        "    local A, B1, B2, Sig, E, H1, H2, J = mo_getpointvalues(x, y)",
        "    local bx = abs(B1)",
        "    local by = abs(B2)",
        "    local bmag = sqrt(bx * bx + by * by)",
        "    local dvol = abs(area) * depth",
        "    core_volume = core_volume + dvol",
        "    core_b2 = core_b2 + dvol * bmag * bmag",
        "    core_b_alpha = core_b_alpha + dvol * bmag ^ alpha",
        "    if bmag > b_max then b_max = bmag end",
        "  end",
        "end",
        "",
        "local b_rms = 0.0",
        "if core_volume > 0.0 then b_rms = sqrt(core_b2 / core_volume) end",
        "local p_hyst = kh * frequency_hz * core_b_alpha",
        "local p_eddy = ke * frequency_hz ^ 2 * core_b2",
        "local p_total = p_cu_dc + p_hyst + p_eddy",
        "local valid = 0",
        "if core_loss_calibrated and core_volume > 0.0 then valid = 1 end",
        "local p_core_text = core_loss_calibrated and fmt(p_hyst) or \"nan\"",
        "local p_eddy_text = core_loss_calibrated and fmt(p_eddy) or \"nan\"",
        "local p_total_text = core_loss_calibrated and fmt(p_total) or \"nan\"",
        "",
        f"local results = openfile({json.dumps(str(result_path))}, \"w\")",
        "if results then",
        "  write(results, \"sample_id,P_core,P_eddy,P_cu,P_total,B_max,T_max,T_avg,J_max,valid\\n\")",
        "  write(results, sample_id .. \",\" .. p_core_text .. \",\" .. p_eddy_text .. \",\" "
        ".. fmt(p_cu_dc) .. \",\" .. p_total_text .. \",\" .. fmt(b_max) .. \",,,\" "
        ".. fmt(j_max) .. \",\" .. fmt(valid) .. \"\\n\")",
        "  closefile(results)",
        "end",
        "",
        f"local diagnostics = openfile({json.dumps(str(diag_target))}, \"w\")",
        "if diagnostics then",
        "  write(diagnostics, \"quantity,value,unit\\n\")",
        "  write(diagnostics, \"sample_id,\" .. sample_id .. \",\\n\")",
        "  write(diagnostics, \"mesh_level,\" .. mesh_level .. \",\\n\")",
        "  write_quantity(diagnostics, \"solver_frequency_hz\", problem_freq, \"Hz\")",
        f"  write_quantity(diagnostics, \"specified_mmf_rms_Aturn\", {_n(design.mmf_rms)}, \"Aturn\")",
        f"  write_quantity(diagnostics, \"circuit_current_peak_A\", {_n(design.current_peak)}, \"A\")",
        f"  write_quantity(diagnostics, \"turns_each_cross_section\", {_n(turns_per_side)}, \"1\")",
        "  write_quantity(diagnostics, \"stack_depth_m\", depth, \"m\")",
        "  write_quantity(diagnostics, \"core_volume_m3\", core_volume, \"m^3\")",
        "  write_quantity(diagnostics, \"B_max_T\", b_max, \"T\")",
        "  write_quantity(diagnostics, \"B_rms_T\", b_rms, \"T\")",
        "  local p_hyst_diag = core_loss_calibrated and p_hyst or nil",
        "  local p_eddy_diag = core_loss_calibrated and p_eddy or nil",
        "  local p_total_diag = core_loss_calibrated and p_total or nil",
        "  write_quantity(diagnostics, \"P_hyst_W\", p_hyst_diag, \"W\")",
        "  write_quantity(diagnostics, \"P_eddy_W\", p_eddy_diag, \"W\")",
        "  write_quantity(diagnostics, \"P_cu_W\", p_cu_dc, \"W\")",
        "  write_quantity(diagnostics, \"P_total_W\", p_total_diag, \"W\")",
        "  write_quantity(diagnostics, \"J_max_A_m2\", j_max, \"A/m^2\")",
        "  write_quantity(diagnostics, \"valid\", valid, \"1\")",
        "  write(diagnostics, \"loss_model,\" .. (core_loss_calibrated and \"steinmetz\" "
        "or \"uncalibrated\") .. \",\\n\")",
        "  function write_circuit(handle, name)",
        "    local i, v, flux = mo_getcircuitproperties(name)",
        "    if i ~= nil then write_quantity(handle, name .. \"_current_abs\", abs(i), \"A\") end",
        "    if v ~= nil then write_quantity(handle, name .. \"_voltage_abs\", abs(v), \"V\") end",
        "    if flux ~= nil then",
        "      write_quantity(handle, name .. \"_flux_linkage_abs\", abs(flux), \"Wb\")",
        "    end",
        "  end",
        "  write_circuit(diagnostics, \"primary_left\")",
        "  write_circuit(diagnostics, \"primary_right\")",
        "  write_circuit(diagnostics, \"secondary_left\")",
        "  write_circuit(diagnostics, \"secondary_right\")",
        "  closefile(diagnostics)",
        "end",
        "",
    ]

    if export_data_dir is not None:
        export_data_dir.mkdir(parents=True, exist_ok=True)
        field_path = (export_data_dir / "fields.csv").as_posix()
        node_path = (export_data_dir / "mesh_nodes.csv").as_posix()
        element_path = (export_data_dir / "mesh_elements.csv").as_posix()
        lines += [
            "-- Export field samples and mesh connectivity for Python plotting.",
            f"local field_file = openfile({json.dumps(field_path)}, \"w\")",
            "if field_file then",
            "  write(field_file, \"x,y,A,Bmag\\n\")",
            f"  local x1, y1, x2, y2 = {_n(air[0])}, {_n(air[1])}, {_n(air[2])}, {_n(air[3])}",
            "  local nx, ny = 161, 161",
            "  for i = 0, nx - 1 do",
            "    local x = x1 + (x2 - x1) * i / (nx - 1)",
            "    for j = 0, ny - 1 do",
            "      local y = y1 + (y2 - y1) * j / (ny - 1)",
            "      local A, B1, B2 = mo_getpointvalues(x, y)",
            "      if B1 ~= nil then",
            "        local bx = abs(B1); local by = abs(B2)",
            "        local bmag = sqrt(bx * bx + by * by)",
            "        write(field_file, format(\"%.9g,%.9g,%.9g,%.9g\\n\", x, y, A, bmag))",
            "      end",
            "    end",
            "  end",
            "  closefile(field_file)",
            "end",
            "",
            f"local node_file = openfile({json.dumps(node_path)}, \"w\")",
            "if node_file then",
            "  write(node_file, \"id,x,y\\n\")",
            "  for n = 1, mo_numnodes() do",
            "    local x, y = mo_getnode(n)",
            "    write(node_file, format(\"%d,%.9g,%.9g\\n\", n, x, y))",
            "  end",
            "  closefile(node_file)",
            "end",
            "",
            f"local element_file = openfile({json.dumps(element_path)}, \"w\")",
            "if element_file then",
            "  write(element_file, \"n1,n2,n3,group\\n\")",
            "  for k = 1, mo_numelements() do",
            "    local p1, p2, p3, x, y, area, group = mo_getelement(k)",
            "    write(element_file, format(\"%d,%d,%d,%d\\n\", p1, p2, p3, group))",
            "  end",
            "  closefile(element_file)",
            "end",
            "",
        ]
    return "\n".join(lines)


def run_lua_script(
    lua_path: Path,
    expected_outputs: tuple[Path, ...] = (),
    hidden: bool = True,
) -> None:
    """Run a generated script through FEMM's COM interface.

    FEMM 4.2 on Windows does not accept ``-lua`` from the command line in the
    same way as the documented newer interface. The ActiveFEMM COM object is
    the reliable route and also lets batch jobs reuse one FEMM process.
    """
    try:
        import win32com.client
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required to launch FEMM on Windows; install pywin32 "
            "or run the generated model.lua manually from FEMM."
        ) from exc

    app = win32com.client.Dispatch("femm.ActiveFEMM")
    app.mlab2femm("mi_close()")
    app.mlab2femm(f"setcurrentdirectory('{Path.cwd().as_posix()}')")
    if hidden:
        app.mlab2femm("main_minimize()")
    result = app.mlab2femm(f"dofile('{lua_path.resolve().as_posix()}')")
    app.mlab2femm("mi_close()")
    if result and "error" in result.lower():
        # FEMM 4.2 can leave a stale "data file must be loaded" message after a
        # successful scripted solve. Accept it only when every expected result
        # file was actually written.
        complete = expected_outputs and all(
            path.exists() and path.stat().st_size > 0 for path in expected_outputs
        )
        if not complete:
            raise RuntimeError(result.strip())
        print(f"FEMM warning (results were written): {result.strip()}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a FEMM model for one design")
    parser.add_argument("--sample-id", default="S001")
    parser.add_argument("--outdir", type=Path, default=Path("results/femm_v2"))
    parser.add_argument("--core-w", type=float, default=0.12)
    parser.add_argument("--window-h", type=float, default=0.24)
    parser.add_argument("--turns", type=int, default=300)
    parser.add_argument("--wire-r", type=float, default=0.001)
    parser.add_argument("--h-conv", type=float, default=10.0)
    parser.add_argument("--mmf", type=float, default=1500.0,
                        help="excitation MMF in A-turns (RMS)")
    parser.add_argument("--mesh", choices=sorted(MESH_PRESETS), default="medium")
    parser.add_argument("--figures", action="store_true",
                        help="export field and mesh CSV data for Python plotting")
    parser.add_argument("--core-kh", type=float, default=None,
                        help="Steinmetz hysteresis coefficient (datasheet)")
    parser.add_argument("--core-alpha", type=float, default=None,
                        help="Steinmetz flux-density exponent (datasheet)")
    parser.add_argument("--core-ke", type=float, default=None,
                        help="Steinmetz eddy-current coefficient (datasheet)")
    parser.add_argument("--run", action="store_true", help="Launch FEMM after generation")
    args = parser.parse_args()

    design = TransformerDesign(
        core_w=args.core_w,
        window_h=args.window_h,
        turns=args.turns,
        wire_r=args.wire_r,
        h_conv=args.h_conv,
        mmf_rms=args.mmf,
    )
    design.validate()
    geometry = build_geometry(design)
    try:
        core_loss = resolve_core_loss(args.core_kh, args.core_alpha, args.core_ke)
    except ValueError as exc:
        parser.error(str(exc))

    case_dir = (args.outdir / args.sample_id).resolve()
    case_dir.mkdir(parents=True, exist_ok=True)
    lua_path = case_dir / "model.lua"
    fem_path = case_dir / "model.fem"
    result_path = case_dir / "fem_results.csv"
    diagnostics_path = case_dir / "diagnostics.csv"
    export_data_dir = case_dir / "export" if args.figures else None

    lua_text = build_lua(
        design,
        geometry,
        fem_path,
        result_path,
        args.sample_id,
        diagnostics_path=diagnostics_path,
        mesh_level=args.mesh,
        core_loss=core_loss,
        export_data_dir=export_data_dir,
    )
    lua_path.write_text(lua_text, encoding="utf-8")

    metadata = {
        "sample_id": args.sample_id,
        "design": asdict(design),
        "summary": design.summary(),
        "geometry": geometry,
        "mesh_level": args.mesh,
        "model_revision": MODEL_REVISION,
        "mesh_sizes_m": MESH_PRESETS[args.mesh],
        "core_loss": core_loss.as_dict() if core_loss else None,
        "files": {
            "lua": str(lua_path.resolve()),
            "fem": str(fem_path.resolve()),
            "fem_results": str(result_path.resolve()),
            "diagnostics": str(diagnostics_path.resolve()),
        },
    }
    (case_dir / "design.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    note = (
        "FEMM case generated.\n"
        f"Lua script: {lua_path.resolve()}\n"
        f"FEMM model: {fem_path.resolve()}\n"
        f"Result row: {result_path.resolve()}\n"
        f"Diagnostics: {diagnostics_path.resolve()}\n\n"
        f"Mesh level: {args.mesh}\n"
        f"Core-loss calibration: {'provided' if core_loss else 'not provided'}\n"
        "Open FEMM and run the Lua script, or use --run if FEMM is installed.\n"
        "Without all three --core-kh/--core-alpha/--core-ke arguments, B_max and\n"
        "J_max are exported but P_core/P_eddy/P_total are nan and valid=0.\n"
        "Check the geometry, mesh and field lines before batch generation.\n"
    )
    (case_dir / "README.txt").write_text(note, encoding="utf-8")

    print(f"Lua script: {lua_path.resolve()}")
    print(f"Design metadata: {(case_dir / 'design.json').resolve()}")
    print(f"Expected results: {result_path.resolve()}")

    if args.run:
        try:
            run_lua_script(lua_path, (result_path, diagnostics_path))
        except RuntimeError as exc:
            print(f"FEMM run failed: {exc}", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

