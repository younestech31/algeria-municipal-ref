"""Shared deterministic, evidence-only review planning helpers. No acceptance API."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_worklist(root=ROOT):
    try:
        import build_daira_review_worklist as worklist
    except ModuleNotFoundError:
        from tools import build_daira_review_worklist as worklist
    queue, files = worklist.build(root)
    for name, content in files.items():
        if (root / worklist.DEST / name).read_bytes() != content:
            raise ValueError('Stale independent-review template; regenerate and review its snapshot first')
    return queue


def with_checksums(files):
    if 'SHA256SUMS' in files:
        raise ValueError('Checksum list must not hash itself')
    for name in files:
        if Path(name).name != name or name in ('.', '..'):
            raise ValueError('Unsafe generated artifact filename')
    return {**files, 'SHA256SUMS': ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()}


def publish(files, destination, check):
    """Fixed caller-selected planning directory only, never a release directory."""
    destination = Path(destination).resolve()
    if destination == ROOT / 'releases' or ROOT / 'releases' in destination.parents:
        raise ValueError('Planning tools cannot write or regenerate a release')
    for name, content in files.items():
        if Path(name).name != name or name in ('.', '..'):
            raise ValueError('Unsafe generated artifact filename')
        target = destination / name
        if check:
            if not target.is_file() or target.read_bytes() != content:
                raise ValueError(f'Stale planning artifact: {target}')
        else:
            destination.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
