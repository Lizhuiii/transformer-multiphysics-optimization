"""Shared parameter and geometry helpers for the transformer EM model.

This module intentionally has no third-party dependencies. It is the single
source of truth for the five design variables, derived 2D geometry and a few
first-pass estimates that can be checked before running FEMM.

Usage:
    python code/em_model.py --demo
    python code/em_model.py --core-w 0.12 --window-h 0.24 --turns 300 \
        --wire-r 0.001 --h-conv 10
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from math import pi, sqrt, isfinite


@dataclass(frozen=True)
class TransformerDesign:
    """Five optimization variables plus fixed modelling assumptions."""

    core_w: float = 0.12
    window_h: float = 0.24
    turns: int = 300
    wire_r: float = 0.001
    h_conv: float = 10.0

    frequency: float = 50.0
    stack_depth: float = 0.12
    clearance: float = 0.010
    fill_factor: float = 0.60
    winding_gap: float = 0.004
    winding_width_fraction: float = 0.72
    outer_limb_ratio: float = 0.60
    yoke_ratio: float = 0.60
    window_w_ratio: float = 1.00
    mmf_rms: float = 1500.0
    rho_cu: float = 1.72e-8
    secondary_current_ratio: float = 0.0
    core_material: str = "M-19 Steel"

    @property
    def yoke_h(self) -> float:
        return self.yoke_ratio * self.core_w

    @property
    def outer_limb_w(self) -> float:
        return self.outer_limb_ratio * self.core_w

    @property
    def window_w(self) -> float:
        return self.window_w_ratio * self.core_w

    @property
    def core_h(self) -> float:
        return self.window_h + 2.0 * self.yoke_h

    @property
    def core_outer_w(self) -> float:
        return self.core_w + 2.0 * (self.window_w + self.outer_limb_w)

    @property
    def winding_height(self) -> float:
        return self.window_h - 2.0 * self.clearance

    @property
    def wire_area(self) -> float:
        return pi * self.wire_r**2

    @property
    def copper_area_total(self) -> float:
        return self.turns * self.wire_area / self.fill_factor

    @property
    def wire_pack_thickness(self) -> float:
        """Physical copper pack thickness implied by turns, wire area and fill."""
        return self.copper_area_total / self.winding_height

    @property
    def side_radial_build(self) -> float:
        """Radial thickness of one winding block on one side of the limb."""
        available = self.winding_width_fraction * self.window_w
        return (available - self.winding_gap) / 2.0

    @property
    def radial_build(self) -> float:
        """Total radial build across both winding layers and their gap."""
        return 2.0 * self.side_radial_build + self.winding_gap

    @property
    def mean_turn_length(self) -> float:
        width = self.core_w + 2.0 * self.clearance + self.radial_build
        height = self.winding_height + 2.0 * self.clearance + self.radial_build
        return 2.0 * (width + height)

    @property
    def resistance_per_winding(self) -> float:
        return self.rho_cu * self.turns * self.mean_turn_length / self.wire_area

    @property
    def current_rms(self) -> float:
        return self.mmf_rms / self.turns

    @property
    def current_peak(self) -> float:
        """FEMM AC circuit currents are peak amplitudes, not RMS."""
        return sqrt(2.0) * self.current_rms if self.frequency > 0 else self.current_rms

    @property
    def current_density(self) -> float:
        return self.current_rms / self.wire_area

    @property
    def copper_loss_estimate(self) -> float:
        # Two windings, equal turns and equal RMS current in the base case.
        return 2.0 * self.current_rms**2 * self.resistance_per_winding

    @property
    def core_cross_section(self) -> float:
        return self.core_w * self.stack_depth

    def validate(self) -> None:
        if not isfinite(self.mmf_rms) or self.mmf_rms <= 0:
            raise ValueError("mmf_rms must be finite and positive")
        if not isfinite(self.frequency) or self.frequency < 0:
            raise ValueError("frequency must be finite and non-negative")
        if self.core_w <= 0:
            raise ValueError("core_w must be positive")
        if self.window_h <= 2.0 * self.clearance:
            raise ValueError("window_h must be larger than 2 * clearance")
        if not isinstance(self.turns, int) or self.turns <= 0:
            raise ValueError("turns must be a positive integer")
        if self.wire_r <= 0:
            raise ValueError("wire_r must be positive")
        if self.h_conv <= 0:
            raise ValueError("h_conv must be positive")
        if not 0.0 < self.fill_factor <= 1.0:
            raise ValueError("fill_factor must be in (0, 1]")
        if not 0.0 <= self.secondary_current_ratio <= 1.0:
            raise ValueError("secondary_current_ratio must be in [0, 1]")
        if not self.core_material:
            raise ValueError("core_material must not be empty")
        if self.wire_pack_thickness > self.side_radial_build:
            raise ValueError(
                "copper pack is thicker than the allocated winding slot; "
                "reduce turns/wire_r or increase core_w/window_w"
            )
        if self.radial_build + 2.0 * self.clearance >= self.window_w:
            raise ValueError("winding blocks and clearances do not fit in the window")

    def design_row(self, sample_id: str = "") -> dict[str, float | int | str]:
        return {
            "sample_id": sample_id,
            "core_w": self.core_w,
            "core_h": self.core_h,
            "window_h": self.window_h,
            "turns": self.turns,
            "wire_r": self.wire_r,
            "h_conv": self.h_conv,
        }

    def summary(self) -> dict[str, float | int]:
        return {
            "core_w_m": self.core_w,
            "window_h_m": self.window_h,
            "turns": self.turns,
            "wire_r_m": self.wire_r,
            "h_conv_W_m2K": self.h_conv,
            "yoke_h_m": self.yoke_h,
            "outer_limb_w_m": self.outer_limb_w,
            "window_w_m": self.window_w,
            "core_h_m": self.core_h,
            "core_outer_w_m": self.core_outer_w,
            "winding_height_m": self.winding_height,
            "radial_build_m": self.radial_build,
            "side_radial_build_m": self.side_radial_build,
            "wire_pack_thickness_m": self.wire_pack_thickness,
            "mean_turn_length_m": self.mean_turn_length,
            "current_rms_A": self.current_rms,
            "current_peak_A": self.current_peak,
            "current_density_A_m2": self.current_density,
            "resistance_per_winding_ohm": self.resistance_per_winding,
            "copper_loss_estimate_W": self.copper_loss_estimate,
            "core_cross_section_m2": self.core_cross_section,
            "secondary_current_ratio": self.secondary_current_ratio,
            "core_material": self.core_material,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Transformer EM design helper")
    parser.add_argument("--core-w", type=float, default=0.12)
    parser.add_argument("--window-h", type=float, default=0.24)
    parser.add_argument("--turns", type=int, default=300)
    parser.add_argument("--wire-r", type=float, default=0.001)
    parser.add_argument("--h-conv", type=float, default=10.0)
    parser.add_argument("--mmf", type=float, default=1500.0, help="rated MMF in A-turns (RMS)")
    parser.add_argument("--demo", action="store_true", help="print the default design")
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
    print(json.dumps(design.summary(), ensure_ascii=False, indent=2))
    print("\nCSV row:")
    print(json.dumps(design.design_row(sample_id="demo"), ensure_ascii=False))


if __name__ == "__main__":
    main()

