"""Analytical checks for the optional 3D reference FEM, not fitted to experiment."""
import importlib.util
import unittest

import numpy as np
from scipy.sparse.linalg import spsolve

AVAILABLE = all(importlib.util.find_spec(x) is not None for x in ('gmsh', 'skfem'))
if AVAILABLE:
    from skfem import MeshTet
    from solve_ei230va_dc16_3d import assemble_thermal


@unittest.skipUnless(AVAILABLE, 'Install requirements_reference_dc16.txt for optional 3D FEM tests')
class AnalyticalFEMChecks(unittest.TestCase):
    def setUp(self):
        self.mesh = MeshTet.init_tensor(np.linspace(0, 1, 5), np.linspace(0, 1, 5),
                                        np.linspace(0, 1, 5))

    def layered_slab(self, axis, core_k):
        centers = self.mesh.p[:, self.mesh.t].mean(axis=1)
        material = np.where(centers[axis] < .5, 1, 2)
        basis, K, _, _, _, _, _, _, _ = assemble_thermal(self.mesh, material)
        x = self.mesh.p[axis]
        fixed = np.flatnonzero(np.isclose(x, 0) | np.isclose(x, 1))
        free = np.setdiff1d(np.arange(basis.N), fixed)
        values = np.zeros(basis.N)
        values[np.isclose(x, 1)] = 1.0
        values[free] = spsolve(K[free][:, free], -(K[free][:, fixed] @ values[fixed]))
        resistance = .5 / core_k + .5 / 4.0
        flux = 1.0 / resistance
        exact = np.where(x <= .5, flux * x / core_k,
                         flux * (.5 / core_k + (x - .5) / 4.0))
        np.testing.assert_allclose(values, exact, rtol=0, atol=2e-12)
        # Unit cross-section: total reaction equals the series-conduction heat flux.
        right = np.flatnonzero(np.isclose(x, 1))
        self.assertAlmostEqual(float((K @ values)[right].sum()), flux, places=10)

    def test_series_conduction_x_high_k(self):
        self.layered_slab(0, 44.5)

    def test_series_conduction_y_low_k(self):
        self.layered_slab(1, 2.5)

    def test_conduction_preserves_constant_field(self):
        materials = np.full(self.mesh.nelements, 2)
        basis, K, _, _, _, _, _, _, _ = assemble_thermal(self.mesh, materials)
        np.testing.assert_allclose(K @ np.ones(basis.N), 0, atol=2e-14)
        difference = K - K.T
        self.assertLess(np.max(np.abs(difference.data), initial=0), 1e-14)

    def test_octant_source_and_symmetry_area(self):
        materials = np.full(self.mesh.nelements, 2)
        _, _, _, source, fb, _, _, _, _ = assemble_thermal(self.mesh, materials)
        self.assertAlmostEqual(float(source.sum()) * 8, 16.0)
        # Three unit-area faces exchange heat; x=0, y=0 and z=0 are symmetry planes.
        self.assertAlmostEqual(float(fb.dx.sum()), 3.0)

    def test_robin_manufactured_constant_solution(self):
        materials = np.full(self.mesh.nelements, 2)
        basis, K, H, _, _, _, _, _, _ = assemble_thermal(self.mesh, materials)
        target = np.full(basis.N, 7.0)
        boundary_heating = H @ target
        computed = spsolve((K + H).tocsc(), boundary_heating)
        np.testing.assert_allclose(computed, target, rtol=0, atol=1e-12)


if __name__ == '__main__':
    unittest.main()
