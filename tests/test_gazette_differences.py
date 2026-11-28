import csv
import hashlib
import importlib.util
import io
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gazette_analysis', ROOT / 'tools/analyze_gazette_differences.py')
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


class GazetteDifferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.files = analysis.analyze()

    def test_four_snapshots_are_bijective_and_national_total_is_constant(self):
        self.assertEqual(self.report['national_totals'], {str(y): 1541 for y in analysis.YEARS})
        for year, expected_wilayas in ((1985, 48), (1998, 48), (2021, 58), (2026, 69)):
            snapshot = self.report['snapshots'][str(year)]
            self.assertEqual(len(snapshot), expected_wilayas)
            codes = [code for w in snapshot.values() for code in w['codes']]
            self.assertEqual(len(codes), 1541)
            self.assertEqual(len(set(codes)), 1541)
            self.assertNotIn('1600', codes)
            for w, row in snapshot.items():
                self.assertEqual(row['count'], len(row['codes']))
                self.assertTrue(all(code[:2] == w for code in row['codes']))

    def test_annex_coverage_is_not_the_national_count_or_the_transfer_count(self):
        for year, sections, municipalities, raw in ((1985, 48, 1541, 1541), (1998, 4, 142, 143),
                                                   (2021, 18, 162, 162), (2026, 21, 404, 404)):
            row = self.report['annex_coverage'][str(year)]
            self.assertEqual(row['wilaya_sections'], sections)
            self.assertEqual(row['commune_rows'], municipalities)
            self.assertEqual(row['raw_listed_rows'], raw)
            self.assertEqual(row['excluded_city_entities'], int(year == 1998))

    def test_actual_code_changes_are_not_legacy_action_labels(self):
        transitions = self.report['transitions']
        for y, transfers, donors in (('1998', 24, 3), ('2021', 59, 8), ('2026', 108, 10)):
            self.assertEqual(transitions[y]['wilaya_transfers'], transfers)
            self.assertEqual(transitions[y]['actual_code_changes'], transfers)
            self.assertEqual(transitions[y]['within_wilaya_code_changes'], 0)
            self.assertEqual(transitions[y]['donor_count'], donors)
        self.assertEqual(transitions['1998']['legacy_action_labels']['recode_GGA'], 33)
        self.assertEqual(transitions['1998']['recode_GGA_with_actual_code_change'], 0)
        self.assertEqual(len(self.report['movements']), 191)
        for row in self.report['movements']:
            self.assertNotEqual(row['from_code'], row['to_code'])
            self.assertTrue(row['basis_before'])
            self.assertTrue(row['basis_after'])
            self.assertEqual(row['disclaimer'], self.report['disclaimer'])

    def test_exact_1998_movement_ranges_and_hammamet_identity(self):
        rows = [r for r in self.report['movements'] if r['year'] == 1998]
        self.assertEqual(Counter(r['from_wilaya'] for r in rows), {'09': 4, '35': 6, '42': 14})
        for donor, low, high in (('09', 1634, 1637), ('35', 1638, 1643), ('42', 1644, 1657)):
            self.assertEqual({r['to_code'] for r in rows if r['from_wilaya'] == donor},
                             {str(n) for n in range(low, high + 1)})
        rename = next(r for r in self.report['textual_name_changes'] if r['year'] == 1998 and r['from_code'] == '1624')
        self.assertEqual(rename['to_code'], '1624')
        self.assertEqual(rename['name_after'], 'Hammamet')
        transferred = next(r for r in rows if r['to_code'] == '1644')
        self.assertEqual(transferred['from_code'], '4239')

    def test_flows_and_donors_reconcile_with_before_after_code_differences(self):
        for year, t in self.report['transitions'].items():
            rows = [r for r in self.report['movements'] if r['year'] == int(year)]
            self.assertEqual(sum(f['count'] for f in t['flows']), t['wilaya_transfers'])
            for flow in t['flows']:
                matched = [r for r in rows if r['from_wilaya'] == flow['from'] and r['to_wilaya'] == flow['to']]
                self.assertEqual(len(matched), flow['count'])
                self.assertEqual(sorted(r['from_code'] for r in matched), flow['from_codes'])
                self.assertEqual(sorted(r['to_code'] for r in matched), flow['to_codes'])
            for donor in t['donors']:
                self.assertEqual(donor['before'] - donor['outgoing'], donor['after'])
                before = set(self.report['snapshots'][str(t['from_year'])][donor['wilaya']]['codes'])
                after = set(self.report['snapshots'][year][donor['wilaya']]['codes'])
                self.assertEqual(before - after, set(donor['removed_codes']))
        flow_counts = {(f['from'], f['to']): f['count'] for f in self.report['transitions']['2026']['flows']}
        self.assertEqual(flow_counts, {('03', '59'): 12, ('05', '60'): 8, ('07', '61'): 5,
                                     ('12', '62'): 4, ('13', '63'): 4, ('14', '64'): 6,
                                     ('17', '65'): 10, ('17', '66'): 8, ('26', '67'): 21,
                                     ('28', '68'): 23, ('32', '69'): 7})

    def test_lexical_differences_are_not_claimed_as_renaming_decrees(self):
        self.assertEqual(Counter(r['year'] for r in self.report['textual_name_changes']),
                         {1998: 48, 2021: 58, 2026: 152})
        self.assertTrue(all(r['classification'] == 'textual_difference_not_independent_proof_of_legal_renaming'
                            for r in self.report['textual_name_changes']))
        for old, new in (('0515', '6003'), ('2834', '6812'), ('1409', '6402')):
            self.assertTrue(any(r['from_code'] == old and r['to_code'] == new for r in self.report['movements']))

    def test_no_promotion_of_daira_or_arabic_sources(self):
        self.assertEqual(self.report['arabic_grades'], {'jo': 682, 'jo_alias': 1, 'secondary': 858})
        d = self.report['dairas']
        self.assertEqual((d['reconstructed_total'], d['jo_direct_dairas'], d['secondary_dairas']), (550, 210, 340))
        self.assertEqual(d['communes_without_jo_daira'], 1002)
        self.assertEqual({r['wilaya'] for r in d['discrepancies']}, {'30', '33', '55', '58'})
        self.assertIn('unresolved', d['requested_05_vs_recorded_30'])
        sources = {s['id']: s for s in self.report['legal_sources']}
        self.assertEqual(sources['law-26-06-transition']['pages'], [9])
        self.assertEqual(sources['decree-26-206']['pages'], [5])
        self.assertIn('25 mai 2026', sources['decree-26-206']['instrument'])
        for source in sources.values():
            if 'text_file' in source:
                pages = (ROOT / source['text_file']).read_text().split('\f')
                self.assertTrue(all(p <= len(pages) for p in source['pages']))
        text = (ROOT / sources['law-26-06-transition']['text_file']).read_text().split('\f')[8]
        self.assertIn('31  décembre  2026', text)

    def test_csvs_and_input_output_hashes_and_reproducibility(self):
        for path, expected in self.report['inputs'].items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected)
        directory = ROOT / analysis.OUTPUT
        for filename, data in self.files.items():
            self.assertEqual((directory / filename).read_bytes(), data)
        for line in self.files['SHA256SUMS'].decode().splitlines():
            expected, filename = line.split('  ')
            self.assertEqual(hashlib.sha256(self.files[filename]).hexdigest(), expected)
        self.assertEqual(analysis.analyze()[1], self.files)
        movements = list(csv.DictReader(io.StringIO(self.files['code-movements.csv'].decode())))
        self.assertEqual(len(movements), 191)
        self.assertIn('0905', {r['from_code'] for r in movements})
        self.assertTrue(all(json.loads(r['basis_after']) for r in movements))
        counts = list(csv.DictReader(io.StringIO(self.files['wilaya-counts.csv'].decode())))
        self.assertEqual(len(counts), 69)
        self.assertEqual(counts[0]['wilaya_code'], '01')
        for year in analysis.YEARS:
            self.assertEqual(sum(int(r[str(year)]) for r in counts), 1541)
        self.assertEqual(counts[58]['1985'], '0')
        self.assertEqual(counts[58]['2026'], '12')


if __name__ == '__main__':
    unittest.main()
