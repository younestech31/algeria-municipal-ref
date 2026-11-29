#!/usr/bin/env python3
"""Standard-library-only review-kit integrity check; NOT legal or reviewer approval.

Accepts an exported ZIP or its extracted directory. Does not extract, execute bundled
code, access a network, import findings, or modify any file. Keep reviewer answers
OUTSIDE the original kit, and compare the ZIP hash with its separately supplied hash.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

MAX_FILES = 250
MAX_TOTAL = 80_000_000
MAX_FILE = 30_000_000
WORKLIST = 'validation/independent-review-worklist/worklist.json'
REFERENCE = 'releases/2026.1/reference.json'
FROZEN_HASH = '61b1a10909dcd51134fc1ff0d0389d7854fc5ef8e45f1f1f302f41f55396add7'
EMPTY_REVIEW = {'reviewer_name': '', 'reviewed_at': '', 'observed_member': '', 'observed_seat': '',
                'observed_code_basis': '', 'legal_continuity_basis': '', 'notes': '',
                'cell_check': 'not_reviewed', 'identity_check': 'not_reviewed',
                'continuity_check': 'not_reviewed'}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def safe_path(name):
    path = PurePosixPath(name)
    if (not name or not path.parts or path.is_absolute() or str(path) != name or '\\' in name
            or any(p in ('.', '..', '.git') for p in path.parts)
            or any(ord(c) < 32 or ord(c) == 127 for c in name)
            or ':' in name):
        raise ValueError('Unsafe or noncanonical bundle path')
    return name


def checksums(files):
    return ''.join(f'{sha(raw)}  {name}\n' for name, raw in sorted(files.items())).encode()


def read_entries(path):
    path = Path(path)
    entries = {}
    total = 0
    if path.is_symlink():
        raise ValueError('Bundle source must not be a symlink')
    if path.is_dir():
        names = sorted(path.rglob('*'))
        for item in names:
            if item.is_symlink():
                raise ValueError('No symlinks allowed in extracted bundle')
            if item.is_dir():
                continue
            name = safe_path(item.relative_to(path).as_posix())
            size = item.stat().st_size
            total += size
            if len(entries) >= MAX_FILES or size > MAX_FILE or total > MAX_TOTAL:
                raise ValueError('Bundle exceeds bounded file/byte limits')
            entries[name] = item.read_bytes()
    else:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > MAX_FILES:
                raise ValueError('Too many ZIP entries')
            for member in members:
                name = safe_path(member.filename)
                mode = member.external_attr >> 16
                if (name in entries or member.is_dir() or member.flag_bits & 1
                        or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG))):
                    raise ValueError('Duplicate, encrypted or non-regular ZIP entry')
                total += member.file_size
                if member.file_size > MAX_FILE or total > MAX_TOTAL:
                    raise ValueError('Bundle exceeds bounded file/byte limits')
                entries[name] = archive.read(member)
    if not entries:
        raise ValueError('Empty bundle')
    return entries


def verify_entries(entries):
    if len(entries) > MAX_FILES or sum(map(len, entries.values())) > MAX_TOTAL:
        raise ValueError('Bundle exceeds bounded file/byte limits')
    for name, raw in entries.items():
        safe_path(name)
        if len(raw) > MAX_FILE:
            raise ValueError('Oversized bundle entry')
    manifest = json.loads(entries['bundle-manifest.json'])
    expected_keys = {'schema_version', 'kind', 'queue_id', 'reference_sha256', 'release_eligible',
                     'independent_review_completed', 'chain_complete', 'current_promotions',
                     'production_readiness', 'scope', 'files'}
    if (set(manifest) != expected_keys or manifest['schema_version'] != '1.0'
            or manifest['kind'] != 'external_review_evidence_not_approval'
            or manifest['release_eligible'] is not False or manifest['independent_review_completed'] is not False
            or manifest['chain_complete'] is not False or type(manifest['current_promotions']) is not int
            or manifest['current_promotions'] != 0 or manifest['production_readiness'] != 'blocked'
            or manifest['scope'] != {'active_tasks': 539, 'historical_oran_outside_acceptance': 26}
            or manifest['reference_sha256'] != FROZEN_HASH
            or not re.fullmatch('[a-f0-9]{64}', manifest['queue_id'])):
        raise ValueError('A review bundle cannot accept, promote or expand scope')
    if set(entries) != set(manifest['files']) | {'bundle-manifest.json', 'SHA256SUMS'}:
        raise ValueError('Missing or unlisted bundle file; keep answers outside the kit')
    for name, info in manifest['files'].items():
        if (set(info) != {'sha256', 'bytes'} or type(info['bytes']) is not int
                or info['bytes'] != len(entries[name]) or info['sha256'] != sha(entries[name])):
            raise ValueError('Bundle file digest/size mismatch: ' + name)
    if entries['SHA256SUMS'] != checksums({k: v for k, v in entries.items() if k != 'SHA256SUMS'}):
        raise ValueError('Bundle checksum inventory mismatch')
    worklist = json.loads(entries[WORKLIST])
    if (worklist['queue_id'] != manifest['queue_id'] or worklist['reference_sha256'] != FROZEN_HASH
            or sha(entries[REFERENCE]) != FROZEN_HASH or worklist['status'] != 'awaiting_external_review'
            or worklist['release_eligible'] is not False or worklist['independent_review_completed'] is not False
            or worklist['chain_complete'] is not False or worklist['current_promotions'] != 0
            or worklist['production_readiness'] != 'blocked'):
        raise ValueError('Stale or non-pending review snapshot')
    if sha(encoded({k: worklist[k] for k in ('inputs', 'evidence_sha256', 'cells', 'packets')})) != worklist['queue_id']:
        raise ValueError('Queue identifier detached from evidence snapshot')
    for mapping in ('inputs', 'evidence_sha256'):
        for name, digest in worklist[mapping].items():
            if name not in entries or sha(entries[name]) != digest:
                raise ValueError('Missing or stale indexed source: ' + name)
    tasks = worklist['tasks']
    if len(tasks) != 565 or len({t['task_id'] for t in tasks}) != 565:
        raise ValueError('Review task inventory changed')
    for task in tasks:
        payload = {k: v for k, v in task.items() if k not in ('task_id', 'review')}
        if (task['review'] != EMPTY_REVIEW
                or sha(encoded({'queue_id': worklist['queue_id'], 'task': payload})) != task['task_id']):
            raise ValueError('A blank bundle cannot contain review findings or relabel tasks')
        if task['cell_id'] not in worklist['cells'] or any(p not in entries for p in task['evidence_paths']):
            raise ValueError('Missing task cell or evidence')
    for filename, scope, count in [('active-539.blank.csv', 'active_non_null_field', 539),
                                   ('historical-oran-26.blank.csv', 'historical_null_not_acceptance', 26)]:
        rows = list(csv.DictReader(io.StringIO(entries['validation/independent-review-worklist/' + filename].decode(), newline='')))
        selected = {t['task_id']: t for t in tasks if t['scope'] == scope}
        if len(rows) != count or len(selected) != count or {r['task_id'] for r in rows} != set(selected):
            raise ValueError('CSV task scope/count changed')
        for row in rows:
            task = selected[row['task_id']]
            if (row['scope'] != scope or row['queue_id'] != worklist['queue_id'] or row['code'] != task['code']
                    or row['packet_id'] != task['packet_id'] or row['cell_id'] != task['cell_id']
                    or any(row[k] != v for k, v in EMPTY_REVIEW.items())):
                raise ValueError('CSV must retain blank findings and source task identifiers')
    return {'status': 'integrity_verified_not_approval', 'queue_id': worklist['queue_id'],
            'files': len(entries), 'active_tasks': 539, 'historical_tasks_outside_acceptance': 26,
            'independent_review_completed': False, 'release_eligible': False, 'current_promotions': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, help='Exported ZIP or extracted kit directory')
    args = parser.parse_args()
    try:
        result = verify_entries(read_entries(args.bundle))
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(f'Invalid review bundle: {exc}') from exc
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
