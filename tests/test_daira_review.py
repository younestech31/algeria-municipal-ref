import copy
import csv
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


review = module('validate_daira_reviews')
parser = module('parse_dairas_decrees')
readiness = module('check_release_readiness')


class DairaReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.advisory, cls.files = review.build()
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_text())
        cls.legacy = json.loads((ROOT / 'extraction/reference_state_v3.json').read_text())
        cls.packets = [json.loads((ROOT / p).read_text()) for p in review.PACKETS]
        cls.bridges = review.validate_identity_review(json.loads((ROOT / review.IDENTITIES).read_text()),
                           cls.reference, json.loads((ROOT / 'extraction/candidates/daira_cells_v1.json').read_text()))

    def test_packet_schema_and_complete_unique_membership(self):
        schema = json.loads((ROOT / 'schemas/daira-review.schema.json').read_text())
        Draft202012Validator.check_schema(schema)
        for packet in self.packets:
            Draft202012Validator(schema).validate(packet)
            rows = review.validate_packet(packet, self.reference, self.legacy, self.bridges)
            expected = sum(r['wilaya_code']['value'] == packet['wilaya_code'] for r in self.reference['communes'].values())
            self.assertEqual(len(rows), expected)
            self.assertEqual(len({r['code'] for r in rows}), expected)
            self.assertTrue(all(r['current_assignment_grade'] is None for r in rows))
            self.assertTrue(packet['independent_review_pending'])
            self.assertEqual(packet['continuity_status'], 'pending_later_amendment_search')

    def test_confirmed_conflicts_are_explicit_not_silently_fixed(self):
        issue = self.advisory['issues'][0]
        expected = {'0102', '0106', '0113', '0114', '0118', '0119', '0121', '0122', '0126',
                    '0303', '0305', '0308', '0309', '0318', '0323'}
        self.assertTrue(expected <= set(issue['confirmed_codes']))
        self.assertEqual(len(set(issue['confirmed_codes'])), 283)
        self.assertEqual(issue['confirmed_count'], 283)
        self.assertEqual(sum(issue['confirmed_by_packet'].values()), 283)
        for packet_id, count in {'adrar_2021_fr': 9, 'laghouat_2026_fr': 6, 'batna_2026_fr': 33,
                                  'medea_2026_fr': 28, 'tlemcen_2026_fr': 27, 'tiaret_2026_fr': 22,
                                  'msila_2026_fr': 16, 'biskra_2026_fr': 15, 'tebessa_2026_fr': 13,
                                  'ksar_el_boukhari_2026_fr': 13, 'bou_saada_2026_fr': 12,
                                  'in_salah_2021_fr': 1}.items():
            self.assertEqual(issue['confirmed_by_packet'][packet_id], count)
        self.assertEqual(self.reference['communes']['0122']['daira']['value'], 'Fenoghil')
        row = next(r for r in self.report['comparisons'] if r['code'] == '0122')
        self.assertEqual(row['reviewed_seat'], 'Adrar')
        self.assertEqual(row['pdf_page'], 8)
        self.assertEqual(row['outcome'], 'assignment_conflict')
        self.assertEqual(self.advisory['affected_fields'], ['daira'])
        self.assertEqual(self.advisory['production_readiness'], 'blocked')
        self.assertEqual(self.report['current_grade_promotions'], 0)

    def test_tlemcen_continuation_uses_group_page_not_packet_first_page(self):
        rows = [r for r in self.report['comparisons'] if r['packet_id'] == 'tlemcen_2026_fr']
        self.assertEqual(len(rows), 49)
        self.assertEqual({r['pdf_page'] for r in rows}, {11, 12})
        remchi = next(r for r in rows if r['code'] == '1304')
        self.assertEqual(remchi['reviewed_seat'], 'Remchi')
        self.assertEqual(remchi['pdf_page'], 12)
        self.assertEqual(remchi['printed_page'], 12)
        self.assertEqual(remchi['source_locator'], 'table:2026:12:1/row:1')
        self.assertTrue(remchi['evidence_image'].endswith('p12.png'))
        # Singleton Sebdou must not acquire its neighbour's trailing members.
        packet = next(p for p in self.packets if p['wilaya_code'] == '13')
        group = next(g for g in packet['groups'] if g['seat_printed'] == 'Sebdou')
        self.assertEqual([c['code'] for c in group['communes']], ['1335'])
        invalid = copy.deepcopy(packet)
        invalid['groups'][5]['basis']['evidence_image'] = 'evidence/dairas/unknown.png'
        with self.assertRaisesRegex(ValueError, 'evidence image'):
            review.validate_packet(invalid, self.reference, self.legacy, self.bridges)

    def test_new_crosswalks_use_explicit_official_name_history_not_legacy_daira(self):
        for packet in self.packets:
            if packet['wilaya_code'] not in ('05', '26', '13', '14', '28', '07'):
                continue
            for group in packet['groups']:
                self.assertIn('basis', group)
                for commune in group['communes']:
                    self.assertEqual(commune['identity_basis']['final_code'], commune['code'])
            invalid = copy.deepcopy(packet)
            invalid['groups'][0]['communes'][0]['identity_basis']['basis'][0]['locator'] = 'fabricated'
            with self.assertRaisesRegex(ValueError, 'Identity basis'):
                review.validate_packet(invalid, self.reference, self.legacy, self.bridges)
        packet = next(p for p in self.packets if p['wilaya_code'] == '26')
        azizia = next(c for g in packet['groups'] for c in g['communes'] if c['code'] == '2636')
        self.assertEqual(azizia['name_printed'], 'El Azizia')
        self.assertEqual(azizia['identity_basis']['method'], 'earlier_stage_name_normalized')
        self.assertEqual(azizia['identity_basis']['basis'][0]['file'], 'data/raw/1985/F1985044.pdf')
        self.assertEqual(azizia['identity_basis']['basis'][0]['locator'], 'commune:2636')

    def test_tiaret_msila_biskra_use_real_cells_and_the_2026_scope(self):
        expected = {'14': (12, 36, 22, 12), '28': (7, 24, 16, 14), '07': (7, 22, 15, 11)}
        for wilaya, (groups, members, conflicts, page) in expected.items():
            packet = next(p for p in self.packets if p['wilaya_code'] == wilaya)
            self.assertEqual(len(packet['groups']), groups)
            rows = [r for r in self.report['comparisons'] if r['packet_id'] == packet['packet_id']]
            self.assertEqual(len(rows), members)
            self.assertEqual(sum(r['outcome'] == 'assignment_conflict' for r in rows), conflicts)
            self.assertEqual({r['pdf_page'] for r in rows}, {page})
            self.assertTrue(all(r['source_file'] == 'data/raw/2026/F2026052.pdf' for r in rows))
        biskra = next(p for p in self.packets if p['wilaya_code'] == '07')
        first = biskra['groups'][0]
        self.assertEqual(first['seat_printed'], 'Biskra')
        self.assertEqual([c['code'] for c in first['communes']], ['0701', '0732'])
        self.assertEqual([c['name_printed'] for c in first['communes']], ['Biskra', 'El Hadjeb'])
        self.assertEqual([c['code'] for c in biskra['groups'][-1]['communes']], ['0712'])
        msila = next(p for p in self.packets if p['wilaya_code'] == '28')
        self.assertEqual([c['code'] for c in msila['groups'][0]['communes']], ['2801'])
        tiaret = next(p for p in self.packets if p['wilaya_code'] == '14')
        self.assertEqual(tiaret['groups'][0]['basis']['locator'], 'table:2026:12:2/row:1')
        self.assertEqual([c['code'] for c in tiaret['groups'][0]['communes']], ['1401'])

    def test_all_non_null_fields_have_packets_without_clearing_independent_review(self):
        self.assertEqual(len(self.packets), 39)
        self.assertEqual(sum(len(p['groups']) for p in self.packets), 219)
        current = {c for c, r in self.reference['communes'].items() if r['daira'] is not None}
        compared = [r['code'] for r in self.report['comparisons'] if r['published_seat'] is not None]
        self.assertEqual(len(compared), 539)
        self.assertEqual(set(compared), current)
        self.assertTrue(all(p['independent_review_pending'] for p in self.packets))
        for packet_id, expected in {
            'tebessa_2026_fr': (10, 24), 'ksar_el_boukhari_2026_fr': (6, 21),
            'bou_saada_2026_fr': (8, 23), 'el_oued_2021_fr': (10, 22),
        }.items():
            p = next(p for p in self.packets if p['packet_id'] == packet_id)
            self.assertEqual((len(p['groups']), sum(len(g['communes']) for g in p['groups'])), expected)
        oued = [r for r in self.report['comparisons'] if r['packet_id'] == 'el_oued_2021_fr']
        self.assertEqual({r['pdf_page'] for r in oued}, {9, 10})
        self.assertEqual(next(r for r in oued if r['code'] == '3913')['pdf_page'], 10)
        tamanrasset = next(p for p in self.packets if p['wilaya_code'] == '11')
        self.assertEqual(tamanrasset['groups'][-1]['seat_printed'], 'Silet Abalessa')
        self.assertEqual([c['code'] for c in tamanrasset['groups'][-1]['communes']], ['1102'])
        self.assertTrue(any('combined' in note for note in tamanrasset['notes']))

    def test_packet_identity_bridge_cannot_self_certify_or_move_to_another_cell(self):
        packet = next(p for p in self.packets if p['wilaya_code'] == '53')
        with self.assertRaisesRegex(ValueError, 'separately validated'):
            review.validate_packet(packet, self.reference, self.legacy)
        for mutate in (
            lambda p: p['groups'][0].update(seat_printed='Invented seat'),
            lambda p: p['groups'][0]['basis'].update(locator='table:2021:10:7/row:2'),
            lambda p: p['groups'][0]['communes'][1]['identity_basis']['basis'][0].update(locator='fabricated'),
        ):
            invalid = copy.deepcopy(packet)
            mutate(invalid)
            with self.assertRaises(ValueError):
                review.validate_packet(invalid, self.reference, self.legacy, self.bridges)

    def test_registry_rejects_duplicate_and_path_traversal_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'extraction').mkdir()
            path = root / review.PACKET_REGISTRY
            for paths in ([review.PACKETS[0]] * 2, ['../untrusted.json'], []):
                path.write_text(json.dumps({'schema_version': '1.0', 'packets': paths}))
                with self.assertRaises(ValueError):
                    review.load_packet_paths(root)

    def test_registry_build_rejects_missing_coverage_and_duplicate_source_wilaya(self):
        with patch.object(review, 'load_packet_paths', return_value=review.PACKETS[:-1]):
            with self.assertRaisesRegex(ValueError, 'cover all non-null'):
                review.build()
        with patch.object(review, 'load_packet_paths', return_value=review.PACKETS + (review.PACKETS[0],)):
            with self.assertRaisesRegex(ValueError, 'Duplicate packet identity'):
                review.build()

    def test_oran_is_historical_only_even_when_memberships_agree(self):
        summary = next(p for p in self.report['packets'] if p['wilaya_code'] == '31')
        self.assertEqual((summary['dairas'], summary['communes']), (9, 26))
        self.assertEqual(summary['historical_membership_sets_matching_legacy'], 26)
        self.assertEqual(summary['assignment_conflicts'], 0)
        packet = next(p for p in self.packets if p['wilaya_code'] == '31')
        self.assertEqual((packet['source']['pdf_page'], packet['source']['printed_page']), (21, 1311))
        group = packet['groups'][3]
        self.assertEqual(group['seat_printed'], 'BOUTLETIS')
        self.assertEqual(group['communes'][0]['name_printed'], 'Boutlelis')
        for code, commune in self.reference['communes'].items():
            if code.startswith('31'):
                self.assertIsNone(commune['daira'])

    def test_seat_anchor_regression_preserves_actual_group_boundaries_not_only_counts(self):
        section = {'seats': ['A', 'B', 'C'], 'communes': ['A', 'Child A', 'B', 'Child B', 'C']}
        original = copy.deepcopy(section)
        groups, errors = parser.seat_match(section)
        self.assertFalse(errors)
        self.assertEqual([g['communes'] for g in groups], [['A', 'Child A'], ['B', 'Child B'], ['C']])
        self.assertEqual(section, original)
        # The formerly shifted result has the same total and unique coverage.
        wrong = [['A'], ['Child A', 'B'], ['Child B', 'C']]
        self.assertEqual(sum(map(len, wrong)), sum(len(g['communes']) for g in groups))
        self.assertEqual({c for g in wrong for c in g}, set(section['communes']))
        self.assertNotEqual(wrong, [g['communes'] for g in groups])

    def test_adrar_parser_candidate_matches_visually_read_cells(self):
        packet = next(p for p in self.packets if p['wilaya_code'] == '01')
        section = {'seats': [g['seat_printed'] for g in packet['groups']],
                   'communes': [c['name_printed'] for g in packet['groups'] for c in g['communes']]}
        groups, errors = parser.seat_match(section)
        self.assertEqual(errors, [])
        self.assertEqual(len(groups), 6)
        for candidate, expected in zip(groups, packet['groups']):
            self.assertEqual(candidate['communes'], [c['name_printed'] for c in expected['communes']])

    def test_anchor_parser_rejects_missing_ambiguous_and_uncovered_rows(self):
        sections = [
            {'seats': ['Missing'], 'communes': ['A', 'B']},
            {'seats': ['A'], 'communes': ['A', 'B', 'A']},
            {'seats': ['A'], 'communes': ['Unassigned', 'A']},
            {'seats': ['A', 'Missing', 'B'], 'communes': ['A', 'Child', 'B']},
        ]
        for section in sections:
            with self.subTest(section=section):
                groups, errors = parser.seat_match(section)
                self.assertEqual(groups, [])
                self.assertTrue(errors)
        # The actual historical Boutletis/Boutlelis difference must not be guessed.
        groups, errors = parser.seat_match({'seats': ['BOUTLETIS'], 'communes': ['Boutlelis', 'Aïn El Karma', 'Misserghin']})
        self.assertEqual(groups, [])
        self.assertTrue(errors)

    def test_review_rejects_duplicate_foreign_codes_and_unsupported_promotion(self):
        packet = self.packets[0]
        for mutate in (
            lambda p: p['groups'][0]['communes'].append(copy.deepcopy(p['groups'][0]['communes'][0])),
            lambda p: p['groups'][0]['communes'][0].update(code='3101'),
            lambda p: p.update(current_assignment_grade='jo'),
            lambda p: p.update(independent_review_pending=False),
        ):
            invalid = copy.deepcopy(packet)
            mutate(invalid)
            with self.assertRaises(ValueError):
                review.validate_packet(invalid, self.reference, self.legacy, self.bridges)

    def test_readiness_gate_blocks_production_but_ci_can_assert_the_block(self):
        result = readiness.assess()
        self.assertEqual(result['production_readiness'], 'blocked')
        command = [sys.executable, str(ROOT / 'tools/check_release_readiness.py')]
        production = subprocess.run(command, capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(production.returncode, 2)
        self.assertEqual(json.loads(production.stdout)['issues'][0]['confirmed_count'], 283)
        ci = subprocess.run(command + ['--expect-blocked'], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(ci.returncode, 0)
        self.assertEqual(json.loads(ci.stdout)['production_readiness'], 'blocked')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / 'releases/2026.1'
            release.mkdir(parents=True)
            (release / 'reference.json').write_text('{}')
            (release / 'manifest.json').write_text(json.dumps({'reference_sha256': self.advisory['reference_sha256']}))
            (root / 'release-status.json').write_text(json.dumps(self.advisory))
            with self.assertRaisesRegex(ValueError, 'checksum'):
                readiness.assess(root)

    def test_candidate_cli_requires_explicit_separate_output_and_preserves_sources(self):
        command = [sys.executable, str(ROOT / 'tools/parse_dairas_decrees.py')]
        missing = subprocess.run(command, capture_output=True, cwd=ROOT)
        self.assertEqual(missing.returncode, 2)
        forbidden = subprocess.run(command + ['--output-dir', str(ROOT / 'extraction')], capture_output=True, cwd=ROOT)
        self.assertEqual(forbidden.returncode, 2)
        forbidden = subprocess.run(command + ['--output-dir', str(ROOT / 'releases/2026.1')], capture_output=True, cwd=ROOT)
        self.assertEqual(forbidden.returncode, 2)
        paths = [ROOT / f'extraction/dairas_{year}.json' for year in (2021, 2025, 2026)]
        before = {p: p.read_bytes() for p in paths}
        with tempfile.TemporaryDirectory() as tmp:
            candidate = subprocess.run(command + ['--output-dir', tmp], capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(candidate.returncode, 0, candidate.stderr)
            for path in Path(tmp).glob('*.json'):
                doc = json.loads(path.read_text())
                self.assertEqual(doc['meta']['status'], 'unreviewed_candidate')
                self.assertFalse(doc['meta']['release_eligible'])
            partial = json.loads((Path(tmp) / 'dairas_2025.json').read_text())
            self.assertTrue(partial['wilayas']['13']['problems'])
            repeated = subprocess.run(command + ['--output-dir', tmp], capture_output=True, cwd=ROOT)
            self.assertNotEqual(repeated.returncode, 0)
        self.assertEqual(before, {p: p.read_bytes() for p in paths})

    def test_checksums_reproduction_and_csv_are_bound_to_immutable_reference(self):
        for path, expected in self.report['inputs'].items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected)
        self.assertEqual(review.build(), (self.report, self.advisory, self.files))
        self.assertEqual((ROOT / 'release-status.json').read_bytes(), review.encode(self.advisory))
        for name, data in self.files.items():
            self.assertEqual((ROOT / review.DEST / name).read_bytes(), data)
        for line in self.files['SHA256SUMS'].decode().splitlines():
            expected, name = line.split('  ')
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(), expected)
        rows = list(csv.DictReader(io.StringIO(self.files['comparisons.csv'].decode())))
        self.assertEqual(len(rows), 565)
        self.assertTrue(all(r['disclaimer'] == self.reference['disclaimer'] for r in rows))
        self.assertEqual(hashlib.sha256((ROOT / 'releases/2026.1/reference.json').read_bytes()).hexdigest(),
                         self.report['reference_sha256'])


if __name__ == '__main__':
    unittest.main()
