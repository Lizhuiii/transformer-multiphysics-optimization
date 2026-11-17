"""Regression checks for physical excitation conventions and sweep isolation."""
import math
import re
import unittest
from pathlib import Path
from em_model import TransformerDesign
from build_femm_model import build_geometry, build_lua
from run_batch import build_command

class ExcitationAuditTests(unittest.TestCase):
    def test_ampere_loop_encloses_full_coil_mmf(self):
        d=TransformerDesign(turns=300,mmf_rms=600)
        lua=build_lua(d,build_geometry(d),Path('m.fem'),Path('r.csv'),'x')
        # A contour through the center and one return limb encloses ONE side of
        # the coil, containing N conductors. Counting both sides would cancel.
        current=float(re.search(r'mi_addcircprop\("primary_left", ([^,]+), 1\)',lua)[1])
        turns=float(re.search(r'add_block_label\([^\n]*"Copper", "primary_left", [^,]+, 2, ([^)]+)\)',lua)[1])
        self.assertAlmostEqual(current*turns/math.sqrt(2),600,places=7)

    def test_peak_conversion_preserves_copper_power(self):
        d=TransformerDesign()
        self.assertAlmostEqual(d.current_peak**2*d.resistance_per_winding,d.copper_loss_estimate)
        self.assertAlmostEqual(d.current_rms,5)

    def test_batch_passes_selected_mmf(self):
        s={k:str(v) for k,v in TransformerDesign().design_row('x').items()}
        cmd=build_command(s,Path('solver.py'),Path('out'),'coarse',None,False,mmf=100)
        self.assertEqual(cmd[cmd.index('--mmf')+1],'100')

    def test_invalid_mmf_is_rejected(self):
        for m in (0,-1,math.nan,math.inf):
            with self.assertRaises(ValueError): TransformerDesign(mmf_rms=m).validate()

if __name__=='__main__':unittest.main()
