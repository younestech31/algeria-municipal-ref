import copy
import csv
import importlib.util
import io
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_worklist', ROOT / 'tools/build_daira_review_worklist.py')
worklist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worklist)


class ReviewWorklistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue, cls.files = worklist.build()
        cls.reference = json.loads((ROOT / worklist.REFERENCE).read_bytes())

    def test_schema_and_generated_bytes(self):
        schema = json.loads((ROOT / 'schemas/daira-review-worklist.schema.json').read_bytes())
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(self.queue)
        for name, data in self.files.items():
            self.assertEqual((ROOT / worklist.DEST / name).read_bytes(), data)

    def test_exact_scope_counts_without_null_promotions(self):
        self.assertEqual(self.queue['summary'], {'active_tasks': 539,
            'historical_tasks_outside_acceptance': 26, 'source_cells': 219, 'packets': 39,
            'active_agent_conflicts': 283, 'tasks_reviewed': 0, 'reviewers_attributed': 0})
        worklist.validate_template(self.queue, self.reference)
        self.assertFalse(self.queue['independent_review_completed'])
        self.assertFalse(self.queue['release_eligible'])

    def test_csv_templates_are_blank_and_separate(self):
        for filename, expected in [('active-539.blank.csv', 539), ('historical-oran-26.blank.csv', 26)]:
            rows = list(csv.DictReader(io.StringIO(self.files[filename].decode())))
            self.assertEqual(len(rows), expected)
            for row in rows:
                self.assertEqual(len(row['code']), 4)
                self.assertEqual(row['queue_id'], self.queue['queue_id'])
                self.assertEqual({k: row[k] for k in worklist.EMPTY_REVIEW}, worklist.EMPTY_REVIEW)

    def test_task_sources_use_group_page_not_packet_first_page(self):
        for task in self.queue['tasks']:
            packet = json.loads((ROOT / self.queue['packets'][task['packet_id']]['file']).read_bytes())
            group = next(g for g in packet['groups'] if any(c['code'] == task['code'] for c in g['communes']))
            basis = group.get('basis', packet['source'])
            cell = self.queue['cells'][task['cell_id']]
            self.assertEqual(cell['pdf_page'], basis['pdf_page'])
            self.assertEqual(cell['source_locator'], basis['locator'])
            self.assertEqual(cell['evidence_image'], basis['evidence_image'])

    def test_identity_bridges_and_earlier_name_context_preserved(self):
        task = next(t for t in self.queue['tasks'] if t['code'] == '5303')
        bridge = task['identity_context']['parallel_bridge_record']
        self.assertIn('historical_index', bridge)
        self.assertIn('data/raw/1985/A1985044.pdf', task['evidence_paths'])
        self.assertIn('data/raw/1985/F1985044.pdf', task['evidence_paths'])
        task = next(t for t in self.queue['tasks'] if t['code'] == '2636')
        self.assertEqual(task['identity_context']['agent_identity_basis']['method'], 'earlier_stage_name_normalized')

    def test_every_task_evidence_digest_is_actual(self):
        for path, digest in self.queue['evidence_sha256'].items():
            self.assertEqual(worklist.sha((ROOT / path).read_bytes()), digest)
        self.assertTrue(all(t['evidence_paths'] for t in self.queue['tasks']))

    def test_code_free_2018_history_is_context_not_extra_tasks(self):
        self.assertIn('extraction/constantine-illizi-1991-observations.json', self.queue['legal_context_paths'])
        self.assertIn('evidence/dairas/continuity/F1991041-p17.png', self.queue['evidence_sha256'])
        self.assertEqual(len(self.queue['tasks']), 565)
        self.assertEqual(self.queue['summary']['historical_tasks_outside_acceptance'], 26)

    def test_tlemcen_timeline_context_does_not_duplicate_active_tasks(self):
        self.assertIn('extraction/tlemcen-1991-2025-2026-observations.json', self.queue['legal_context_paths'])
        self.assertIn('evidence/dairas/continuity/F1985044-p14.png', self.queue['evidence_sha256'])
        for code in ('1335', '6301', '6302'):
            self.assertEqual(sum(t['code'] == code for t in self.queue['tasks']), 1)
        self.assertEqual(self.queue['summary']['active_agent_conflicts'], 283)

    def test_no_generated_attribution_or_review_result_allowed(self):
        for field, value in [('reviewer_name', 'Agent'), ('cell_check', 'agree'), ('notes', 'approved')]:
            queue = copy.deepcopy(self.queue)
            queue['tasks'][0]['review'][field] = value
            with self.assertRaises(ValueError):
                worklist.validate_template(queue, self.reference)

    def test_missing_duplicate_or_relabelled_task_rejected(self):
        for mutation in ('remove', 'duplicate', 'scope'):
            queue = copy.deepcopy(self.queue)
            if mutation == 'remove':
                queue['tasks'].pop(0)
            elif mutation == 'duplicate':
                queue['tasks'].append(copy.deepcopy(queue['tasks'][0]))
            else:
                queue['tasks'][0]['scope'] = 'historical_null_not_acceptance'
            with self.assertRaises(ValueError):
                worklist.validate_template(queue, self.reference)

    def test_evidence_or_cell_change_invalidates_queue(self):
        for mutation in ('evidence', 'cell'):
            queue = copy.deepcopy(self.queue)
            if mutation == 'evidence':
                path = next(iter(queue['evidence_sha256']))
                queue['evidence_sha256'][path] = '0' * 64
            else:
                cell = next(iter(queue['cells'].values()))
                cell['pdf_page'] += 1
            with self.assertRaises(ValueError):
                worklist.validate_template(queue, self.reference)

    def test_task_identity_and_frozen_claim_cannot_be_silently_changed(self):
        for mutation in ('id', 'claim'):
            queue = copy.deepcopy(self.queue)
            if mutation == 'id':
                queue['tasks'][0]['task_id'] = '0' * 64
            else:
                queue['tasks'][0]['frozen_daira'] = None
            with self.assertRaises(ValueError):
                worklist.validate_template(queue, self.reference)

    def test_acceptance_and_summary_claims_rejected(self):
        for field, value in [('independent_review_completed', True), ('chain_complete', True),
                             ('production_readiness', 'ready'), ('current_promotions', 1)]:
            queue = copy.deepcopy(self.queue)
            queue[field] = value
            with self.assertRaises(ValueError):
                worklist.validate_template(queue, self.reference)
        queue = copy.deepcopy(self.queue)
        queue['summary']['tasks_reviewed'] = 539
        with self.assertRaises(ValueError):
            worklist.validate_template(queue, self.reference)

    def test_stale_legal_source_hash_rejected(self):
        with self.assertRaises(ValueError):
            worklist.validate_context_sources({'source_file': 'data/raw/2018/F2018072.pdf',
                                              'source_sha256': '0' * 64})

    def test_rebuild_has_no_release_or_packet_side_effects(self):
        paths = [ROOT / worklist.REFERENCE, ROOT / 'release-status.json',
                 ROOT / 'extraction/daira-review-packets.json']
        before = {str(p): p.read_bytes() for p in paths}
        rebuilt, files = worklist.build()
        self.assertEqual(files, self.files)
        self.assertEqual(rebuilt['queue_id'], self.queue['queue_id'])
        self.assertEqual(before, {str(p): p.read_bytes() for p in paths})


if __name__ == '__main__':
    unittest.main()
