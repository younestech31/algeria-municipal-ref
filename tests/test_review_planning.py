import copy
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import review_planning_common as common
from tools import plan_daira_corrections as plan
from tools import build_null_daira_backlog as backlog
from tools import lint_daira_review_submission as submission

ROOT = Path(__file__).resolve().parents[1]


class PlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = common.load_worklist()
        cls.plan, cls.plan_files = plan.build()
        cls.backlog, cls.backlog_files = backlog.build()
        cls.reference = json.loads((ROOT / 'releases/2026.1/reference.json').read_bytes())
        cls.audit = json.loads((ROOT / 'releases/2026.1/audit.json').read_bytes())
        cls.legacy = json.loads((ROOT / 'extraction/reference_state_v3.json').read_bytes())
        cls.historical = json.loads((ROOT / 'extraction/reviewed_dairas/oran_1991_fr.json').read_bytes())

    def test_artifacts_reproducible(self):
        self.assertEqual(plan.build()[1], self.plan_files)
        self.assertEqual(backlog.build()[1], self.backlog_files)
        common.publish(self.plan_files, ROOT / plan.DEST, True)
        common.publish(self.backlog_files, ROOT / backlog.DEST, True)

    def test_plan_exact_counts(self):
        self.assertEqual(self.plan['summary'], {'active_fields': 539, 'proposed_value_changes': 283,
            'retained_not_approved': 256, 'excluded_historical_tasks': 26, 'excluded_null_fields': 1002, 'applied_changes': 0})
        for row in self.plan['rows']:
            self.assertFalse(row['apply_allowed'])
            self.assertTrue(row['independent_review_pending'])
            self.assertEqual(row['frozen_field'], self.reference['communes'][row['code']]['daira'])
            if row['action'] == 'propose_value_change':
                self.assertNotEqual(row['frozen_field']['value'], row['proposed_value'])
            else:
                self.assertEqual(row['frozen_field']['value'], row['proposed_value'])

    def test_plan_rejects_approval(self):
        q = copy.deepcopy(self.queue)
        q['release_eligible'] = True
        with self.assertRaises(ValueError):
            plan.make_plan(q)

    def test_plan_rejects_review_results(self):
        q = copy.deepcopy(self.queue)
        q['tasks'][0]['review']['identity_check'] = 'agree'
        with self.assertRaises(ValueError):
            plan.make_plan(q)

    def test_plan_rejects_null_field(self):
        q = copy.deepcopy(self.queue)
        q['tasks'][0]['frozen_daira'] = None
        with self.assertRaises(ValueError):
            plan.make_plan(q)

    def test_plan_rejects_unknown_outcome(self):
        q = copy.deepcopy(self.queue)
        q['tasks'][0]['agent_comparison_outcome'] = 'approved'
        with self.assertRaises(ValueError):
            plan.make_plan(q)

    def test_plan_rejects_duplicate_task(self):
        q = copy.deepcopy(self.queue)
        q['tasks'].append(copy.deepcopy(q['tasks'][0]))
        with self.assertRaises(ValueError):
            plan.make_plan(q)

    def test_null_exact_scope_and_secondary_claims(self):
        self.assertEqual(self.backlog['summary'], {'excluded_null_fields': 1002, 'excluded_secondary_groups': 340,
            'current_wilayas': 31, 'historical_oran_witnesses_not_current': 26, 'nulls_filled': 0, 'active_539_tasks_added': 0})
        codes = [m['code'] for g in self.backlog['groups'] for m in g['members']]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(set(codes), {c for c, row in self.reference['communes'].items() if row['daira'] is None})
        for g in self.backlog['groups']:
            self.assertEqual(g['evidence_grade'], 'secondary')
            self.assertFalse(g['release_eligible'])
            for m in g['members']:
                self.assertIsNone(m['frozen_daira'])
                self.assertEqual(m['excluded_secondary_claim'], self.audit['excluded_fields'][m['code']]['daira'])

    def test_priorities_are_stable_and_size_only(self):
        groups = self.backlog['groups']
        self.assertEqual([g['acquisition_priority_rank'] for g in groups], list(range(1, 341)))
        self.assertEqual(groups, sorted(groups, key=lambda g: (-g['members_affected'], g['wilaya_code'], g['legacy_group_ordinal'])))

    def test_null_rejects_upgraded_legacy_claim(self):
        audit = copy.deepcopy(self.audit)
        code = self.backlog['groups'][0]['members'][0]['code']
        audit['excluded_fields'][code]['daira']['grade'] = 'jo'
        with self.assertRaises(ValueError):
            backlog.make_backlog(self.reference, audit, self.legacy, self.historical)

    def test_null_rejects_lost_member(self):
        legacy = copy.deepcopy(self.legacy)
        code = self.backlog['groups'][0]['members'][0]['code']
        for groups in legacy['dairas'].values():
            for g in groups:
                if code in g['communes']:
                    g['communes'].remove(code)
        with self.assertRaises(ValueError):
            backlog.make_backlog(self.reference, self.audit, legacy, self.historical)

    def test_null_rejects_duplicate_member(self):
        legacy = copy.deepcopy(self.legacy)
        code = self.backlog['groups'][0]['members'][0]['code']
        for groups in legacy['dairas'].values():
            for g in groups:
                if code in g['communes']:
                    g['communes'].append(code)
        with self.assertRaises(ValueError):
            backlog.make_backlog(self.reference, self.audit, legacy, self.historical)

    def test_null_rejects_historical_promotion(self):
        historical = copy.deepcopy(self.historical)
        historical['current_assignment_grade'] = 'jo'
        with self.assertRaises(ValueError):
            backlog.make_backlog(self.reference, self.audit, self.legacy, historical)

    def test_helper_rejects_stale_snapshot(self):
        from tools import build_daira_review_worklist as worklist
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / worklist.DEST).mkdir(parents=True)
            (root / worklist.DEST / 'worklist.json').write_bytes(b'stale')
            with patch.object(worklist, 'build', return_value=(self.queue, {'worklist.json': b'expected'})):
                with self.assertRaises(ValueError):
                    common.load_worklist(root)

    def test_helpers_reject_release_and_traversal(self):
        with self.assertRaises(ValueError):
            common.publish({'x': b''}, ROOT / 'releases/2026.1', False)
        with self.assertRaises(ValueError):
            common.with_checksums({'../x': b''})
        with self.assertRaises(ValueError):
            common.publish({'../x': b''}, ROOT / 'analysis', False)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                common.publish({'x': b''}, Path(directory), True)


class SubmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = (ROOT / 'validation/independent-review-worklist/active-539.blank.csv').read_text()
        cls.columns, cls.rows = submission.parse_csv(cls.template)

    def text(self, rows):
        output = io.StringIO(newline='')
        writer = csv.DictWriter(output, fieldnames=self.columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
        return output.getvalue()

    def report(self, rows, partial=True):
        return submission.lint(self.text(rows), self.template, partial)

    def reviewed(self):
        # Synthetic test fixture ONLY. Never written into the blank worklist.
        row = dict(self.rows[0])
        row.update(reviewer_name='SYNTHETIC TEST ONLY', reviewed_at='2026-11-28', observed_member='Test member',
            observed_seat='Test seat', observed_code_basis='Test basis', legal_continuity_basis='Test unresolved chain',
            notes='Synthetic fixture; not an actual review', cell_check='agree', identity_check='agree', continuity_check='unresolved')
        return row

    def test_blank_is_not_approval_or_completion(self):
        report = submission.lint(self.template, self.template)
        self.assertTrue(report['structural_valid'])
        self.assertEqual(report['rows_with_review_content'], 0)
        self.assertEqual(report['rows_with_all_three_checks_recorded_not_verified'], 0)
        for key in ('independence_verified', 'review_truth_verified', 'release_eligible', 'acceptance_granted'):
            self.assertFalse(report[key])

    def test_partial_requires_explicit_option(self):
        self.assertFalse(self.report([self.rows[0]], False)['structural_valid'])
        report = self.report([self.rows[0]])
        self.assertTrue(report['structural_valid'])
        self.assertEqual(report['missing_tasks'], 538)

    def test_duplicate(self):
        self.assertFalse(self.report([self.rows[0], self.rows[0]])['structural_valid'])

    def test_immutable_columns_and_stale_ids(self):
        for key in set(self.columns) - submission.REVIEW:
            with self.subTest(key=key):
                row = dict(self.rows[0])
                row[key] = 'changed'
                self.assertFalse(self.report([row])['structural_valid'])

    def test_wrong_scope(self):
        historical = (ROOT / 'validation/independent-review-worklist/historical-oran-26.blank.csv').read_text()
        self.assertFalse(submission.lint(historical, self.template, True)['structural_valid'])
        self.assertTrue(submission.lint(historical, historical)['structural_valid'])

    def test_no_approval_state(self):
        row = self.reviewed()
        row['cell_check'] = 'approved'
        self.assertFalse(self.report([row])['structural_valid'])

    def test_recorded_results_never_approve(self):
        report = self.report([self.reviewed()])
        self.assertTrue(report['structural_valid'])
        self.assertEqual(report['rows_with_all_three_checks_recorded_not_verified'], 1)
        self.assertFalse(report['acceptance_granted'])
        self.assertFalse(report['independence_verified'])

    def test_missing_review_fields(self):
        for key in submission.TEXT:
            with self.subTest(key=key):
                row = self.reviewed()
                row[key] = ' '
                self.assertFalse(self.report([row])['structural_valid'])

    def test_date_format(self):
        for value in ('2026-02-30', '28/11/2026', '20261128'):
            row = self.reviewed()
            row['reviewed_at'] = value
            self.assertFalse(self.report([row])['structural_valid'])

    def test_csv_header_and_row_errors(self):
        for text in ('task_id,task_id\nx,x\n', 'task_id\nx,y\n', 'task_id,code\nx\n', ''):
            with self.assertRaises(ValueError):
                submission.parse_csv(text)
        with self.assertRaises(ValueError):
            submission.lint('task_id\nx\n', self.template)

    def test_bom_and_multiline_notes(self):
        row = self.reviewed()
        row['notes'] = 'Synthetic, first line\nsecond line'
        report = submission.lint('\ufeff' + self.text([row]), self.template, True)
        self.assertTrue(report['structural_valid'])


if __name__ == '__main__':
    unittest.main()
