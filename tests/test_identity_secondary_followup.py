"""Secondary search/screening must not become primary evidence or code approval."""
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import screen_identity_secondary_followup as tool


class SecondaryFollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((tool.ROOT / tool.SOURCE).read_bytes())

    def changed(self, edit):
        data = copy.deepcopy(self.data)
        edit(data)
        with self.assertRaises((ValueError, KeyError, TypeError)):
            tool.validate(data)

    def test_valid(self):
        self.assertEqual(len(tool.validate(self.data)['assets']), 25)

    def test_report_is_deterministic(self):
        self.assertEqual(tool.build(), tool.build())

    def test_summary_keeps_gates(self):
        report = json.loads(tool.build()['report.json'])
        self.assertEqual(report['summary']['queries_rate_limited_not_zero_hits'], 3)
        self.assertEqual(report['summary']['accepted_identities'], 0)
        self.assertEqual(report['summary']['new_identity_proposals'], 0)
        self.assertEqual(report['summary']['remaining_unbound_members'], 2)
        self.assertEqual(report['prior_snapshot_not_rewritten']['unreviewed_at_original_search'], 20)

    def test_release_flag(self):
        self.changed(lambda d: d.update(release_eligible=True))

    def test_chain_flag(self):
        self.changed(lambda d: d.update(chain_complete=True))

    def test_independent_flag(self):
        self.changed(lambda d: d.update(independent_review_pending=False))

    def test_origin(self):
        self.changed(lambda d: d.update(repository='government/official'))

    def test_unpinned_ref(self):
        self.changed(lambda d: d.update(ref='HEAD'))

    def test_original_ledger_hash(self):
        self.changed(lambda d: d.update(prior_search_sha256='0' * 64))

    def test_snapshot_hash(self):
        self.changed(lambda d: d['assets'][0].update(sha256='0' * 64))

    def test_snapshot_size(self):
        self.changed(lambda d: d['assets'][0].update(bytes=0))

    def test_snapshot_path(self):
        self.changed(lambda d: d['assets'][0].update(snapshot='../../secret.md'))

    def test_duplicate_fragment(self):
        self.changed(lambda d: d['assets'].append(copy.deepcopy(d['assets'][0])))

    def test_missing_fragment(self):
        self.changed(lambda d: d['assets'].pop())

    def test_relabelled_fragment(self):
        self.changed(lambda d: d['assets'][0].update(path='decret/rename.md'))

    def test_fabricated_excerpt(self):
        self.changed(lambda d: d['assets'][0].update(excerpt='invented identity bridge'))

    def test_primary_flag(self):
        self.changed(lambda d: d['assets'][0].update(primary_verified=True))

    def test_accepted_flag(self):
        self.changed(lambda d: d['assets'][0].update(identity_accepted=True))

    def test_no_codes_in_fragment(self):
        self.changed(lambda d: d['assets'][0].update(commune_code='1953'))

    def test_rename_classification_forbidden(self):
        self.changed(lambda d: d['assets'][0].update(classification='accepted_rename_bridge'))

    def test_rectification_scope_cannot_be_erased(self):
        self.changed(lambda d: next(a for a in d['assets'] if a['git_blob_sha'] == tool.CORRECTION).update(classification='sectoral_reference'))

    def test_rectification_excerpt_preserves_pair(self):
        self.changed(lambda d: next(a for a in d['assets'] if a['git_blob_sha'] == tool.CORRECTION).update(excerpt='Page 41'))

    def test_failed_search_is_not_zero(self):
        self.changed(lambda d: next(q for q in d['queries'] if q['status'] == 'rate_limited').update(total_count=0))

    def test_search_count_mismatch(self):
        self.changed(lambda d: d['queries'][0].update(returned_count=999))

    def test_missing_failed_search(self):
        self.changed(lambda d: d['queries'].pop(10))

    def test_not_exhaustive(self):
        self.changed(lambda d: d['queries'][0].update(exhaustive=True))

    def test_unpinned_tree(self):
        self.changed(lambda d: d['repository_trees'][0].update(ref='main'))

    def test_tree_is_not_coverage(self):
        self.changed(lambda d: d['repository_trees'][0].update(scope='all_gazettes_complete'))

    def test_missing_tree(self):
        self.changed(lambda d: d['repository_trees'].pop())

    def test_request_is_hint_not_pdf_page(self):
        self.changed(lambda d: d['required_primary_sources'][1].update(pdf_page=41))

    def test_both_requests_required(self):
        self.changed(lambda d: d['required_primary_sources'].pop())

    def test_no_approval_or_fill(self):
        for key in ('accepted_identities', 'additional_identity_proposals', 'nulls_filled', 'active_539_tasks_added', 'full_target_issue_pdfs_acquired'):
            with self.subTest(key=key):
                self.changed(lambda d: d['conclusions'].update({key: 1}))

    def test_boolean_not_numeric_zero(self):
        self.changed(lambda d: d['conclusions'].update(accepted_identities=False))

    def test_no_remaining_name_erased(self):
        self.changed(lambda d: d['conclusions']['remaining_historical_members_without_codes'].pop())

    def test_blob_hash_not_only_sha256(self):
        original = Path.read_bytes
        data = copy.deepcopy(self.data)
        target = tool.ROOT / data['assets'][0]['snapshot']
        raw = target.read_bytes() + b' changed'
        data['assets'][0].update(sha256=tool.sha(raw), bytes=len(raw))
        def read(path):
            return raw if path == target else original(path)
        with patch.object(Path, 'read_bytes', read):
            with self.assertRaisesRegex(ValueError, 'Git blob integrity'):
                tool.validate(data)

    def test_check_all_outputs_exist(self):
        for name, raw in tool.build().items():
            self.assertEqual((tool.ROOT / tool.DEST / name).read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
