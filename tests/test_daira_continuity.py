import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('continuity', ROOT / 'tools/scan_daira_continuity.py')
continuity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(continuity)


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.inventory = json.loads((ROOT / continuity.INVENTORY).read_text())

    def test_reference_search_dash_and_spacing(self):
        self.assertEqual(len(continuity.page_hits('91-306; 91 – 306; 91\n− 306')), 3)
        self.assertEqual(continuity.page_hits('91-307; 18-302'), [])

    def test_inventory_sources_and_evidence_exist(self):
        continuity.validate_observations(self.inventory)

    def test_completeness_or_acceptance_cannot_be_claimed(self):
        for field, value in [('chain_complete', True), ('release_eligible', True),
                             ('independent_review_pending', False)]:
            data = copy.deepcopy(self.inventory)
            data[field] = value
            with self.assertRaises(ValueError):
                continuity.validate_observations(data)

    def test_unchanged_marker_does_not_enumerate_members(self):
        data = copy.deepcopy(self.inventory)
        marker = next(r for r in data['observations'][0]['annex_rows'] if r['kind'] == 'unchanged_marker')
        marker['members_printed'] = ['invented member']
        with self.assertRaises(ValueError):
            continuity.validate_observations(data)

    def test_oran_2018_is_not_the_1991_assignment(self):
        old = json.loads((ROOT / 'extraction/reviewed_dairas/oran_1991_fr.json').read_text())
        old_group = next(g for g in old['groups'] if any(c['code'] == '3123' for c in g['communes']))
        self.assertEqual(old_group['seat_printed'], 'BOUTLETIS')
        rows = self.inventory['observations'][0]['annex_rows']
        self.assertIn('Misserghin', next(r for r in rows if r['seat_printed'] == 'Es Senia')['members_printed'])
        self.assertNotIn('Misserghin', next(r for r in rows if r['seat_printed'] == 'Boutlelis')['members_printed'])

    def test_preamble_reference_not_classified_as_amendment(self):
        item = next(i for i in self.inventory['observations'] if i['instrument'] == '15-141')
        self.assertEqual(item['classification'], 'preamble_reference_only_on_reviewed_page')
        self.assertEqual(item['annex_rows'], [])

    def test_report_enumerates_exact_local_corpus_without_acceptance(self):
        report = json.loads((ROOT / continuity.OUTPUT).read_text())
        paths = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'data/raw').rglob('*.pdf'))
        self.assertEqual([c['file'] for c in report['corpus']], paths)
        self.assertEqual(report['summary']['pdf_paths'], len(paths))
        self.assertFalse(report['chain_complete'])
        self.assertFalse(report['release_eligible'])
        self.assertTrue(report['independent_review_pending'])
        self.assertFalse(report['method']['ocr'])
        self.assertTrue(any(c['empty_text_pages'] for c in report['corpus']))


if __name__ == '__main__':
    unittest.main()
