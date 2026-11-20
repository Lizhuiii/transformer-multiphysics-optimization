"""Map a reviewed single-frequency total-loss table to elemental core heat.

No default loss coefficients, B conversion or effective mass density. This
kernel does not establish physical suitability, complete heat or temperature.
"""
import math
from core_loss_readiness import validate_table, interpolate_in_range


def map_core_heat(elements, table_metadata, loss_rows, conversion):
    points = validate_table(table_metadata, loss_rows)
    if conversion.get('review_status') != 'reviewed_for_this_project':
        raise ValueError('field/mass conversion has not been reviewed')
    for key in ('source_locator', 'FE_B_definition', 'material_B_definition', 'FE_volume_definition'):
        if not conversion.get(key):
            raise ValueError('missing conversion definition: '+key)
    if conversion['material_B_definition'] != 'alternating_peak_T':
        raise ValueError('loss table requires alternating peak induction')
    scale = conversion.get('field_to_material_B_scale')
    density = conversion.get('material_mass_per_FE_volume_kg_m3')
    ratio_limit = conversion.get('reviewed_max_ellipse_minor_major_ratio')
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in (scale, density)):
        raise ValueError('explicit positive field conversion and mass density are required')
    if not isinstance(ratio_limit, (int, float)) or isinstance(ratio_limit, bool) or not 0 <= ratio_limit < 1:
        raise ValueError('reviewed trajectory applicability limit required')
    result = []; seen = set()
    for e in elements:
        eid = e['element_id']
        if eid in seen: raise ValueError('duplicate core element')
        seen.add(eid)
        volume, major, minor = e['volume_m3'], e['B_major_T'], e['B_minor_T']
        if (not all(math.isfinite(v) for v in (volume, major, minor)) or volume <= 0
                or major < 0 or minor < 0 or minor > major):
            raise ValueError('invalid elemental volume or trajectory')
        ratio = minor/major if major else 0
        if ratio > ratio_limit:
            raise ValueError('trajectory exceeds reviewed alternating-loss applicability')
        b = major*scale
        loss = interpolate_in_range(points, b)  # Never extrapolate or clamp.
        q = loss*density
        result.append(dict(element_id=eid, volume_m3=volume, B_material_peak_T=b,
                           specific_total_core_loss_W_kg=loss, q_core_W_m3=q,
                           allocated_core_power_W=q*volume))
    if not result: raise ValueError('empty core mesh')
    total = math.fsum(v['allocated_core_power_W'] for v in result)
    return result, dict(P_core_total_W=total, P_hysteresis_W=None, P_eddy_W=None,
                        source_scope='core_only_total_loss_table',
                        usable_as_complete_transformer_heat_source=False,
                        thermal_solved=False, physical_validation_performed=False,
                        note='Core-only numerical mapping; combine other sources in a separately reviewed interface.')
