import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('tlemcen_timeline', ROOT / 'tools/compare_tlemcen_timeline.py')
timeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timeline)


class TlemcenTimelineTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.amendments, self.reference, self.audit = [json.loads((ROOT / p).read_bytes())
            for p in [timeline.SPEC, timeline.AMENDMENTS, timeline.REFERENCE, timeline.AUDIT]]

    def compare(self):
        return timeline.compare(self.spec, self.amendments, self.reference, self.audit)

    def test_three_members_two_group_differences_no_2025_codes(self):
        report = self.compare()
        self.assertEqual(report['summary'], {'members_compared': 3,
            'different_observed_1991_2025_group': 2, 'same_observed_2025_2026_seat_and_members': 3,
            'different_index_code_1985_2026': 2, 'existing_agent_conflicts_referenced': 1,
            'new_active_conflicts_added': 0, 'current_promotions': 0,
            'unchanged_markers_not_expanded': 3, 'codes_assigned_to_2025_annex': 0})
        self.assertTrue(all(set(r['index_code_witnesses']) == {'1985', '2026'} for r in report['comparisons']))
        self.assertTrue(all('annex_2025_code' not in r for r in report['comparisons']))

    def test_el_gor_conflict_already_in_global_audit_not_added(self):
        report = self.compare()
        row = next(r for r in report['comparisons'] if r['name_printed'] == 'El Gor')
        self.assertEqual(row['annex_2025_seat'], 'El Aricha')
        self.assertEqual(row['annex_2026_seat'], 'El Aricha')
        self.assertEqual(row['frozen_daira']['value'], 'Sidi Djillali')
        self.assertEqual(row['existing_agent_outcome'], 'assignment_conflict')
        self.assertIn('6302', self.audit['issues'][0]['confirmed_codes'])
        self.assertEqual(self.audit['issues'][0]['confirmed_count'], 283)

    def test_new_code_cannot_be_copied_into_old_index_witness(self):
        self.spec['member_witnesses'][1]['index_1985']['code_printed'] = '6301'
        with self.assertRaises(ValueError):
            self.compare()

    def test_names_not_matched_fuzzily(self):
        self.spec['member_witnesses'][1]['name_printed_in_all_selected_sources'] = 'El Arîcha'
        with self.assertRaises(ValueError):
            self.compare()

    def test_no_marker_expansion(self):
        amendment = next(a for a in self.amendments['observations'] if a['instrument'] == '25-87')
        marker = next(r for r in amendment['annex_rows'] if r['kind'] == 'unchanged_marker')
        marker['members_printed'] = ['Bab El Assa']
        with self.assertRaises(ValueError):
            self.compare()

    def test_missing_duplicate_or_foreign_member_rejected(self):
        original = copy.deepcopy(self.spec)
        for action in ('remove', 'duplicate', 'foreign'):
            self.spec = copy.deepcopy(original)
            if action == 'remove':
                self.spec['member_witnesses'].pop()
            elif action == 'duplicate':
                self.spec['member_witnesses'].append(copy.deepcopy(self.spec['member_witnesses'][0]))
            else:
                self.spec['before_cell']['members_printed'].append('Bab El Assa')
            with self.assertRaises(ValueError):
                self.compare()

    def test_packet_row_or_code_cannot_drift(self):
        original = copy.deepcopy(self.spec)
        self.spec['member_witnesses'][0]['packet_2026']['table_row'] = 8
        with self.assertRaises(ValueError):
            self.compare()
        self.spec = original
        self.spec['member_witnesses'][2]['packet_2026']['code'] = '6303'
        with self.assertRaises(ValueError):
            self.compare()

    def test_source_page_and_digest_must_match(self):
        self.spec['sources']['index_1985']['printed_page'] = 14
        with self.assertRaises(ValueError):
            self.compare()
        self.spec['sources']['index_1985']['printed_page'] = 1058
        self.spec['sources']['index_1985']['evidence_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.compare()

    def test_approval_or_complete_chain_claim_rejected(self):
        original = copy.deepcopy(self.spec)
        for key, value in [('release_eligible', True), ('chain_complete', True),
                           ('independent_review_pending', False), ('current_assignment_grade', 'jo')]:
            self.spec = copy.deepcopy(original)
            self.spec[key] = value
            with self.assertRaises(ValueError):
                self.compare()

    def test_audit_must_reconcile_with_exact_existing_claim(self):
        row = next(r for r in self.audit['comparisons'] if r['code'] == '6302')
        row['reviewed_seat'] = 'Sidi Djillali'
        with self.assertRaises(ValueError):
            self.compare()

    def test_reproducible_without_changing_frozen_or_packet_inputs(self):
        paths = [timeline.REFERENCE, Path('release-status.json'), Path('extraction/daira-review-packets.json'),
                 Path('extraction/reviewed_dairas/tlemcen_2026_fr.json'),
                 Path('extraction/reviewed_dairas/el_aricha_2026_fr.json')]
        before = {p: (ROOT / p).read_bytes() for p in paths}
        _, files = timeline.build()
        self.assertEqual(before, {p: (ROOT / p).read_bytes() for p in paths})
        for name, content in files.items():
            self.assertEqual((ROOT / timeline.DEST / name).read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
