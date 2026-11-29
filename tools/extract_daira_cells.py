#!/usr/bin/env python3
"""Extract UNREVIEWED table-cell candidates, preserving geometry and printed text.

Optional pinned renderer dependency: requirements-evidence.txt. No seat-first
membership heuristic, no fuzzy code matching, no release/advisory modification.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path('extraction/candidates/daira_cells_v1.json')
JOBS = ((2021, 38, range(8, 12)), (2026, 52, range(10, 17)))
HEADING = re.compile(r'^\s*(\d{1,2})\s*[–—-]\s*WILAYA\b', re.I)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def heading_before(blocks, bbox, column, split):
    candidates = []
    for block in blocks:
        midpoint = (block[0] + block[2]) / 2
        if (midpoint >= split) != (column == 'right') or block[3] > bbox[1] + 1:
            continue
        text = ' '.join(block[4].split())
        hit = HEADING.match(text)
        if hit:
            candidates.append((block[1], f'{int(hit[1]):02d}', text))
    return max(candidates, default=None)


def extract(root=ROOT):
    import pymupdf
    if pymupdf.VersionBind != '1.28.2':
        raise ValueError('Reproducible extraction requires PyMuPDF==1.28.2')
    root = Path(root)
    tables, inputs = [], {}
    for year, issue, pages in JOBS:
        path = f'data/raw/{year}/F{year}{issue:03d}.pdf'
        inputs[path] = sha((root / path).read_bytes())
        previous_wilaya = None
        with pymupdf.open(root / path) as doc:
            for page_no in pages:
                page = doc[page_no - 1]
                split = page.rect.width / 2
                blocks = page.get_text('blocks')
                found = page.find_tables(strategy='lines')
                ordered = sorted(found.tables, key=lambda t: (t.bbox[0] >= split, t.bbox[1]))
                if not ordered:
                    raise ValueError(f'No tables on expected annex page: {path}/{page_no}')
                for ordinal, table in enumerate(ordered, 1):
                    raw = table.extract()
                    if table.col_count != 2 or not raw or 'Sièges' not in (raw[0][0] or '') or 'Communes' not in (raw[0][1] or ''):
                        raise ValueError(f'Unexpected table shape/header: {path}/{page_no}/{ordinal}')
                    column = 'right' if table.bbox[0] >= split else 'left'
                    heading = heading_before(blocks, table.bbox, column, split)
                    if heading:
                        _, wilaya, title = heading
                        heading_mode = 'explicit_column_heading'
                    elif previous_wilaya and table.bbox[1] < 135:
                        wilaya, title = previous_wilaya, None
                        heading_mode = 'reading_order_continuation_needs_review'
                    else:
                        raise ValueError(f'Unresolved table heading: {path}/{page_no}/{ordinal}')
                    previous_wilaya = wilaya
                    rows = []
                    for row_no, (seat, members) in enumerate(raw[1:], 1):
                        if not seat or not members:
                            raise ValueError(f'Empty/merged table cell needs explicit handling: {path}/{page_no}/{ordinal}/{row_no}')
                        row_bbox = table.rows[row_no].bbox
                        rows.append({'row': row_no, 'seat_cell': seat, 'communes_cell': members,
                                     'bbox': [round(v, 3) for v in row_bbox],
                                     'cell_bboxes': [[round(v, 3) for v in c] if c else None for c in table.rows[row_no].cells],
                                     'review_flags': ['multiline_seat_cell'] if '\n' in seat else []})
                    tables.append({'id': f'{year}:{page_no}:{ordinal}', 'year': year, 'issue': issue,
                                   'source_file': path, 'pdf_page': page_no, 'column': column,
                                   'wilaya_code': wilaya, 'heading': title, 'heading_mode': heading_mode,
                                   'bbox': [round(v, 3) for v in table.bbox], 'header': raw[0], 'rows': rows})
    inputs['tools/extract_daira_cells.py'] = sha((root / 'tools/extract_daira_cells.py').read_bytes())
    return {'schema_version': '1.0', 'status': 'unreviewed_candidate', 'release_eligible': False,
            'producer': 'PyMuPDF.find_tables/lines', 'producer_version': '1.28.2',
            'limitations': ['Machine-detected cell boundaries require visual review.',
                            'Reading-order continuations are inferred and explicitly flagged.',
                            'No official commune codes are printed in these tables; no current JO grades are assigned.'],
            'inputs': inputs, 'tables': tables}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Re-extract and compare without writing')
    args = parser.parse_args()
    try:
        result = extract()
    except ImportError:
        parser.error('Install requirements-evidence.txt in a virtual environment first')
    data = encoded(result)
    path = ROOT / OUTPUT
    if path.exists():
        if path.read_bytes() != data:
            raise SystemExit('Existing candidate differs. Use a new candidate version and review; do not overwrite it.')
    elif args.check:
        raise SystemExit('Missing cell candidate snapshot')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print(f"UNREVIEWED: {len(result['tables'])} tables / {sum(len(t['rows']) for t in result['tables'])} rows; no release changed")


if __name__ == '__main__':
    main()
