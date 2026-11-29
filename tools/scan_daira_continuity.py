#!/usr/bin/env python3
"""Bounded local PDF text-layer search, NOT a complete legal amendment chain.

Requires requirements-evidence.txt. No OCR, downloads, code binding, or release writes.
The curated inventory records agent visual observations separately from search hits.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path('analysis/daira-continuity/local-text-search.json')
INVENTORY = Path('extraction/daira-amendment-observations.json')
PATTERN = r'91\s*[-–—‑−]\s*306'
REFERENCE = re.compile(PATTERN)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def page_hits(text):
    text = ' '.join(text.split())
    return [{'matched': hit.group(), 'context': text[max(0, hit.start()-120):hit.end()+200]}
            for hit in REFERENCE.finditer(text)]


def validate_observations(data, root=ROOT):
    if (data['status'] != 'agent_visual_observations_only' or data['release_eligible'] is not False
            or data['chain_complete'] is not False or data['independent_review_pending'] is not True):
        raise ValueError('Observation inventory cannot certify completeness or acceptance')
    ids = [item['instrument'] for item in data['observations']]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate legal instrument observations')
    for item in data['observations']:
        if item['classification'] not in ('annex_amendment', 'preamble_reference_only_on_reviewed_page'):
            raise ValueError('Unknown observation classification')
        source = root / item['source_file']
        if digest(source.read_bytes()) != item['source_sha256']:
            raise ValueError(f'Source changed: {source}')
        for page in item['pages']:
            if page['pdf_page'] < 1 or not (root / page['evidence_image']).is_file():
                raise ValueError('Missing page evidence')
        for row in item['annex_rows']:
            if row['kind'] == 'literal_members':
                if not row['members_printed']:
                    raise ValueError('Literal membership cannot be empty')
            elif row['kind'] == 'unchanged_marker':
                if row['members_printed'] or not row['marker_printed']:
                    raise ValueError('Unchanged marker cannot fabricate enumerated members')
            else:
                raise ValueError('Unknown annex row kind')
            if row['pdf_page'] not in [p['pdf_page'] for p in item['pages']]:
                raise ValueError('Row has no page witness')
    return data


def scan(root=ROOT):
    import pymupdf
    if pymupdf.VersionBind != '1.28.2':
        raise ValueError('Reproducible search requires PyMuPDF==1.28.2')
    root = Path(root)
    validate_observations(json.loads((root / INVENTORY).read_text()), root)
    corpus = []
    for path in sorted((root / 'data/raw').rglob('*.pdf')):
        pages, empty = [], []
        with pymupdf.open(path) as doc:
            for number, page in enumerate(doc, 1):
                text = page.get_text()
                if not text.strip():
                    empty.append(number)
                hits = page_hits(text)
                if hits:
                    pages.append({'pdf_page': number, 'hits': hits})
            count = len(doc)
        corpus.append({'file': path.relative_to(root).as_posix(), 'sha256': digest(path.read_bytes()),
                       'page_count': count, 'empty_text_pages': empty, 'matching_pages': pages})
    return {'schema_version': '1.0', 'status': 'bounded_text_layer_search_only',
            'chain_complete': False, 'release_eligible': False, 'independent_review_pending': True,
            'method': {'engine': 'PyMuPDF', 'version': pymupdf.VersionBind, 'regex': PATTERN,
                       'page_numbers': 'one-based PDF pages', 'ocr': False},
            'limitations': ['Local corpus is selected, not every gazette from 1991 through 2026.',
                           'No match is not proof of no amendment; missing, scanned, Arabic-digit or differently encoded text can evade this regex.',
                           'A match can be a contents entry or preamble, not an operative amendment.',
                           'Duplicate files, excerpts and language editions are not independent corroboration.',
                           'Visual observations are agent work, not independent legal approval.'],
            'inputs': {str(INVENTORY): digest((root / INVENTORY).read_bytes()),
                       'tools/scan_daira_continuity.py': digest((root / 'tools/scan_daira_continuity.py').read_bytes())},
            'summary': {'pdf_paths': len(corpus), 'matching_pdf_paths': sum(bool(c['matching_pages']) for c in corpus),
                        'matching_pages': sum(len(c['matching_pages']) for c in corpus),
                        'empty_text_pages': sum(len(c['empty_text_pages']) for c in corpus)},
            'corpus': corpus}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = encoded(scan())
    output = ROOT / OUTPUT
    if args.check:
        if not output.exists() or output.read_bytes() != result:
            raise SystemExit('Continuity search drift: regenerate and review the bounded report')
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(result)
    print(json.loads(result)['summary'])


if __name__ == '__main__':
    main()
