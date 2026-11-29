import copy
import csv
import hashlib
import importlib.util
import io
import json
import unittest

from jsonschema import Draft202012Validator
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


audit = module('audit_daira_cells')
extractor = module('extract_daira_cells')


class DairaCellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.files = audit.build()
        cls.snapshot = json.loads((ROOT / audit.SNAPSHOT).read_text())
        cls.groups = json.loads(cls.files['groups.json'])['groups']
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_text())

    def test_all_539_non_null_assignments_accounted_for_without_promotion(self):
        rows = self.report['assignments']
        self.assertEqual(len(rows), 539)
        expected = {c for c, r in self.reference['communes'].items() if r['daira'] is not None}
        self.assertEqual({r['code'] for r in rows}, expected)
        self.assertEqual(Counter(r['status'] for r in rows), {
            'candidate_matches_published': 256,
            'visually_documented_conflict_independent_review_pending': 283})
        self.assertEqual(self.report['counts']['active_wilayas'], 38)
        self.assertEqual(len(self.report['wilaya_summary']), 38)
        self.assertEqual(sum(w['assignments'] for w in self.report['wilaya_summary']), 539)
        for w in self.report['wilaya_summary']:
            self.assertEqual(sum(w['statuses'].values()), w['assignments'])
        self.assertTrue(all(r['current_grade_promoted'] is False and r['release_eligible'] is False for r in rows))
        self.assertEqual(self.report['production_readiness'], 'blocked')
        self.assertEqual(self.report['counts']['excluded_null_fields'], 1002)
        self.assertEqual(self.report['counts']['visual_packet_non_null_fields'], 539)
        self.assertEqual(self.report['counts']['non_null_fields_without_full_visual_packet'], 0)
        self.assertEqual(self.report['counts']['candidate_identity_bridges'], 6)

    def test_snapshot_geometry_tables_counts_and_continuations_are_explicit(self):
        self.assertEqual(self.snapshot['producer_version'], '1.28.2')
        self.assertEqual(self.snapshot['status'], 'unreviewed_candidate')
        self.assertFalse(self.snapshot['release_eligible'])
        self.assertEqual(len(self.snapshot['tables']), 46)
        self.assertEqual(sum(len(t['rows']) for t in self.snapshot['tables']), 220)
        self.assertEqual(self.report['counts']['active_source_rows'], 210)
        self.assertEqual(self.report['counts']['source_stage_wilaya_pairs'], 39)
        continuations = [t['id'] for t in self.snapshot['tables'] if t['heading_mode'] != 'explicit_column_heading']
        self.assertEqual(continuations, ['2026:10:3', '2026:11:3', '2026:13:3', '2026:16:3'])
        for table in self.snapshot['tables']:
            for row in table['rows']:
                x0, y0, x1, y1 = row['bbox']
                self.assertLess(x0, x1)
                self.assertLess(y0, y1)
                self.assertEqual(len(row['cell_bboxes']), 2)
                self.assertTrue(row['seat_cell'])
                self.assertTrue(row['communes_cell'])
        aricha = next(t for t in self.snapshot['tables'] if t['id'] == '2026:15:4')
        self.assertEqual(aricha['wilaya_code'], '63')

    def test_heading_selection_uses_geometry_not_pdf_text_block_order(self):
        blocks = [(50, 640, 230, 655, '63- WILAYA D’EL ARICHA\n'),
                  (50, 480, 230, 500, '62- WILAYA DE BIR EL ATER\n'),
                  (340, 650, 530, 662, '64- WILAYA DE KSAR CHELLALA\n')]
        found = extractor.heading_before(blocks, (49, 671, 283, 780), 'left', 297)
        self.assertEqual(found[1], '63')
        self.assertEqual(extractor.heading_before([], (310, 74, 544, 500), 'right', 297), None)

    def test_actual_pdf_source_is_selected_not_superseded_2021_biskra(self):
        for row in self.report['assignments']:
            if row['candidate_basis']:
                self.assertEqual(row['candidate_basis']['file'], row['published_source'])
            if row['wilaya_code'] in ('07', '61'):
                self.assertEqual(row['published_source'], 'data/raw/2026/F2026052.pdf')
                self.assertEqual(row['candidate_basis']['file'], 'data/raw/2026/F2026052.pdf')
        old = next(r for r in self.report['source_reconciliation'] if r['year'] == 2021 and r['wilaya_code'] == '07')
        self.assertEqual(old['expected_communes'], 27)
        self.assertEqual(self.report['counts']['source_rows_including_superseded'], 220)

    def test_machine_groups_agree_with_agent_visual_packets_without_calling_it_independent_review(self):
        checked = 0
        for path in audit.load_packet_paths(ROOT):
            packet = json.loads((ROOT / path).read_text())
            if packet['source']['year'] == 1991:
                continue
            for group in packet['groups']:
                for commune in group['communes']:
                    row = next(r for r in self.report['assignments'] if r['code'] == commune['code'])
                    self.assertEqual(audit.norm(row['candidate_seat']), audit.norm(group['seat_printed']))
                    self.assertEqual(row['candidate_basis']['pdf_page'], group.get('basis', packet['source'])['pdf_page'])
                    self.assertFalse(row['release_eligible'])
                    checked += 1
        self.assertEqual(checked, 539)
        self.assertEqual(sum(r['status'].startswith('visually_documented') for r in self.report['assignments']), 283)

    def test_unresolved_identities_are_not_fuzzy_matched_or_filled_by_elimination(self):
        unresolved = {r['code'] for r in self.report['assignments'] if r['status'] == 'unresolved_identity'}
        self.assertEqual(unresolved, set())
        old = next(r for r in self.report['source_reconciliation'] if r['year'] == 2021 and r['wilaya_code'] == '07')
        self.assertEqual(old['missing_final_codes'], ['6105'])
        self.assertEqual(old['unresolved'][0]['name_printed'], 'Djemourah')
        for r in self.report['assignments']:
            if r['status'] == 'unresolved_identity':
                self.assertIsNone(r['candidate_seat'])
                self.assertIsNone(r['binding_method'])
        index = {'tamtert': {'5210': {'final_code': '5210'}}}
        self.assertIsNone(audit.split_members('Tamter', index)[0]['binding'])
        ambiguous = {'name': {'0101': {'final_code': '0101'}, '0102': {'final_code': '0102'}}}
        result = audit.split_members('Name', ambiguous)
        self.assertEqual(result[0]['binding_status'], 'ambiguous_identity')
        self.assertIsNone(result[0]['binding'])

    def test_parallel_identity_bridges_require_exact_arabic_and_explicit_printed_code(self):
        review = json.loads((ROOT / audit.IDENTITIES).read_text())
        schema = json.loads((ROOT / 'schemas/daira-identity-review.schema.json').read_text())
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(review)
        bridges = audit.validate_identity_review(review, self.reference, self.snapshot)
        expected = {'1105', '5210', '5303', '5509', '5602', '1727'}
        self.assertEqual({r['code'] for r in bridges}, expected)
        self.assertEqual({r['code'] for r in review['records']}, expected | {'5303'})
        for row in self.report['assignments']:
            if row['code'] in expected:
                self.assertEqual(row['binding_method'], 'agent_parallel_gazette_identity_bridge_independent_review_pending')
                self.assertEqual(row['binding_basis'][0]['file'], audit.IDENTITIES)
                self.assertFalse(row['release_eligible'])
                self.assertFalse(row['current_grade_promoted'])
        # A manual assertion is not allowed to erase the singular/plural difference.
        invalid = copy.deepcopy(review)
        next(r for r in invalid['records'] if r['code'] == '5303')['status'] = 'matched_parallel_arabic'
        with self.assertRaisesRegex(ValueError, 'exact Arabic equality'):
            audit.validate_identity_review(invalid, self.reference, self.snapshot)
        for mutate in (
            lambda p: p['records'][0].update(code='1106'),
            lambda p: p['records'][0].update(daira_member_fr='Ideles'),
            lambda p: p['records'][0]['sources']['index_fr'].update(pdf_page=16),
            lambda p: p['records'][0]['sources']['index_ar'].update(locator='commune:1106'),
            lambda p: p['records'][0]['sources']['index_fr'].update(locator='commune:1106'),
            lambda p: p.update(release_eligible=True),
            lambda p: p.update(independent_review_pending=False),
        ):
            invalid = copy.deepcopy(review)
            mutate(invalid)
            with self.assertRaises(ValueError):
                audit.validate_identity_review(invalid, self.reference, self.snapshot)
        tamter = next(r for r in self.report['assignments'] if r['code'] == '5210')
        self.assertEqual(tamter['candidate_seat'], 'Beni Abbès')
        self.assertEqual(tamter['published_seat'], 'Kerzaz')
        # A full Beni Abbes cell packet now separately documents the grouping too.
        self.assertEqual(tamter['status'], 'visually_documented_conflict_independent_review_pending')

    def test_5303_historical_bridge_needs_literal_old_names_and_printed_old_code(self):
        review = json.loads((ROOT / audit.IDENTITIES).read_text())
        item = next(r for r in review['records'] if r['code'] == '5303')
        self.assertNotEqual(item['daira_member_ar'], item['index_name_ar'])
        self.assertEqual(item['daira_member_ar'], item['historical_index']['index_name_ar'])
        self.assertEqual(item['historical_index']['source_code'], '1110')
        self.assertEqual(item['historical_index']['index_name_fr'], item['index_name_fr'])
        witnesses = audit.identity_sources(item)
        self.assertEqual(len(witnesses), 6)
        self.assertEqual(witnesses['historical_index_ar']['pdf_page'], 19)
        self.assertEqual(witnesses['historical_index_ar']['printed_page'], 1619)
        self.assertEqual(witnesses['historical_index_fr']['pdf_page'], 13)
        self.assertEqual(witnesses['historical_index_fr']['printed_page'], 1057)
        row = next(r for r in self.report['assignments'] if r['code'] == '5303')
        self.assertEqual((row['published_seat'], row['candidate_seat']), ('In Ghar', 'In Salah'))
        self.assertEqual(row['status'], 'visually_documented_conflict_independent_review_pending')
        self.assertEqual(len(row['binding_basis']), 7)
        for mutate in (
            lambda r: r.pop('historical_index'),
            lambda r: r['historical_index'].update(source_code='1108'),
            lambda r: r['historical_index'].update(year=2021),
            lambda r: r['historical_index'].update(index_name_ar='فقارة الزاوية'),
            lambda r: r['historical_index'].update(index_name_fr='Fouggaret Ezzaouia'),
            lambda r: r['historical_index']['sources']['index_fr'].update(locator='commune:5303'),
        ):
            invalid = copy.deepcopy(review)
            mutate(next(r for r in invalid['records'] if r['code'] == '5303'))
            with self.assertRaises(ValueError):
                audit.validate_identity_review(invalid, self.reference, self.snapshot)

    def test_visual_packets_do_not_self_seed_the_six_explicit_identity_bridges(self):
        packets = [(p, json.loads((ROOT / p).read_text())) for p in audit.load_packet_paths(ROOT)]
        indexes, _ = audit.name_indexes(self.reference, {}, packets)
        # Full visual packets carry provenance, but cannot make their own alias proof.
        for year, wilaya, name in [(2021, '53', 'Fouggaret Ezzaouia'), (2021, '52', 'Tamter'),
                                   (2026, '17', 'Béni Yaagoub')]:
            self.assertNotIn(audit.norm(name), indexes[year, wilaya])
        bridges = audit.validate_identity_review(json.loads((ROOT / audit.IDENTITIES).read_text()),
                                                self.reference, self.snapshot)
        audit.add_identity_bridges(indexes, bridges)
        self.assertIn(audit.norm('Fouggaret Ezzaouia'), indexes[2021, '53'])

    def test_bullet_boundaries_wrapped_lines_and_ambiguous_segmentation(self):
        def one(code):
            return {code: {'final_code': code}}
        index = {'ouledahmedtimmi': one('0121'), 'bouda': one('0122')}
        rows = audit.split_members('- Ouled Ahmed\nTimmi\n- Bouda', index)
        self.assertEqual([r['binding']['final_code'] for r in rows], ['0121', '0122'])
        rows = audit.split_members('Ouled Ahmed\nTimmi\nBouda', index)
        self.assertEqual([r['binding']['final_code'] for r in rows], ['0121', '0122'])
        rows = audit.split_members('Heading\n- Bouda', index)
        self.assertEqual(rows[0]['binding_status'], 'unresolved_bullet_prefix')
        rows = audit.split_members('Alpha\nBeta', {'alpha': one('0001'), 'alphabeta': one('0002')})
        self.assertEqual(rows[0]['binding_status'], 'ambiguous_line_segmentation')
        self.assertIsNone(rows[0]['binding'])

    def test_secondary_alias_methods_remain_explicit_candidate_bridges(self):
        bridged = [r for r in self.report['assignments'] if r['binding_method'] == 'documented_secondary_alias_bridge']
        # The present snapshot may need no such bridge; exercise the fallback
        # explicitly rather than requiring real data to use a weaker source.
        indexes, _ = audit.name_indexes({'communes': {'0101': self.reference['communes']['0101']}},
                                         {'0101': {'alias_fr': 'Synthetic secondary alias', 'evidence': 'test fixture only'}}, [])
        result = audit.split_members('Synthetic secondary alias', indexes[2026, '01'])
        self.assertEqual(result[0]['binding']['method'], 'documented_secondary_alias_bridge')
        self.assertEqual(result[0]['binding']['basis'][0]['file'], 'validation/alias_152.json')
        for row in bridged:
            self.assertEqual(row['binding_basis'][0]['file'], 'validation/alias_152.json')
            self.assertFalse(row['current_grade_promoted'])
            self.assertFalse(row['release_eligible'])
        for group in self.groups:
            self.assertFalse(group['release_eligible'])

    def test_output_and_input_hashes_and_determinism(self):
        self.assertEqual(audit.build()[1], self.files)
        for path, expected in self.report['inputs'].items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected)
        for path, expected in self.snapshot['inputs'].items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected)
        for name, data in self.files.items():
            self.assertEqual((ROOT / audit.DEST / name).read_bytes(), data)
        for line in self.files['SHA256SUMS'].decode().splitlines():
            expected, name = line.split('  ')
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(), expected)
        rows = list(csv.DictReader(io.StringIO(self.files['assignments.csv'].decode())))
        self.assertEqual(len(rows), 539)
        self.assertTrue(all(r['disclaimer'] == self.reference['disclaimer'] for r in rows))
        self.assertIn('0101', {r['code'] for r in rows})
        self.assertEqual(hashlib.sha256((ROOT / 'releases/2026.1/reference.json').read_bytes()).hexdigest(),
                         self.report['reference_sha256'])


if __name__ == '__main__':
    unittest.main()
