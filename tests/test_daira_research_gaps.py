import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('research_gaps', ROOT / 'tools/build_daira_research_gaps.py')
gaps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gaps)


class ResearchGapTests(unittest.TestCase):
    def setUp(self):
        self.research = json.loads((ROOT / gaps.RESEARCH).read_text())

    def test_filename_hints_group_editions_and_mirrors(self):
        self.assertEqual(gaps.issue_hint('data/raw/2026/A2026052.pdf'), (2026, 52))
        self.assertEqual(gaps.issue_hint('data/raw/2026/F2026052.pdf'), (2026, 52))
        self.assertEqual(gaps.issue_hint('1991-09-04_JO041_decret_91-306_dairas.pdf'), (1991, 41))
        self.assertEqual(gaps.issue_hint('jo72_2018_douane.pdf'), (2018, 72))
        self.assertIsNone(gaps.issue_hint('gazettes51_1998.pdf'))
        self.assertIsNone(gaps.issue_hint('ons_armature_urbaine_2008.pdf'))

    def test_research_sources_valid(self):
        gaps.validate_research(self.research)

    def test_secondary_cannot_be_promoted(self):
        for key, value in [('evidence_grade', 'jo'), ('primary_verified_by_this_search', True)]:
            data = copy.deepcopy(self.research)
            data['secondary_discovery']['results'][0][key] = value
            with self.assertRaises(ValueError):
                gaps.validate_research(data)

    def test_independent_review_and_gap_closure_stay_pending(self):
        for key, value in [('chain_complete', True), ('release_eligible', True),
                           ('independent_review_pending', False)]:
            data = copy.deepcopy(self.research)
            data[key] = value
            with self.assertRaises(ValueError):
                gaps.validate_research(data)
        data = copy.deepcopy(self.research)
        data['open_tasks'][0]['status'] = 'closed'
        with self.assertRaises(ValueError):
            gaps.validate_research(data)

    def test_secondary_search_uses_pinned_revision(self):
        data = copy.deepcopy(self.research)
        data['secondary_discovery']['results'][0]['url'] = 'https://github.com/lexifina/algeria-law/blob/main/README.md'
        with self.assertRaises(ValueError):
            gaps.validate_research(data)

    def test_source_digest_mismatch_rejected(self):
        data = copy.deepcopy(self.research)
        data['local_visual_screening'][0]['source_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            gaps.validate_research(data)

    def test_output_reproducible_and_all_years_remain_open(self):
        report, files = gaps.build()
        self.assertEqual([y['year'] for y in report['years']], list(range(1991, 2027)))
        self.assertTrue(all(y['catalogue_complete'] is False for y in report['years']))
        self.assertEqual(report['summary']['years_certified_complete'], 0)
        self.assertEqual(report['summary']['local_pdf_paths'],
                         report['summary']['in_period_identified_pdf_paths'] +
                         report['summary']['unassigned_pdf_paths'] + report['summary']['outside_period_pdf_paths'])
        y2018 = next(y for y in report['years'] if y['year'] == 2018)
        self.assertEqual(y2018['distinct_issue_hints'], 1)
        self.assertEqual(y2018['pdf_paths'], 2)
        for name, content in files.items():
            self.assertEqual((ROOT / gaps.DEST / name).read_bytes(), content)

    def test_related_algiers_instrument_not_annex_amendment(self):
        witness = self.research['local_visual_screening'][-1]
        self.assertEqual(witness['classification'], 'related_administrative_district_instrument')
        self.assertEqual(witness['pages'][-1]['pdf_page'], 5)
        self.assertEqual(witness['pages'][-1]['printed_page'], 5)
        self.assertTrue(self.research['secondary_discovery']['additional_review']['primary_review_pending'])


if __name__ == '__main__':
    unittest.main()
