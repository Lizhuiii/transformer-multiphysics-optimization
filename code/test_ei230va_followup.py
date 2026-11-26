"""Numerical invariants for mixed prescribed powers and open-gap Robin faces."""
import unittest
import math
import gmsh

import numpy as np
from scipy.sparse.linalg import spsolve
from skfem import MeshTet
from solve_ei230va_dc16_3d import assemble_thermal
from run_ei230va_followup import gap_end_matrix, solve_linear, rounded_quarter_surface


class FollowupChecks(unittest.TestCase):
    def setUp(self):
        self.mesh = MeshTet.init_tensor(*(np.linspace(0, 1, 4) for _ in range(3)))
        center = self.mesh.p[:, self.mesh.t].mean(axis=1)
        self.materials = np.where(center[0] < .5, 1, 2)
        self.basis, self.K, self.H, self.coil, _, self.volumes, self.loads, _, _ = assemble_thermal(
            self.mesh, self.materials, power_octant_W=8.7 / 8)
        self.core = 14.3 / (8 * self.volumes['core']) * self.loads['core']

    def test_separate_and_combined_full_device_power(self):
        self.assertAlmostEqual(8 * self.coil.sum(), 8.7, places=12)
        self.assertAlmostEqual(8 * self.core.sum(), 14.3, places=12)
        self.assertAlmostEqual(8 * (self.core + self.coil).sum(), 23, places=12)

    def test_combined_source_superposition(self):
        matrix = (self.K + self.H).tocsc()
        coil = spsolve(matrix, self.coil)
        core = spsolve(matrix, self.core)
        together = solve_linear(matrix, self.coil + self.core)
        np.testing.assert_allclose(together, coil + core, rtol=2e-9, atol=1e-11)

    def test_gap_cap_excludes_three_symmetry_faces(self):
        matrix, fb = gap_end_matrix(self.mesh, np.full(self.mesh.nelements, 4), 10)
        self.assertAlmostEqual(float(fb.dx.sum()), 3, places=12)
        self.assertAlmostEqual(float(matrix.sum()), 30, places=12)

    def test_elliptic_end_profile_both_axis_orientations(self):
        gmsh.initialize()
        gmsh.option.setNumber('General.Terminal', 0)
        try:
            for rx, ry in [(16.5, 12.72), (16.5, 19.08)]:
                surface = rounded_quarter_surface(rx, ry, 0)
                area = gmsh.model.occ.getMass(2, surface)
                exact = 400 + 20 * (rx + ry) + math.pi * rx * ry / 4
                self.assertAlmostEqual(area, exact, places=8)
        finally:
            gmsh.finalize()

    def test_zero_gap_cap_is_adiabatic(self):
        matrix, _ = gap_end_matrix(self.mesh, np.full(self.mesh.nelements, 4), 0)
        self.assertEqual(float(abs(matrix).sum()), 0)

    def test_added_ambient_conductance_reduces_temperature(self):
        extra, _ = gap_end_matrix(self.mesh, np.full(self.mesh.nelements, 4), 10)
        old = spsolve((self.K + self.H).tocsc(), self.core + self.coil)
        new = spsolve((self.K + self.H + extra).tocsc(), self.core + self.coil)
        self.assertLess(float(new.max()), float(old.max()))
        self.assertTrue(np.all(new <= old + 1e-12))


if __name__ == '__main__':
    unittest.main()
