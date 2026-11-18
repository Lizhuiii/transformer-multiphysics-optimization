import math
import tempfile
import unittest
from pathlib import Path
import numpy as np
from analyze_designs_50 import parse_phasor,read_grid

class PlotDataTests(unittest.TestCase):
    def test_complex_potential_keeps_both_components(self):
        self.assertEqual(parse_phasor('1.2e-3-I*4.5e-4'),complex(.0012,-.00045))
        self.assertEqual(parse_phasor('-1.2e-3+I*4.5e-4'),complex(-.0012,.00045))
    def test_missing_samples_are_not_filled_with_zero(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'fields.csv';p.write_text('x,y,A,Bmag\n0,0,1,2\n1,0,2,3\n0,1,3,4\n')
            x,y,a,b=read_grid(p)
            self.assertTrue(np.isnan(b[1,1]));self.assertTrue(np.isnan(a[1,1].real))
    def test_duplicate_coordinate_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'fields.csv';p.write_text('x,y,A,Bmag\n0,0,1,2\n0,0,2,3\n')
            with self.assertRaisesRegex(ValueError,'repeated'):read_grid(p)

if __name__=='__main__':unittest.main()
