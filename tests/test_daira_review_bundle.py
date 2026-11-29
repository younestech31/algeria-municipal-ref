"""Portable blank-review kit: byte integrity is never reviewer/legal acceptance."""
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import export_daira_review_bundle as export
from tools import verify_daira_review_bundle as verify


def reseal(entries):
    entries = dict(entries)
    manifest = json.loads(entries['bundle-manifest.json'])
    manifest['files'] = {p: {'sha256': verify.sha(raw), 'bytes': len(raw)} for p, raw in sorted(entries.items())
                         if p not in ('bundle-manifest.json', 'SHA256SUMS')}
    entries['bundle-manifest.json'] = verify.encoded(manifest)
    entries['SHA256SUMS'] = verify.checksums({p: raw for p, raw in entries.items() if p != 'SHA256SUMS'})
    return entries


class ReviewBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = export.collect()

    def edit_manifest(self, **changes):
        entries = dict(self.payload)
        manifest = json.loads(entries['bundle-manifest.json'])
        manifest.update(changes)
        entries['bundle-manifest.json'] = verify.encoded(manifest)
        return entries

    def edit_worklist(self, edit):
        entries = dict(self.payload)
        worklist = json.loads(entries[verify.WORKLIST])
        edit(worklist)
        entries[verify.WORKLIST] = verify.encoded(worklist)
        return reseal(entries)

    def test_valid(self):
        result = verify.verify_entries(self.payload)
        self.assertEqual(result['active_tasks'], 539)
        self.assertEqual(result['historical_tasks_outside_acceptance'], 26)
        self.assertFalse(result['release_eligible'])
        self.assertFalse(result['independent_review_completed'])

    def test_source_inventory_complete(self):
        worklist = json.loads(self.payload[verify.WORKLIST])
        for kind in ('inputs', 'evidence_sha256'):
            for path, digest in worklist[kind].items():
                self.assertEqual(verify.sha(self.payload[path]), digest)
        self.assertEqual(len(worklist['tasks']), 565)
        self.assertEqual(len(worklist['cells']), 219)
        self.assertEqual(len(worklist['packets']), 39)

    def test_repeatable_bytes_and_metadata(self):
        small = {'z.txt': b'z', 'a.txt': b'a'}
        raw = export.make_zip(small)
        self.assertEqual(raw, export.make_zip(dict(reversed(list(small.items())))))
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(archive.namelist(), ['a.txt', 'z.txt'])
            for info in archive.infolist():
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
                self.assertEqual(info.external_attr >> 16, 0o100644)

    def test_generated_report_current(self):
        outputs, _, report = export.build()
        for name, raw in outputs.items():
            self.assertEqual((export.ROOT / export.DEST / name).read_bytes(), raw)
        self.assertEqual(report['status'], 'prepared_not_delivered_or_reviewed')
        self.assertFalse(report['government_origin_authenticated_by_export'])

    def test_no_completed_claim(self):
        for key in ('release_eligible', 'independent_review_completed', 'chain_complete'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify.verify_entries(self.edit_manifest(**{key: True}))

    def test_no_promotion(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(current_promotions=1))

    def test_no_boolean_promotion(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(current_promotions=False))

    def test_scope_cannot_expand(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(scope={'active_tasks': 1541, 'historical_oran_outside_acceptance': 26}))

    def test_production_stays_blocked(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(production_readiness='ready'))

    def test_frozen_hash_pinned(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(reference_sha256='0' * 64))

    def test_manifest_cannot_assert_reviewer(self):
        with self.assertRaises(ValueError):
            verify.verify_entries(self.edit_manifest(reviewer='Invented Reviewer'))

    def test_missing_file(self):
        entries = dict(self.payload)
        entries.pop('START_HERE.md')
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_extra_file(self):
        entries = dict(self.payload, **{'reviewer-answers.csv': b'agree'})
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_corrupted_file(self):
        entries = dict(self.payload)
        entries['START_HERE.md'] += b' modified'
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_corrupted_inventory(self):
        entries = dict(self.payload)
        entries['SHA256SUMS'] += b'fake'
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_source_hash_remains_bound_even_after_reseal(self):
        entries = dict(self.payload)
        entries['extraction/reviewed_dairas/oran_1991_fr.json'] += b' '
        with self.assertRaisesRegex(ValueError, 'indexed source'):
            verify.verify_entries(reseal(entries))

    def test_missing_indexed_source_after_reseal(self):
        entries = dict(self.payload)
        entries.pop('data/raw/1991/F1991041.pdf')
        with self.assertRaisesRegex(ValueError, 'indexed source'):
            verify.verify_entries(reseal(entries))

    def test_no_task_reviewer(self):
        entries = self.edit_worklist(lambda d: d['tasks'][0]['review'].update(reviewer_name='Invented'))
        with self.assertRaisesRegex(ValueError, 'review findings'):
            verify.verify_entries(entries)

    def test_no_task_agreement(self):
        entries = self.edit_worklist(lambda d: d['tasks'][0]['review'].update(cell_check='agree'))
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_changed_task_id(self):
        entries = self.edit_worklist(lambda d: d['tasks'][0].update(task_id='0' * 64))
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_missing_task(self):
        entries = self.edit_worklist(lambda d: d['tasks'].pop())
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_stale_queue(self):
        entries = self.edit_worklist(lambda d: d.update(queue_id='0' * 64))
        with self.assertRaises(ValueError):
            verify.verify_entries(entries)

    def test_blank_csv_must_stay_blank(self):
        entries = dict(self.payload)
        path = 'validation/independent-review-worklist/active-539.blank.csv'
        entries[path] = entries[path].replace(b'not_reviewed', b'agree', 1)
        with self.assertRaisesRegex(ValueError, 'CSV'):
            verify.verify_entries(reseal(entries))

    def test_zip_round_trip_and_standalone_without_site_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kit.zip'
            path.write_bytes(export.make_zip(self.payload))
            result = verify.verify_entries(verify.read_entries(path))
            self.assertEqual(result['files'], len(self.payload))
            proc = subprocess.run([sys.executable, '-S', str(export.ROOT / 'tools/verify_daira_review_bundle.py'), str(path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)['status'], 'integrity_verified_not_approval')

    def test_no_unsafe_paths(self):
        for path in ('.', '../secret', '/etc/passwd', 'a/../secret', './a', 'a//b', 'a\\b', 'C:/file', '.git/config', 'a\nfile'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify.safe_path(path)

    def test_duplicate_zip_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kit.zip'
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('a', b'x')
                    archive.writestr('a', b'y')
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                verify.read_entries(path)

    def test_zip_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kit.zip'
            info = zipfile.ZipInfo('link')
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr(info, b'/etc/passwd')
            with self.assertRaises(ValueError):
                verify.read_entries(path)

    def test_extracted_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'link').symlink_to('/etc/passwd')
            with self.assertRaises(ValueError):
                verify.read_entries(tmp)

    def test_extracted_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, raw in self.payload.items():
                path = Path(tmp) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            self.assertEqual(verify.verify_entries(verify.read_entries(tmp))['active_tasks'], 539)

    def test_size_guard_before_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kit.zip'
            path.write_bytes(export.make_zip({'x': b'12345'}))
            with patch.object(verify, 'MAX_TOTAL', 1), self.assertRaises(ValueError):
                verify.read_entries(path)

    def test_export_rejects_source_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'link').symlink_to('/etc/passwd')
            with self.assertRaises(ValueError):
                export.read_bound(Path(tmp), 'link')

    def test_export_rejects_unsafe_source(self):
        with self.assertRaises(ValueError):
            export.read_bound(export.ROOT, '../secret')

    def test_export_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = {'archive': 'review-exports/kit.zip'}
            path = export.write_archive(tmp, report, b'original')
            self.assertEqual(path.read_bytes(), b'original')
            self.assertEqual(export.write_archive(tmp, report, b'original'), path)
            with self.assertRaises(ValueError):
                export.write_archive(tmp, report, b'changed')
            self.assertEqual(path.read_bytes(), b'original')

    def test_export_stays_in_ignored_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                export.write_archive(tmp, {'archive': 'releases/2026.1/reference.zip'}, b'x')

    def test_export_parent_symlink(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            (Path(tmp) / 'review-exports').symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                export.write_archive(tmp, {'archive': 'review-exports/kit.zip'}, b'x')


if __name__ == '__main__':
    unittest.main()
