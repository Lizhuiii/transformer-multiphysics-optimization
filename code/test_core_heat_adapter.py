"""Synthetic unit tests only; not material measurements or production labels."""
import unittest
from core_heat_adapter import map_core_heat


class CoreHeatTests(unittest.TestCase):
    def setUp(self):
        self.meta = dict(material='M19', thickness_mm=.635, frequency_Hz=50, loss_unit='W/kg',
            B_definition='alternating_peak_T', model_use='total_core_loss_only',
            data_kind='published_numeric_table', review_status='reviewed_for_this_project',
            source_url='https://example.invalid/synthetic-test-only', source_locator='synthetic fixture',
            test_conditions='synthetic fixture, not experimental', density_kg_m3=7500)
        self.table = [dict(B_peak_T=x, P_total_W_kg=y) for x,y in [(0,0),(1,2),(2,6)]]
        self.conv = dict(review_status='reviewed_for_this_project', source_locator='synthetic fixture',
            FE_B_definition='synthetic FE induction', material_B_definition='alternating_peak_T',
            FE_volume_definition='synthetic gross volume', field_to_material_B_scale=1,
            material_mass_per_FE_volume_kg_m3=7350, reviewed_max_ellipse_minor_major_ratio=.01)
        self.elements = [dict(element_id=1, volume_m3=.001, B_major_T=.5, B_minor_T=0),
                         dict(element_id=2, volume_m3=.002, B_major_T=1.5, B_minor_T=0)]

    def test_independent_hand_calculation_and_no_false_complete_label(self):
        out, total = map_core_heat(self.elements, self.meta, self.table, self.conv)
        self.assertAlmostEqual(out[0]['q_core_W_m3'], 7350)
        self.assertAlmostEqual(out[1]['q_core_W_m3'], 29400)
        self.assertAlmostEqual(total['P_core_total_W'], 66.15)
        self.assertIsNone(total['P_hysteresis_W']); self.assertIsNone(total['P_eddy_W'])
        self.assertFalse(total['usable_as_complete_transformer_heat_source'])

    def test_high_and_low_range_violations_are_rejected(self):
        self.elements[0]['B_major_T'] = 2.1
        with self.assertRaisesRegex(ValueError,'outside'): map_core_heat(self.elements,self.meta,self.table,self.conv)
        self.elements[0]['B_major_T'] = 0
        with self.assertRaisesRegex(ValueError,'outside'): map_core_heat(self.elements,self.meta,self.table[1:]+[dict(B_peak_T=3,P_total_W_kg=8)],self.conv)

    def test_missing_conversion_and_unreviewed_inputs_rejected(self):
        self.conv['field_to_material_B_scale'] = None
        with self.assertRaises(ValueError): map_core_heat(self.elements,self.meta,self.table,self.conv)
        self.conv['field_to_material_B_scale'] = 1
        self.meta['review_status'] = 'candidate'
        with self.assertRaises(ValueError): map_core_heat(self.elements,self.meta,self.table,self.conv)

    def test_rotation_and_duplicate_elements_rejected(self):
        self.elements[0]['B_minor_T'] = .1
        with self.assertRaisesRegex(ValueError,'trajectory'): map_core_heat(self.elements,self.meta,self.table,self.conv)
        self.elements[0]['B_minor_T'] = 0
        self.elements[1]['element_id'] = 1
        with self.assertRaisesRegex(ValueError,'duplicate'): map_core_heat(self.elements,self.meta,self.table,self.conv)

    def test_mass_and_induction_conversions_are_separate(self):
        self.conv['field_to_material_B_scale'] = 2
        self.elements = self.elements[:1]
        out, _ = map_core_heat(self.elements,self.meta,self.table,self.conv)
        self.assertAlmostEqual(out[0]['B_material_peak_T'],1)
        self.assertAlmostEqual(out[0]['q_core_W_m3'],14700)


if __name__ == '__main__': unittest.main()
