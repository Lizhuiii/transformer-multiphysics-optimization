"""Conservation and missing-source gates for the A-to-B interface."""
import unittest
from export_thermal_handoff import copper_regions


class MappingTests(unittest.TestCase):
    def test_power_conserved_when_block_volumes_differ(self):
        names = ("primary_left", "primary_right", "secondary_left", "secondary_right")
        geometry = {"winding_regions": {name: [0, 0, i+1, 2] for i, name in enumerate(names)}}
        rows = copper_regions(geometry, .12, 8)
        self.assertAlmostEqual(sum(r["q_W_m3"]*r["region_volume_m3"] for r in rows), 8)
        self.assertEqual(sum(r["allocated_power_W"] for r in rows[:2]), 4)
        self.assertNotEqual(rows[0]["q_W_m3"], rows[-1]["q_W_m3"])

    def test_degenerate_region_rejected(self):
        geometry = {"winding_regions": {"primary_left": [0, 0, 0, 1]}}
        with self.assertRaises(ValueError):
            copper_regions(geometry, .12, 8)


if __name__ == "__main__": unittest.main()
