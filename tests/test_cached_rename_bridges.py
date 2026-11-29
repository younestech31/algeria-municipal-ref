import copy
import json
from pathlib import Path
import tempfile
import unittest

from jsonschema import ValidationError
from tools import compare_cached_rename_bridges as overlay
from tools import verify_cached_gazette_facsimiles as cache
from tools import review_planning_common as common

ROOT = Path(__file__).resolve().parents[1]


class CachedFacsimileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads((ROOT / cache.MANIFEST).read_bytes())

    def test_six_pngs_are_not_pdf_or_independent_authentication(self):
        result = cache.verify(self.document)
        self.assertEqual(result['cached_png_files'], 6)
        self.assertEqual(result['operative_page_facsimiles'], 4)
        self.assertEqual(result['issue_cover_facsimiles'], 2)
        self.assertEqual(result['full_issue_pdfs_acquired'], 0)
        self.assertFalse(result['government_origin_authenticated'])
        self.assertFalse(result['independent_review_completed'])
        self.assertFalse(result['release_eligible'])

    def test_no_manifest_approval_or_new_claim(self):
        for key, value in [('release_eligible', True), ('chain_complete', True),
                           ('independent_review_completed', True), ('independent_review_pending', False), ('accepted', True)]:
            doc = copy.deepcopy(self.document)
            doc[key] = value
            with self.assertRaises(ValueError):
                cache.verify(doc)

    def test_png_hash_or_filename_cannot_become_pdf_evidence(self):
        for key, value in [('pdf_sha256', self.document['assets'][0]['sha256']), ('pdf_file', 'a.pdf'),
                           ('pdf_page', 14), ('full_issue_verified', True), ('government_origin_authenticated', True),
                           ('source_kind', 'official_pdf'), ('grade', 'jo')]:
            doc = copy.deepcopy(self.document)
            doc['assets'][0][key] = value
            with self.assertRaises(ValueError):
                cache.verify(doc)

    def test_source_paths_commit_and_blob_are_pinned(self):
        for key, value in [('file', '../../escape.png'), ('upstream_url', 'https://github.com/unpinned/main/a.png'),
                           ('git_blob_sha', '0' * 40), ('printed_page', 14)]:
            doc = copy.deepcopy(self.document)
            doc['assets'][0][key] = value
            with self.assertRaises(ValueError):
                cache.verify(doc)
        doc = copy.deepcopy(self.document)
        doc['ref'] = 'main'
        with self.assertRaises(ValueError):
            cache.verify(doc)

    def test_metadata_and_cached_byte_drift_are_rejected(self):
        for key, value in [('sha256', '0' * 64), ('width', 1), ('size_bytes', 1)]:
            doc = copy.deepcopy(self.document)
            doc['assets'][0][key] = value
            with self.assertRaises(ValueError):
                cache.verify(doc)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / self.document['assets'][0]['file']
            path.parent.mkdir(parents=True)
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                cache.verify(self.document, root)

    def test_missing_or_duplicate_asset(self):
        doc = copy.deepcopy(self.document)
        doc['assets'].pop()
        with self.assertRaises(ValueError):
            cache.verify(doc)
        doc = copy.deepcopy(self.document)
        doc['assets'][1] = copy.deepcopy(doc['assets'][0])
        with self.assertRaises(ValueError):
            cache.verify(doc)

    def test_png_structure_crc_and_no_trailing_data(self):
        data = (ROOT / self.document['assets'][0]['file']).read_bytes()
        self.assertEqual(cache.png_dimensions(data), (self.document['assets'][0]['width'], self.document['assets'][0]['height']))
        corrupted = bytearray(data)
        corrupted[-1] ^= 1
        for bad in (b'%PDF-1.7', data[:24], data + b'extra', bytes(corrupted)):
            with self.assertRaises(ValueError):
                cache.png_dimensions(bad)

    def test_partial_searches_and_same_owner_workpapers_are_not_independent(self):
        for query in self.document['discovery']['queries']:
            self.assertEqual(query['retrieval_scope'], 'first_page_only_not_exhaustive')
        doc = copy.deepcopy(self.document)
        doc['discovery']['queries'][0]['retrieval_scope'] = 'complete_legal_search'
        with self.assertRaises(ValueError):
            cache.verify(doc)
        doc = copy.deepcopy(self.document)
        doc['discovery']['secondary_documents_read'][0]['classification'] = 'independent_approval'
        with self.assertRaises(ValueError):
            cache.verify(doc)


class CachedRenameBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((ROOT / overlay.INPUT).read_bytes())
        cls.cache = json.loads((ROOT / cache.MANIFEST).read_bytes())
        cls.prior = json.loads((ROOT / overlay.identity.INPUT).read_bytes())
        cls.baseline = json.loads((ROOT / overlay.identity.historical.INPUT).read_bytes())
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_bytes())
        cls.report, cls.files = overlay.build()

    def reject(self, spec, cached=None):
        with self.assertRaises((ValueError, ValidationError)):
            overlay.compare(spec, cached or self.cache, self.prior, self.baseline, self.reference)

    def test_reproducible_outputs(self):
        self.assertEqual(overlay.build()[1], self.files)
        common.publish(self.files, ROOT / overlay.DEST, True)

    def test_two_new_proposals_not_approval_or_current_assignments(self):
        self.assertEqual(self.report['summary'], {'prior_explicit_proposals_not_accepted': 123,
            'prior_unresolved_historical_members': 4, 'bilingual_rename_acts_observed_in_cached_pages': 2,
            'additional_identity_proposals_not_accepted': 2, 'combined_identity_proposals_not_accepted': 125,
            'remaining_historical_members_without_codes': 2, 'full_issue_pdfs_acquired': 0,
            'accepted_identities': 0, 'nulls_filled': 0, 'active_539_tasks_added': 0})
        for p in self.report['rename_bridge_proposals']:
            self.assertFalse(p['accepted_identity'])
            self.assertFalse(p['release_eligible'])
            self.assertFalse(p['daira_transfer_inferred'])
            self.assertFalse(p['full_issue_pdf_verified'])
            self.assertFalse(p['government_origin_authenticated'])
            self.assertIsNone(p['current_assignment_grade'])
            self.assertIsNone(p['register_code_printed_in_rename_act'])
            self.assertIsNone(p['valid_from'])

    def test_act_date_publication_and_printed_pages_are_distinct(self):
        first, second = self.report['rename_bridge_proposals']
        self.assertEqual((first['instrument_date'], first['publication_date']), ('1989-11-12', '1990-01-24'))
        self.assertEqual((second['instrument_date'], second['publication_date']), ('1987-11-11', '1988-03-02'))
        self.assertEqual(first['cached_page_sources']['fr_page_asset']['printed_page'], 165)
        self.assertEqual(second['cached_page_sources']['ar_page_asset']['printed_page'], 381)
        self.assertNotIn('pdf_page', first['cached_page_sources']['fr_page_asset'])

    def test_material_unresolved_members_remain_code_unbound(self):
        remaining = self.report['remaining_unresolved_members']
        self.assertEqual({m['annex_member_printed'] for m in remaining}, {'Beni Oussine', 'Hammam Sokhna'})
        self.assertTrue(all(m['index_code_printed'] is None for m in remaining))
        request = self.report['remaining_primary_identity_source_request']
        self.assertEqual([r['code_printed'] for r in request['unpaired_1985_index_rows_not_assigned']], ['1932', '1953'])
        self.assertNotIn('mapping', request)

    def test_no_top_level_approval_or_grade(self):
        for key, value in [('release_eligible', True), ('chain_complete', True), ('accepted_identities', 2),
                           ('current_assignment_grade', 'jo'), ('independent_review_pending', False)]:
            spec = copy.deepcopy(self.spec)
            spec[key] = value
            self.reject(spec)

    def test_no_inferred_code_in_act_or_effective_date(self):
        for key, value in [('register_code_printed_in_rename_act', '1556'), ('valid_from', '1989-11-12'),
                           ('accepted_identity', True), ('independent_review_pending', False)]:
            spec = copy.deepcopy(self.spec)
            spec['bridges'][0][key] = value
            self.reject(spec)

    def test_no_literal_normalization(self):
        second = self.report['rename_bridge_proposals'][1]
        self.assertEqual(second['index_name_fr_1985'], 'Guelal Boutaleb')
        self.assertEqual(second['old_fr_printed'], 'Guellal Boutaleb')
        spec = copy.deepcopy(self.spec)
        spec['bridges'][1]['old_fr_printed'] = 'Guelal Boutaleb'
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['bridges'][1]['index_to_act_old_label_relation'] = 'same_literal'
        self.reject(spec)

    def test_wrong_act_date_issue_or_edition(self):
        for key, value in [('instrument_date', '1990-01-24'), ('issue_number', 9), ('fr_page_asset', self.spec['bridges'][1]['fr_page_asset']),
                           ('ar_page_asset', self.spec['bridges'][0]['fr_page_asset']), ('issue_cover_asset', self.spec['bridges'][0]['fr_page_asset'])]:
            spec = copy.deepcopy(self.spec)
            spec['bridges'][0][key] = value
            self.reject(spec)

    def test_overlay_cannot_rebind_a_neighbor_cell_member(self):
        for key, value in [('annex_row_in_wilaya', 6), ('annex_member_ordinal', 1), ('annex_member_fr_1991', 'Frikat')]:
            spec = copy.deepcopy(self.spec)
            spec['bridges'][0][key] = value
            self.reject(spec)

    def test_no_extra_or_missing_bridge(self):
        spec = copy.deepcopy(self.spec)
        spec['bridges'].pop()
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['bridges'][1] = copy.deepcopy(spec['bridges'][0])
        self.reject(spec)

    def test_arabic_context_source_is_local_pdf_and_hash_verified(self):
        for key, value in [('pdf_page', 24), ('printed_page', 25), ('evidence_sha256', '0' * 64)]:
            spec = copy.deepcopy(self.spec)
            spec['arabic_1985_context']['source'][key] = value
            self.reject(spec)

    def test_municipal_seat_cannot_replace_commune_name_or_prove_rename(self):
        context = self.report['arabic_1985_context_not_a_rename']
        self.assertEqual(context['rows'][0]['commune_name_ar_printed'], 'أم العجول')
        self.assertEqual(context['rows'][0]['municipal_seat_ar_printed'], 'سخنة')
        self.assertEqual(context['rows'][2]['commune_name_ar_printed'], 'بني حسين')
        spec = copy.deepcopy(self.spec)
        spec['arabic_1985_context']['rows'][0]['commune_name_ar_printed'] = 'سخنة'
        self.reject(spec)
        spec = copy.deepcopy(self.spec)
        spec['arabic_1985_context']['rows'][2]['commune_name_ar_printed'] = 'بني وسين'
        self.reject(spec)

    def test_previous_unresolved_snapshot_and_markers_not_rewritten(self):
        self.assertEqual(len(self.prior['identity_proposals']), 123)
        self.assertEqual(len(self.prior['unresolved_annex_members']), 4)
        self.assertEqual(len(self.report['later_markers_not_expanded']), 3)
        self.assertTrue(all(not m['expanded'] and not m['members_printed'] for m in self.report['later_markers_not_expanded']))


if __name__ == '__main__':
    unittest.main()
