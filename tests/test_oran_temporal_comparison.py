import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('oran_comparison', ROOT / 'tools/compare_oran_annexes.py')
oran = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oran)


class OranTemporalComparisonTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.before, self.after, self.reference = [
            json.loads((ROOT / p).read_text()) for p in (oran.SPEC, oran.BEFORE, oran.AFTER, oran.REFERENCE)]

    def compare(self):
        return oran.compare(self.spec, self.before, self.after, self.reference)

    def test_only_six_literal_members_are_compared(self):
        report = self.compare()
        self.assertEqual(report['summary']['explicit_after_members_compared'], 6)
        self.assertEqual(report['summary']['before_members_not_enumerated_in_2018'], 20)
        self.assertEqual(report['summary']['unchanged_marker_rows_not_expanded'], 3)
        self.assertEqual(report['summary']['current_promotions'], 0)

    def test_one_observed_group_difference_not_a_dated_transfer(self):
        report = self.compare()
        differences = [r for r in report['comparisons'] if r['relationship'] == 'different_observed_group']
        self.assertEqual([r['code_printed_in_1985_index'] for r in differences], ['3123'])
        self.assertEqual(differences[0]['before_seat_printed'], 'BOUTLETIS')
        self.assertEqual(differences[0]['after_seat_printed'], 'Es Senia')
        self.assertEqual(report['summary']['same_corresponding_group'], 5)
        self.assertFalse(report['chain_complete'])

    def test_index_and_annex_names_not_normalized_or_replaced(self):
        report = self.compare()
        row = next(c for c in report['comparisons'] if c['code_printed_in_1985_index'] == '3113')
        self.assertEqual(row['index_name_printed'], 'Sidi Chami')
        self.assertEqual(row['annex_2018_member_printed'], 'Sidi Chahmi')
        self.assertEqual(row['frozen_reference_name'], 'Sidi Chamf')
        self.assertEqual(report['summary']['index_vs_frozen_literal_differences'], 2)

    def test_missing_or_duplicate_identity_witness_rejected(self):
        original = copy.deepcopy(self.spec)
        self.spec['identity_witnesses'].pop()
        with self.assertRaises(ValueError):
            self.compare()
        self.spec = original
        self.spec['identity_witnesses'].append(copy.deepcopy(self.spec['identity_witnesses'][0]))
        with self.assertRaises(ValueError):
            self.compare()

    def test_unknown_member_not_matched_fuzzily(self):
        self.spec['identity_witnesses'][0]['annex_2018_member_printed'] = 'Es Sénia'
        with self.assertRaises(ValueError):
            self.compare()

    def test_unchanged_marker_not_expanded(self):
        marker = next(r for r in self.after['observations'][0]['annex_rows']
                      if r['wilaya_code_printed'] == '31' and r['kind'] == 'unchanged_marker')
        marker['members_printed'] = ['Arzew']
        with self.assertRaises(ValueError):
            self.compare()

    def test_wrong_source_row_page_or_seat_rejected(self):
        row = next(r for r in self.after['observations'][0]['annex_rows']
                   if r['wilaya_code_printed'] == '31' and r['kind'] == 'literal_members')
        row['pdf_page'] = 23
        with self.assertRaises(ValueError):
            self.compare()
        row['pdf_page'] = 22
        self.spec['seat_correspondences'][0]['before_seat_printed'] = 'ES SENIA NORMALIZED'
        with self.assertRaises(ValueError):
            self.compare()

    def test_image_digest_mismatch_rejected(self):
        self.spec['sources']['index_1985']['evidence_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.compare()

    def test_current_acceptance_and_nonnull_promotion_rejected(self):
        original = copy.deepcopy(self.spec)
        for field, value in [('release_eligible', True), ('chain_complete', True),
                             ('independent_review_pending', False), ('current_assignment_grade', 'jo')]:
            self.spec = copy.deepcopy(original)
            self.spec[field] = value
            with self.assertRaises(ValueError):
                self.compare()
        self.spec = original
        self.reference['communes']['3123']['daira'] = {'value': 'Es Senia'}
        with self.assertRaises(ValueError):
            self.compare()

    def test_reproduction_and_frozen_inputs_not_written(self):
        paths = [oran.SPEC, oran.BEFORE, oran.AFTER, oran.REFERENCE]
        before = {p: (ROOT / p).read_bytes() for p in paths}
        _, files = oran.build()
        self.assertEqual(before, {p: (ROOT / p).read_bytes() for p in paths})
        for name, content in files.items():
            self.assertEqual((ROOT / oran.DEST / name).read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
