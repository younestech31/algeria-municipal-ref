#!/usr/bin/env python3
"""Fail closed when an immutable release has an open production advisory."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def assess(root=ROOT):
    root = Path(root)
    advisory = json.loads((root / 'release-status.json').read_text(encoding='utf-8'))
    # This gate currently covers the explicitly reviewed 2026.1 artifact only.
    if advisory['version'] != '2026.1':
        raise ValueError('Unknown advisory version; readiness needs explicit review')
    manifest = json.loads((root / 'releases/2026.1/manifest.json').read_text(encoding='utf-8'))
    checksum = hashlib.sha256((root / 'releases/2026.1/reference.json').read_bytes()).hexdigest()
    if checksum != advisory['reference_sha256'] or checksum != manifest['reference_sha256']:
        raise ValueError('Advisory is not bound to the actual reference checksum')
    issues = [i for i in advisory['issues'] if i['state'] == 'open' and i['severity'] == 'critical']
    blocked = advisory['production_readiness'] == 'blocked'
    if not blocked or not issues:
        raise ValueError('This advisory contract expects an explicit open critical block; do not silently clear it')
    return {'version': advisory['version'], 'production_readiness': 'blocked',
            'reference_sha256': checksum, 'affected_fields': advisory['affected_fields'],
            'issues': [{'id': i['id'], 'confirmed_count': i['confirmed_count'], 'title': i['title']} for i in issues]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expect-blocked', action='store_true',
                        help='CI assertion that the known block remains enforced; not release approval')
    args = parser.parse_args()
    try:
        result = assess()
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as error:
        print(json.dumps({'production_readiness': 'blocked', 'error': str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if args.expect_blocked else 2


if __name__ == '__main__':
    raise SystemExit(main())
