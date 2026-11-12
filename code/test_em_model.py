"""Small dependency-free checks for the EM geometry helper."""

from __future__ import annotations

import unittest
import csv
from pathlib import Path

from pathlib import Path

from build_femm_model import build_geometry, build_lua
from em_model import TransformerDesign


class TransformerDesignTests(unittest.TestCase):
    def test_default_design_is_self_consistent(self) -> None:
        design = TransformerDesign()
        design.validate()
        self.assertAlmostEqual(design.core_h, design.window_h + 2 * design.yoke_h)
        self.assertGreater(design.side_radial_build, 0)
        self.assertAlmostEqual(
            design.radial_build,
            2 * design.side_radial_build + design.winding_gap,
        )
        self.assertLess(design.wire_pack_thickness, design.side_radial_build)

    def test_design_row_contains_expected_fields(self) -> None:
        row = TransformerDesign().design_row("S001")
        self.assertEqual(
            list(row),
            ["sample_id", "core_w", "core_h", "window_h", "turns", "wire_r", "h_conv"],
        )

    def test_windings_fit_inside_windows(self) -> None:
        design = TransformerDesign()
        geometry = build_geometry(design)
        left_window = geometry["left_window"]
        right_window = geometry["right_window"]
        for name, region in geometry["winding_regions"].items():
            self.assertGreaterEqual(region[0], left_window[0], name)
            self.assertLessEqual(region[2], right_window[2], name)
            self.assertGreaterEqual(region[1], -design.window_h / 2, name)
            self.assertLessEqual(region[3], design.window_h / 2, name)

    def test_primary_is_adjacent_to_central_limb(self) -> None:
        design = TransformerDesign()
        geometry = build_geometry(design)
        regions = geometry["winding_regions"]
        self.assertGreater(regions["primary_left"][2], regions["secondary_left"][2])
        self.assertLess(regions["primary_right"][0], regions["secondary_right"][0])

    def test_left_and_right_sides_are_mirrored(self) -> None:
        design = TransformerDesign()
        regions = build_geometry(design)["winding_regions"]
        for name in ("primary", "secondary"):
            left = regions[f"{name}_left"]
            right = regions[f"{name}_right"]
            self.assertAlmostEqual(left[0], -right[2])
            self.assertAlmostEqual(left[2], -right[0])

    def test_winding_regions_do_not_overlap(self) -> None:
        design = TransformerDesign()
        regions = build_geometry(design)["winding_regions"]
        names = list(regions)
        for i, first in enumerate(names):
            for second in names[i + 1:]:
                a, b = regions[first], regions[second]
                separated = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
                self.assertTrue(separated, f"{first} overlaps {second}")

    def test_lua_uses_opposite_currents_per_side(self) -> None:
        design = TransformerDesign()
        geometry = build_geometry(design)
        lua = build_lua(
            design,
            geometry,
            Path("model.fem"),
            Path("circuit.csv"),
            "S001",
        )
        for name in ("primary_left", "primary_right", "secondary_left", "secondary_right"):
            self.assertIn(f'mi_addcircprop("{name}"', lua)
        self.assertIn('mi_addcircprop("primary_left", 5, 1)', lua)
        self.assertIn('mi_addcircprop("primary_right", -5, 1)', lua)

    def test_design_space_corners_are_feasible(self) -> None:
        path = Path("data/design_space.csv")
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        bounds = {row["variable"]: (float(row["lower"]), float(row["upper"])) for row in rows}
        keys = ["core_w", "window_h", "turns", "wire_r", "h_conv"]
        from itertools import product

        for values in product(*(bounds[key] for key in keys)):
            kwargs = dict(zip(keys, values))
            kwargs["turns"] = int(kwargs["turns"])
            TransformerDesign(**kwargs).validate()

    def test_impossible_winding_raises(self) -> None:
        design = TransformerDesign(
            core_w=0.08,
            window_h=0.15,
            turns=3000,
            wire_r=0.0015,
        )
        with self.assertRaises(ValueError):
            design.validate()


if __name__ == "__main__":
    unittest.main()
