import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('annex_comparison', ROOT / 'tools/compare_2018_annex_observations.py')
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


class Annex2018ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.before = json.loads((ROOT / comparison.BEFORE).read_bytes())
        self.after = json.loads((ROOT / comparison.AFTER).read_bytes())

    def compare(self):
        return comparison.compare(self.before, self.after)

    def test_seven_literal_members_three_group_differences(self):
        report = self.compare()
        self.assertEqual(len(report['comparisons']), 7)
        changed = [r['after_member_printed'] for r in report['comparisons']
                   if r['relationship'] == 'different_observed_group']
        self.assertEqual(changed, ['Aïn Smara', 'Bordj Omar Driss', 'Debdeb'])
        self.assertEqual([s['before_members'] for s in report['wilaya_summaries']], [12, 6])
        self.assertEqual(report['code_bindings_attempted'], 0)
        self.assertEqual(report['current_promotions'], 0)
        self.assertTrue(all('code' not in row for row in report['comparisons']))

    def test_unchanged_members_not_enumerated_or_code_bound(self):
        report = self.compare()
        self.assertEqual([s['before_members_not_enumerated_in_after'] for s in report['wilaya_summaries']], [9, 2])
        self.assertEqual(len(report['unexpanded_markers']), 2)
        self.assertTrue(all(not r['members_printed'] for r in report['unexpanded_markers']))
        self.assertEqual(report['not_enumerated_members'][1]['before_members_not_enumerated_in_after'],
                         ['Bordj El Houasse', 'Djanet'])

    def test_accent_difference_requires_explicit_witness(self):
        report = self.compare()
        row = next(r for r in report['comparisons'] if r['after_member_printed'] == 'In Aménas')
        self.assertEqual(row['before_member_printed'], 'In Amenas')
        self.assertEqual(row['before_seat_printed'], 'IN AMENAS')
        self.assertEqual(row['after_seat_printed'], 'In Aménas')
        self.before['wilayas'][1]['member_witnesses'][0]['after_member_printed'] = 'In Amenas'
        with self.assertRaises(ValueError):
            self.compare()

    def test_missing_or_duplicate_witness_rejected(self):
        original = copy.deepcopy(self.before)
        self.before['wilayas'][0]['member_witnesses'].pop()
        with self.assertRaises(ValueError):
            self.compare()
        self.before = original
        self.before['wilayas'][0]['member_witnesses'].append(copy.deepcopy(self.before['wilayas'][0]['member_witnesses'][0]))
        with self.assertRaises(ValueError):
            self.compare()

    def test_marker_cannot_fabricate_members(self):
        marker = next(r for r in self.after['observations'][0]['annex_rows']
                      if r['wilaya_code_printed'] == '33' and r['kind'] == 'unchanged_marker')
        marker['members_printed'] = ['Djanet']
        with self.assertRaises(ValueError):
            self.compare()

    def test_wrong_source_page_or_digest_rejected(self):
        self.before['wilayas'][0]['source']['pdf_page'] = 18
        with self.assertRaises(ValueError):
            self.compare()
        self.before['wilayas'][0]['source']['pdf_page'] = 17
        self.before['wilayas'][0]['source']['evidence_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.compare()

    def test_after_rows_cannot_use_neighbouring_wilaya_page(self):
        row = next(r for r in self.after['observations'][0]['annex_rows'] if r['wilaya_code_printed'] == '25')
        row['pdf_page'] = 23
        with self.assertRaises(ValueError):
            self.compare()

    def test_seat_mapping_cannot_be_guessed(self):
        self.before['wilayas'][0]['seat_correspondences'][0]['before_seat_printed'] = 'El Khroub'
        with self.assertRaises(ValueError):
            self.compare()

    def test_acceptance_or_complete_chain_claim_rejected(self):
        original = copy.deepcopy(self.before)
        for key, value in [('release_eligible', True), ('chain_complete', True),
                           ('independent_review_pending', False), ('current_assignment_grade', 'jo')]:
            self.before = copy.deepcopy(original)
            self.before[key] = value
            with self.assertRaises(ValueError):
                self.compare()

    def test_reproduction_has_no_frozen_or_packet_side_effect(self):
        paths = [comparison.BEFORE, comparison.AFTER, Path('releases/2026.1/reference.json'),
                 Path('release-status.json'), Path('extraction/daira-review-packets.json')]
        before = {p: (ROOT / p).read_bytes() for p in paths}
        _, files = comparison.build()
        self.assertEqual(before, {p: (ROOT / p).read_bytes() for p in paths})
        for name, content in files.items():
            self.assertEqual((ROOT / comparison.DEST / name).read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
