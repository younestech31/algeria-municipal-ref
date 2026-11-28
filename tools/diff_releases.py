#!/usr/bin/env python3
"""Print a machine-readable, field-level diff of two immutable releases."""
import argparse
import hashlib
import json
from pathlib import Path


def load_release(directory):
    directory = Path(directory)
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    for filename, expected in manifest['files'].items():
        if Path(filename).name != filename:
            raise ValueError('Unsafe manifest filename')
        if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Checksum mismatch: {directory / filename}')
    reference = json.loads((directory / 'reference.json').read_text(encoding='utf-8'))
    if reference['version'] != manifest['version']:
        raise ValueError('Manifest/reference version mismatch')
    return manifest, reference


def changes(old, new, path=''):
    if old == new:
        return []
    result = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            escaped = key.replace('~', '~0').replace('/', '~1')
            pointer = f'{path}/{escaped}'
            if key not in old:
                result.append({'op': 'add', 'path': pointer, 'new': new[key]})
            elif key not in new:
                result.append({'op': 'remove', 'path': pointer, 'old': old[key]})
            else:
                result.extend(changes(old[key], new[key], pointer))
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i, (a, b) in enumerate(zip(old, new)):
            result.extend(changes(a, b, f'{path}/{i}'))
    else:
        result.append({'op': 'replace', 'path': path, 'old': old, 'new': new})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    args = parser.parse_args()
    old_manifest, old = load_release(args.old)
    new_manifest, new = load_release(args.new)
    reference_changes = changes(old, new)
    if reference_changes and old['version'] == new['version']:
        raise ValueError('Different content under the same version is forbidden')
    result = {'from_version': old['version'], 'to_version': new['version'],
              'disclaimer': new['disclaimer'],
              'from_sha256': old_manifest['reference_sha256'],
              'to_sha256': new_manifest['reference_sha256'],
              'reference_changes': reference_changes,
              'artifact_changes': changes(old_manifest['files'], new_manifest['files'])}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
