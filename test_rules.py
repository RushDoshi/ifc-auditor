"""
test_rules.py — regression tests for rules.py's property-value guards.

Run: python3 test_rules.py

These exist because of a real incident: Duplex_IFC.ifc (a public sample file)
has properties whose value is literally the property's own name (e.g.
FireRating='FireRating') — an exporter defect, not hypothetical. That crashed
audit_window() on a numeric comparison and, separately, silently hid missing
fire-rating findings because a non-empty string is truthy. _num() and
getprop() guard against exactly this. These tests pin that behavior down so
a future edit can't reintroduce either failure mode without a test failing.
"""
import unittest
from rules import (_num, getprop, audit_door, audit_space, audit_wall, audit_window,
                    audit_level, audit_room_classification)


def door(width_mm=900, props=None, eid=1):
    return {'id': eid, 'kind': 'door', 'name': 'TestDoor', 'width_mm': width_mm,
            'props': props or {}}

def space(props=None, eid=1):
    return {'id': eid, 'kind': 'space', 'name': 'TestSpace', 'props': props or {}}

def wall(props=None, eid=1):
    return {'id': eid, 'kind': 'wall', 'name': 'TestWall', 'props': props or {}}

def window(props=None, eid=1):
    return {'id': eid, 'kind': 'window', 'name': 'TestWindow', 'props': props or {}}


class TestNum(unittest.TestCase):
    def test_passes_through_real_numbers(self):
        self.assertEqual(_num(5), 5)
        self.assertEqual(_num(5.5), 5.5)
        self.assertEqual(_num(0), 0)      # falsy-but-valid must not become None
        self.assertEqual(_num(0.0), 0.0)
        self.assertEqual(_num(-3), -3)

    def test_coerces_numeric_strings(self):
        self.assertEqual(_num("1.5"), 1.5)
        self.assertEqual(_num("0"), 0.0)
        self.assertEqual(_num(" 3.5 "), 3.5)  # whitespace must not break it

    def test_rejects_garbage(self):
        self.assertIsNone(_num("GlazingAreaFraction"))  # the actual reported bug
        self.assertIsNone(_num(""))
        self.assertIsNone(_num(None))

    def test_bool_is_not_treated_as_number(self):
        # isinstance(True, int) is True in Python — must not silently become 1/0
        self.assertIsNone(_num(True))
        self.assertIsNone(_num(False))


class TestGetprop(unittest.TestCase):
    def test_real_value_passes_through(self):
        self.assertEqual(getprop({'FireRating': 'FD60'}, 'FireRating'), 'FD60')

    def test_boolean_and_numeric_values_pass_through(self):
        self.assertIs(getprop({'IsExternal': True}, 'IsExternal'), True)
        self.assertEqual(getprop({'Area': 12.5}, 'Area'), 12.5)

    def test_missing_key_is_none(self):
        self.assertIsNone(getprop({}, 'FireRating'))

    def test_echoed_name_pattern_is_treated_as_unset(self):
        # the exact real-world defect: value == the property's own name
        self.assertIsNone(getprop({'FireRating': 'FireRating'}, 'FireRating'))

    def test_echoed_name_match_is_case_insensitive(self):
        self.assertIsNone(getprop({'FireRating': 'firerating'}, 'FireRating'))

    def test_unrelated_string_value_is_not_touched(self):
        # must not over-trigger on any string, only the exact echo
        self.assertEqual(getprop({'FireRating': 'FireRatingPlus'}, 'FireRating'), 'FireRatingPlus')


class TestAuditDoor(unittest.TestCase):
    def test_narrow_exit_door_fails(self):
        out = audit_door(door(width_mm=800, props={'IsExternal': True, 'FireRating': 'FD30'}))
        self.assertTrue(any(f['level'] == 'fail' and 'mm wide' in f['title'] for f in out))

    def test_narrow_internal_door_warns_not_fails(self):
        out = audit_door(door(width_mm=800, props={'FireRating': 'FD30'}))
        self.assertTrue(any(f['level'] == 'warn' for f in out))
        self.assertFalse(any('mm wide' in f['title'] and f['level'] == 'fail' for f in out))

    def test_missing_fire_rating_fails(self):
        out = audit_door(door(width_mm=900, props={}))
        self.assertTrue(any('no fire rating recorded' in f['title'] for f in out))

    def test_corrupted_fire_rating_still_flagged_as_missing(self):
        # the FireRating masking bug: must not be read as "present"
        out = audit_door(door(width_mm=900, props={'FireRating': 'FireRating'}))
        self.assertTrue(any('no fire rating recorded' in f['title'] for f in out))

    def test_is_fire_exit_naming_variant_is_honored(self):
        # some exporters write IsFireExit instead of the schema's FireExit
        out = audit_door(door(width_mm=800, props={'IsFireExit': True, 'FireRating': 'FD30'}))
        self.assertTrue(any(f['level'] == 'fail' and 'mm wide' in f['title'] for f in out))

    def test_corrupted_width_does_not_crash(self):
        out = audit_door(door(width_mm=None, props={'FireRating': 'FD30'}))
        self.assertIsInstance(out, list)  # just must not raise


class TestAuditSpace(unittest.TestCase):
    def test_incomplete_data_warns(self):
        out = audit_space(space(props={}))
        self.assertTrue(any('incomplete fire-safety data' in f['title'] for f in out))

    def test_long_single_exit_travel_fails(self):
        out = audit_space(space(props={'OccupancyNumber': 10, 'TravelDistance': 20000, 'NumberOfExits': 1}))
        self.assertTrue(any(f['level'] == 'fail' and 'escape distance' in f['title'] for f in out))

    def test_high_occupancy_single_exit_fails(self):
        out = audit_space(space(props={'OccupancyNumber': 80, 'TravelDistance': 5000, 'NumberOfExits': 1}))
        self.assertTrue(any(f['level'] == 'fail' and 'only 1 exit' in f['title'] for f in out))

    def test_corrupted_numeric_property_does_not_crash(self):
        out = audit_space(space(props={'OccupancyNumber': 'OccupancyNumber',
                                        'TravelDistance': 'TravelDistance',
                                        'NumberOfExits': 'NumberOfExits'}))
        self.assertTrue(any('incomplete fire-safety data' in f['title'] for f in out))


class TestAuditWall(unittest.TestCase):
    def test_missing_fire_rating_fails(self):
        out = audit_wall(wall(props={}))
        self.assertTrue(any(f['level'] == 'fail' and 'no fire rating recorded' in f['title'] for f in out))

    def test_external_wall_missing_uvalue_warns(self):
        out = audit_wall(wall(props={'FireRating': 'FD60', 'IsExternal': True}))
        self.assertTrue(any('no thermal performance' in f['title'] for f in out))

    def test_corrupted_fire_rating_still_flagged(self):
        out = audit_wall(wall(props={'FireRating': 'FireRating'}))
        self.assertTrue(any(f['level'] == 'fail' and 'no fire rating recorded' in f['title'] for f in out))


class TestAuditWindow(unittest.TestCase):
    def test_uvalue_copied_from_wall_fails(self):
        w = wall(props={'ThermalTransmittance': 1.8})
        out = audit_window(window(props={'ThermalTransmittance': 1.8, 'FireRating': 'FD30'}), [w])
        self.assertTrue(any(f['level'] == 'fail' and "equals the wall's" in f['title'] for f in out))

    def test_high_glazing_fraction_warns(self):
        out = audit_window(window(props={'GlazingAreaFraction': 0.8, 'FireRating': 'FD30'}), [])
        self.assertTrue(any('glazing' in f['title'] for f in out))

    def test_missing_fire_rating_warns(self):
        out = audit_window(window(props={}), [])
        self.assertTrue(any('no fire rating recorded' in f['title'] for f in out))

    def test_corrupted_glazing_fraction_does_not_crash_or_false_warn(self):
        # the exact originally-reported crash: glz was the string 'GlazingAreaFraction'
        out = audit_window(window(props={'GlazingAreaFraction': 'GlazingAreaFraction',
                                          'FireRating': 'FD30'}), [])
        self.assertFalse(any('glazing' in f['title'] for f in out))

    def test_corrupted_fire_rating_still_flagged_as_missing(self):
        out = audit_window(window(props={'FireRating': 'FireRating'}), [])
        self.assertTrue(any('no fire rating recorded' in f['title'] for f in out))

    def test_type_inconsistent_uvalue_does_not_crash(self):
        w = wall(props={'ThermalTransmittance': '1.8'})
        out = audit_window(window(props={'ThermalTransmittance': 1.8, 'FireRating': 'FD30'}), [w])
        self.assertIsInstance(out, list)  # must not raise; matching is a bonus, not required


class TestAuditLevel(unittest.TestCase):
    def test_element_with_no_level_warns(self):
        out = audit_level({'id': 1, 'kind': 'roof', 'name': 'Roof A', 'level': None})
        self.assertTrue(any('no level/storey association' in f['title'] for f in out))

    def test_element_with_a_level_is_silent(self):
        out = audit_level({'id': 1, 'kind': 'roof', 'name': 'Roof A', 'level': 'Level 1'})
        self.assertEqual(out, [])

    def test_applies_to_any_kind_not_just_ruled_ones(self):
        # this check is deliberately not gated by RULED_KINDS
        out = audit_level({'id': 9, 'kind': 'beam', 'name': 'Beam 9', 'level': None})
        self.assertEqual(len(out), 1)


class TestAuditRoomClassification(unittest.TestCase):
    def test_silent_when_no_space_in_the_file_ever_uses_the_field(self):
        spaces = [space(props={}, eid=1), space(props={}, eid=2)]
        out = audit_room_classification(spaces)
        self.assertEqual(out, [])  # would be 100% noise on a file that never uses this field

    def test_flags_only_the_room_missing_it_when_peers_have_it(self):
        spaces = [space(props={'Space Type': 'Office - Open Plan'}, eid=1),
                  space(props={}, eid=2)]
        out = audit_room_classification(spaces)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['element_ids'], [2])

    def test_department_field_name_is_also_recognized(self):
        spaces = [space(props={'Department': 'Cardiology'}, eid=1),
                  space(props={}, eid=2)]
        out = audit_room_classification(spaces)
        self.assertEqual(len(out), 1)

    def test_corrupted_echoed_value_does_not_count_as_present(self):
        # a room with Space Type='Space Type' (the exporter-defect pattern) must not
        # be read as "this file uses the field" — that would suppress the real check
        spaces = [space(props={'Space Type': 'Space Type'}, eid=1), space(props={}, eid=2)]
        out = audit_room_classification(spaces)
        self.assertEqual(out, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
