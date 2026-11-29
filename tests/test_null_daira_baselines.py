import copy
import csv
import io
import json
from pathlib import Path
import unittest

from jsonschema import ValidationError

from tools import summarize_null_daira_baselines as baseline
from tools import review_planning_common as common

ROOT = Path(__file__).resolve().parents[1]


class NullHistoricalBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads((ROOT / baseline.INPUT).read_bytes())
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_bytes())
        cls.report, cls.files = baseline.build()

    def reject(self, document, reference=None):
        with self.assertRaises((ValueError, ValidationError)):
            baseline.summarize(document, reference or self.reference)

    def test_schema_and_reproducible_outputs(self):
        self.assertEqual(self.files, baseline.build()[1])
        common.publish(self.files, ROOT / baseline.DEST, True)

    def test_exact_historical_scope(self):
        self.assertEqual(self.report['summary'], {'historical_wilayas': 2, 'historical_cells': 41,
            'historical_members_not_code_bound': 127, 'later_markers_not_expanded': 3,
            'unique_pdf_files': 3, 'source_page_witnesses': 5, 'nulls_filled': 0,
            'active_539_tasks_added': 0, 'independent_reviews_completed': 0})
        self.assertEqual([(w['historical_cells'], w['historical_members_not_code_bound'])
            for w in self.report['wilaya_summaries']], [(21, 67), (20, 60)])
        self.assertFalse(self.report['release_eligible'])
        self.assertFalse(self.report['chain_complete'])
        self.assertEqual(self.report['code_bindings_attempted'], 0)
        self.assertIsNone(self.report['current_assignment_grade'])
        for row in self.report['members']:
            self.assertFalse(row['release_eligible'])
            self.assertIsNone(row['current_assignment_grade'])
            self.assertEqual(row['identity_crosswalk_status'], 'not_attempted')

    def test_csv_is_code_free_and_preserves_order(self):
        reader = csv.DictReader(io.StringIO(self.files['members.code-free.csv'].decode()))
        self.assertNotIn('code', reader.fieldnames)
        self.assertNotIn('commune_code', reader.fieldnames)
        rows = list(reader)
        self.assertEqual(len(rows), 127)
        self.assertEqual(rows[0]['member_printed'], 'Ouacif')
        self.assertEqual(rows[66]['member_printed'], 'Tizi Ouzou')
        self.assertEqual(rows[67]['member_printed'], 'Aïn Arnat')
        self.assertEqual(rows[-1]['member_printed'], 'Sétif')

    def test_continuation_page_boundary(self):
        members = self.report['members']
        old = next(r for r in members if r['member_printed'] == 'Mizrana')
        new = next(r for r in members if r['member_printed'] == 'Bouzeguène')
        self.assertEqual((old['source']['pdf_page'], old['column'], old['row_on_page']), (11, 'right', 10))
        self.assertEqual((new['source']['pdf_page'], new['column'], new['row_in_wilaya'], new['row_on_page']), (12, 'left', 11, 1))
        last = next(r for r in members if r['member_printed'] == 'Sétif')
        self.assertEqual((last['source']['pdf_page'], last['column'], last['row_on_page']), (14, 'right', 10))

    def test_literals_are_not_normalized(self):
        group = self.document['wilayas'][1]['groups'][12]
        self.assertEqual((group['seat_printed'], group['members_printed']), ('GUIDJEL', ['Guijel', 'Ouled Sabor']))
        self.assertEqual(self.document['wilayas'][0]['groups'][15]['seat_printed'], 'BENNI YENNI')
        doc = copy.deepcopy(self.document)
        doc['wilayas'][1]['groups'][12]['members_printed'][0] = 'Guidjel'
        self.reject(doc)

    def test_no_codes_can_be_added_to_cells_or_document(self):
        for target in ('top', 'group', 'wilaya', 'source', 'marker'):
            doc = copy.deepcopy(self.document)
            selected = {'top': doc, 'group': doc['wilayas'][0]['groups'][0], 'wilaya': doc['wilayas'][0],
                        'source': doc['sources']['1991-p11'], 'marker': doc['later_markers'][0]}[target]
            selected['commune_code'] = '1501'
            self.reject(doc)

    def test_no_acceptance_flags(self):
        for key, value in [('release_eligible', True), ('chain_complete', True),
                           ('independent_review_pending', False), ('current_assignment_grade', 'jo')]:
            doc = copy.deepcopy(self.document)
            doc[key] = value
            self.reject(doc)

    def test_no_scope_expansion(self):
        doc = copy.deepcopy(self.document)
        doc['wilayas'].append(copy.deepcopy(doc['wilayas'][0]))
        self.reject(doc)
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['wilaya_code_printed'] = '14'
        self.reject(doc)

    def test_printed_heading_name_must_match_number(self):
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['wilaya_name_printed'] = 'TIARET'
        self.reject(doc)

    def test_no_page_or_column_substitution(self):
        for key, value in [('source_id', '1991-p12'), ('column', 'left'), ('row_on_page', 2)]:
            doc = copy.deepcopy(self.document)
            doc['wilayas'][0]['groups'][0][key] = value
            self.reject(doc)
        for key, value in [('pdf_page', 12), ('printed_page', 11), ('evidence_image', 'evidence/dairas/continuity/F1991041-p12.png')]:
            doc = copy.deepcopy(self.document)
            doc['sources']['1991-p11'][key] = value
            self.reject(doc)

    def test_no_missing_source_page(self):
        doc = copy.deepcopy(self.document)
        del doc['sources']['1991-p12']
        self.reject(doc)

    def test_pdf_and_image_hashes_are_verified(self):
        for key in ('sha256', 'evidence_sha256'):
            doc = copy.deepcopy(self.document)
            doc['sources']['1991-p11'][key] = '0' * 64
            self.reject(doc)

    def test_no_missing_or_duplicate_rows(self):
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['groups'].pop()
        self.reject(doc)
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['groups'][1]['row_in_wilaya'] = 1
        self.reject(doc)

    def test_no_missing_or_duplicate_members(self):
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['groups'][0]['members_printed'].pop()
        self.reject(doc)
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['groups'][1]['members_printed'][0] = 'Ouacif'
        self.reject(doc)

    def test_no_empty_cells_or_labels(self):
        for key, value in [('seat_printed', ' '), ('members_printed', [])]:
            doc = copy.deepcopy(self.document)
            doc['wilayas'][0]['groups'][0][key] = value
            self.reject(doc)

    def test_no_duplicate_seat(self):
        doc = copy.deepcopy(self.document)
        doc['wilayas'][0]['groups'][1]['seat_printed'] = 'OUACIF'
        self.reject(doc)

    def test_markers_remain_unexpanded_and_not_equated_to_cells(self):
        for marker in self.report['later_markers_not_expanded']:
            self.assertEqual(marker['members_printed'], [])
            self.assertFalse(marker['expanded'])
        for key, value in [('members_printed', ['Ouacif']), ('expanded', True), ('source_id', '1991-p11'),
                           ('selected_wilayas_within_printed_range', ['19'])]:
            doc = copy.deepcopy(self.document)
            doc['later_markers'][0][key] = value
            self.reject(doc)

    def test_no_lost_or_rewritten_marker(self):
        doc = copy.deepcopy(self.document)
        doc['later_markers'].pop()
        self.reject(doc)
        doc = copy.deepcopy(self.document)
        doc['later_markers'][0]['marker_printed'] = 'No changes since 1991'
        self.reject(doc)

    def test_notes_must_locate_an_observed_row(self):
        doc = copy.deepcopy(self.document)
        doc['literal_reading_notes'][0]['row_in_wilaya'] = 99
        self.reject(doc)

    def test_future_changes_cannot_be_treated_as_same_frozen_scope(self):
        reference = copy.deepcopy(self.reference)
        code = next(c for c, row in reference['communes'].items() if row['wilaya_code']['value'] == '15')
        reference['communes'][code]['daira'] = {'value': 'Synthetic future field'}
        self.reject(copy.deepcopy(self.document), reference)

    def test_every_identity_and_intervening_chain_remains_pending(self):
        for next_steps in self.report['next_required_evidence']:
            self.assertEqual(next_steps['index_identity_crosswalk'], 'pending_for_every_historical_member')
            self.assertEqual(next_steps['1991_to_2021_amendments_and_rectifications'], 'not_certified')
            self.assertEqual(next_steps['2021_to_2026_amendments_and_rectifications'], 'not_certified')
        for wilaya in self.report['wilaya_summaries']:
            self.assertEqual(wilaya['individual_historical_to_current_identities_proven'], 0)
            self.assertFalse(wilaya['continuity_certified'])


if __name__ == '__main__':
    unittest.main()
