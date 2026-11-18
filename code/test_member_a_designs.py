import copy
import json
import unittest
from pathlib import Path
from run_batch import read_csv
from run_member_a_designs import validate_input

ROOT=Path(__file__).resolve().parents[1]

class BenchmarkInputTests(unittest.TestCase):
    def setUp(self):
        self.config=json.loads((ROOT/'data/benchmark_conditions.json').read_text())
        self.samples=read_csv(ROOT/'data/design_samples.csv')
    def test_current_five_designs_are_consistent(self):
        validate_input(self.config,self.samples)
    def test_mislabelled_core_height_is_rejected(self):
        rows=copy.deepcopy(self.samples);rows[0]['core_h']='999'
        with self.assertRaisesRegex(ValueError,'core_h'):validate_input(self.config,rows)
    def test_duplicate_sample_cannot_pass_as_full_batch(self):
        rows=copy.deepcopy(self.samples);rows[-1]=rows[0]
        with self.assertRaisesRegex(ValueError,'sample IDs'):validate_input(self.config,rows)
    def test_configuration_cannot_silently_change_frequency(self):
        self.config['frequency_Hz']=60
        with self.assertRaisesRegex(ValueError,'defaults'):validate_input(self.config,self.samples)

if __name__=='__main__':unittest.main()
