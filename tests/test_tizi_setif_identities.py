import copy
import csv
import io
import json
from pathlib import Path
import unittest

from jsonschema import ValidationError
from tools import compare_tizi_setif_identities as identity
from tools import review_planning_common as common

ROOT = Path(__file__).resolve().parents[1]


class TiziSetifIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((ROOT / identity.INPUT).read_bytes())
        cls.baseline = json.loads((ROOT / identity.historical.INPUT).read_bytes())
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_bytes())
        cls.report, cls.files = identity.build()

    def reject(self, spec, baseline=None, reference=None):
        with self.assertRaises((ValueError, ValidationError)):
            identity.compare(spec, baseline or self.baseline, reference or self.reference)

    def test_reproducible_schema_checked_outputs(self):
        self.assertEqual(identity.build()[1], self.files)
        common.publish(self.files, ROOT / identity.DEST, True)

    def test_exact_counts_without_acceptance(self):
        self.assertEqual(self.report['summary'], {'index_rows_visually_observed': 127, 'historical_annex_members': 127,
            'explicit_identity_proposals_not_accepted': 123, 'unresolved_annex_members_without_codes': 4,
            'unpaired_index_rows_not_assigned': 4, 'proposals_with_same_literal': 83,
            'proposals_with_distinct_literals': 40, 'frozen_1985_name_literal_differences_not_applied': 38,
            'accepted_identities': 0, 'nulls_filled': 0, 'active_539_tasks_added': 0})
        self.assertFalse(self.report['release_eligible'])
        self.assertFalse(self.report['chain_complete'])
        self.assertIsNone(self.report['current_assignment_grade'])
        for proposal in self.report['identity_proposals']:
            self.assertFalse(proposal['accepted_identity'])
            self.assertTrue(proposal['independent_review_pending'])
            self.assertIsNone(proposal['current_assignment_grade'])

    def test_all_historical_members_are_proposed_or_unresolved_once(self):
        proposals = self.report['identity_proposals']
        unresolved = self.report['unresolved_annex_members']
        keys = [identity.member_key(r) for r in proposals + unresolved]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 127)
        for row in unresolved:
            self.assertIsNone(row['index_code_printed'])
        self.assertEqual({r['annex_member_printed'] for r in unresolved},
            {'Aït Yahia Moussa', 'Guellal', 'Beni Oussine', 'Hammam Sokhna'})

    def test_csv_does_not_fill_unresolved_codes(self):
        rows = list(csv.DictReader(io.StringIO(self.files['identity-proposals.csv'].decode())))
        self.assertEqual(len(rows), 127)
        empty = [r for r in rows if not r['index_1985_code_proposal_not_accepted']]
        self.assertEqual(len(empty), 4)
        self.assertEqual({r['status'] for r in empty}, {'identity_unresolved_no_code_binding'})
        self.assertNotIn('current_code', rows[0])

    def test_unpaired_sets_are_not_a_rename_crosswalk(self):
        requests = self.report['primary_identity_source_requests']
        self.assertEqual(len(requests), 2)
        self.assertEqual([r['code_printed'] for req in requests for r in req['unpaired_1985_index_rows_not_assigned']],
            ['1556', '1932', '1948', '1953'])
        self.assertEqual([r['commune_name_printed'] for req in requests for r in req['unpaired_1985_index_rows_not_assigned']],
            ['Oued Ksari', 'Oum Ladioul', 'Guelal Boutaleb', 'Béni Hocine'])
        for request in requests:
            self.assertFalse(request['release_eligible'])
            self.assertNotIn('mapping', request)

    def test_instrument_title_date_and_municipal_not_daira_scope(self):
        self.assertEqual(self.spec['index_instrument_date'], '1985-06-22')
        self.assertEqual(self.spec['sources']['index-1985-p8']['printed_page'], 1052)
        spec = copy.deepcopy(self.spec)
        spec['index_instrument_date'] = '1985-09-30'
        self.reject(spec)
        self.assertTrue(any('municipal seats, not daira seats' in s for s in self.report['limitations']))

    def test_no_approval_or_current_grade(self):
        for key, value in [('release_eligible', True), ('chain_complete', True),
                           ('independent_review_pending', False), ('current_assignment_grade', 'jo')]:
            spec = copy.deepcopy(self.spec)
            spec[key] = value
            self.reject(spec)

    def test_title_and_table_pages_preserve_exact_pairings(self):
        for key, value in [('pdf_page', 16), ('printed_page', 15), ('evidence_image', 'evidence/dairas/continuity/F1985044-p16.png')]:
            spec = copy.deepcopy(self.spec)
            spec['sources']['index-1985-p15'][key] = value
            self.reject(spec)
        spec = copy.deepcopy(self.spec)
        del spec['sources']['index-1985-p8']
        self.reject(spec)

    def test_pdf_and_image_hashes_verified(self):
        for key in ('sha256', 'evidence_sha256'):
            spec = copy.deepcopy(self.spec)
            spec['sources']['index-1985-p18'][key] = '0' * 64
            self.reject(spec)

    def test_index_continuation_boundaries(self):
        index = {r['code_printed']: r for r in self.report['index_rows']}
        for code, expected in {'1544': (15, 'right', 44), '1545': (16, 'left', 1),
                               '1926': (17, 'right', 26), '1927': (18, 'left', 1)}.items():
            row = index[code]
            self.assertEqual((row['source']['pdf_page'], row['column'], row['row_on_page']), expected)
        spec = copy.deepcopy(self.spec)
        spec['index_rows'][44]['source_id'] = 'index-1985-p15'
        self.reject(spec)

    def test_no_neighbor_column_or_municipal_seat_substitution(self):
        for key, value in [('column', 'left'), ('row_on_page', 2), ('table_location', 'upper-table')]:
            spec = copy.deepcopy(self.spec)
            spec['index_rows'][0][key] = value
            self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['index_rows'][0]['municipal_seat_as_daira'] = 'Tizi Ouzou'
        self.reject(spec)

    def test_no_lost_duplicate_or_reordered_index_code(self):
        spec = copy.deepcopy(self.spec)
        spec['index_rows'][1]['code_printed'] = '1501'
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['index_rows'][0], spec['index_rows'][1] = spec['index_rows'][1], spec['index_rows'][0]
        self.reject(spec)

    def test_proposal_must_preserve_both_literal_witnesses(self):
        for key in ('index_commune_name_printed', 'annex_member_printed'):
            spec = copy.deepcopy(self.spec)
            spec['identity_proposals'][0][key] = 'Normalized spelling'
            self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['identity_proposals'][0]['method'] = 'fuzzy_match'
        self.reject(spec)

    def test_no_cross_wilaya_or_duplicate_code_proposal(self):
        for value in ('1901', self.spec['identity_proposals'][1]['index_code_printed']):
            spec = copy.deepcopy(self.spec)
            spec['identity_proposals'][0]['index_code_printed'] = value
            self.reject(spec)

    def test_no_duplicate_annex_member(self):
        spec = copy.deepcopy(self.spec)
        spec['identity_proposals'][1] = copy.deepcopy(spec['identity_proposals'][0])
        self.reject(spec)

    def test_unresolved_members_cannot_gain_codes(self):
        spec = copy.deepcopy(self.spec)
        spec['unresolved_annex_members'][0]['index_code_printed'] = '1556'
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        proposal = spec['identity_proposals'][0]
        unresolved = spec['unresolved_annex_members'][0]
        for key in ('wilaya_code_printed', 'annex_row_in_wilaya', 'annex_member_ordinal', 'annex_member_printed'):
            proposal[key] = unresolved[key]
        proposal['index_code_printed'] = '1556'
        proposal['index_commune_name_printed'] = 'Oued Ksari'
        self.reject(spec)

    def test_no_elimination_pairing_or_lost_unresolved_member(self):
        spec = copy.deepcopy(self.spec)
        spec['unpaired_index_codes_not_assigned'][0] = '1501'
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['unresolved_annex_members'].pop()
        self.reject(spec)

    def test_historical_baseline_hash_and_marker_guards_reused(self):
        baseline = copy.deepcopy(self.baseline)
        baseline['later_markers'][0]['expanded'] = True
        self.reject(self.spec, baseline=baseline)
        baseline = copy.deepcopy(self.baseline)
        baseline['sources']['1991-p11']['evidence_sha256'] = '0' * 64
        self.reject(self.spec, baseline=baseline)

    def test_frozen_stage_is_not_silently_replaced(self):
        reference = copy.deepcopy(self.reference)
        stage = next(h for h in reference['communes']['1501']['history'] if h['year'] == 1985)
        stage['code']['value'] = '9999'
        self.reject(self.spec, reference=reference)
        reference = copy.deepcopy(self.reference)
        stage = next(h for h in reference['communes']['1501']['history'] if h['year'] == 1985)
        stage['name_fr']['grade'] = 'secondary'
        self.reject(self.spec, reference=reference)

    def test_bounded_search_does_not_supply_identity_evidence(self):
        search = json.loads((ROOT / identity.SEARCH).read_bytes())
        self.assertEqual(identity.validate_search(search), {'queries': 5, 'returned_result_entries': 21,
            'secondary_articles_read': 1, 'unreviewed_result_entries': 20, 'new_primary_identity_bridges': 0})
        search['primary_identity_evidence_found'] = True
        with self.assertRaises(ValueError):
            identity.validate_search(search)

    def test_unread_search_hits_cannot_become_operative_or_primary_evidence(self):
        for key, value in [('primary_verified', True), ('classification', 'operative_rename_instrument')]:
            search = json.loads((ROOT / identity.SEARCH).read_bytes())
            search['queries'][2]['results'][0][key] = value
            with self.assertRaises(ValueError):
                identity.validate_search(search)
        search = json.loads((ROOT / identity.SEARCH).read_bytes())
        search['queries'][0]['returned_count'] = 1
        with self.assertRaises(ValueError):
            identity.validate_search(search)

    def test_frozen_literal_differences_remain_unapplied(self):
        differences = {r['code_printed']: r for r in self.report['frozen_1985_literal_differences_not_applied']}
        self.assertEqual(differences['1515']['frozen_1985_name_literal'], 'Bent Atss!')
        self.assertEqual(differences['1515']['commune_name_printed'], 'Beni Aïssi')
        self.assertEqual(differences['1957']['frozen_1985_name_literal'], 'Oued £1 Barad')
        self.assertEqual(differences['1957']['commune_name_printed'], 'Oued Él Barad')
        self.assertTrue(all(r['frozen_name_comparison'] == 'different_literal_not_applied' for r in differences.values()))


if __name__ == '__main__':
    unittest.main()
