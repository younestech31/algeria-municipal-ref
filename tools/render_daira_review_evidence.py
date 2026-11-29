#!/usr/bin/env python3
"""Render the exact review pages/crop. Optional dependency: requirements-evidence.txt."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECIPES = [
    ('data/raw/1985/A1985044.pdf', 25, 2.0, None, 'evidence/dairas/continuity/A1985044-p25.png'),
    ('data/raw/1985/F1985044.pdf', 8, 1.7, None, 'evidence/dairas/continuity/F1985044-p08.png'),
    ('data/raw/1985/F1985044.pdf', 15, 2.0, None, 'evidence/dairas/continuity/F1985044-p15.png'),
    ('data/raw/1985/F1985044.pdf', 16, 2.0, None, 'evidence/dairas/continuity/F1985044-p16.png'),
    ('data/raw/1985/F1985044.pdf', 17, 2.0, None, 'evidence/dairas/continuity/F1985044-p17.png'),
    ('data/raw/1985/F1985044.pdf', 18, 2.0, None, 'evidence/dairas/continuity/F1985044-p18.png'),
    ('data/raw/1991/F1991041.pdf', 11, 1.7, None, 'evidence/dairas/continuity/F1991041-p11.png'),
    ('data/raw/1991/F1991041.pdf', 12, 1.7, None, 'evidence/dairas/continuity/F1991041-p12.png'),
    ('data/raw/1991/F1991041.pdf', 14, 1.7, None, 'evidence/dairas/continuity/F1991041-p14.png'),
    ('data/raw/1991/F1991041.pdf', 10, 1.7, None, 'evidence/dairas/continuity/F1991041-p10.png'),
    ('data/raw/1985/F1985044.pdf', 14, 1.7, None, 'evidence/dairas/continuity/F1985044-p14.png'),
    ('data/raw/2026/F2026058.pdf', 16, 1.7, None, 'evidence/dairas/continuity/F2026058-p16.png'),
    ('data/raw/2026/F2026058.pdf', 22, 1.7, None, 'evidence/dairas/continuity/F2026058-p22.png'),
    ('data/raw/1991/F1991041.pdf', 17, 1.7, None, 'evidence/dairas/continuity/F1991041-p17.png'),
    ('data/raw/1985/F1985044.pdf', 23, 2.0, None, 'evidence/dairas/continuity/F1985044-p23.png'),
    ('data/raw/1992/F1992007.pdf', 1, 1.7, None, 'evidence/dairas/continuity/F1992007-p01.png'),
    ('data/raw/1992/F1992007.pdf', 2, 1.7, None, 'evidence/dairas/continuity/F1992007-p02.png'),
    ('data/raw/1992/F1992008.pdf', 1, 1.7, None, 'evidence/dairas/continuity/F1992008-p01.png'),
    ('data/raw/1992/F1992008.pdf', 2, 1.7, None, 'evidence/dairas/continuity/F1992008-p02.png'),
    ('data/raw/external/algerie-decoupage/sources/jo/1997-08-06_JO051_decret_97-292_grand_alger.pdf', 1, 1.7, None, 'evidence/dairas/continuity/F1997051-p01.png'),
    ('data/raw/external/algerie-decoupage/sources/jo/1997-08-06_JO051_decret_97-292_grand_alger.pdf', 2, 1.7, None, 'evidence/dairas/continuity/F1997051-p02.png'),
    ('data/raw/external/algerie-decoupage/sources/jo/1997-08-06_JO051_decret_97-292_grand_alger.pdf', 5, 1.7, None, 'evidence/dairas/continuity/F1997051-p05.png'),
    ('data/raw/2015/F2015029.pdf', 6, 1.7, None, 'evidence/dairas/continuity/F2015029-p06.png'),
    ('data/raw/2018/F2018072.pdf', 22, 1.7, None, 'evidence/dairas/continuity/F2018072-p22.png'),
    ('data/raw/2018/F2018072.pdf', 23, 1.7, None, 'evidence/dairas/continuity/F2018072-p23.png'),
    ('data/raw/2025/F2025015.pdf', 6, 1.7, None, 'evidence/dairas/continuity/F2025015-p06.png'),
    ('data/raw/2026/F2026052.pdf', 9, 1.7, None, 'evidence/dairas/continuity/F2026052-p09.png'),

    ('data/raw/1991/F1991041.pdf', 3, 2.0, None, 'evidence/dairas/oran-1991/F1991041-p03.png'),
    ('data/raw/1991/F1991041.pdf', 21, 1.5, None, 'evidence/dairas/oran-1991/F1991041-p21.png'),
    ('data/raw/1991/F1991041.pdf', 21, 4.0, (18, 450, 285, 510), 'evidence/dairas/oran-1991/boutlelis-detail.png'),
    ('data/raw/2021/F2021038.pdf', 8, 1.7, None, 'evidence/dairas/adrar-2021/F2021038-p08.png'),
    ('data/raw/2026/F2026052.pdf', 10, 1.7, None, 'evidence/dairas/laghouat-2026/F2026052-p10.png'),
    ('data/raw/2026/F2026052.pdf', 11, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p11.png'),
    ('data/raw/2026/F2026052.pdf', 12, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p12.png'),
    ('data/raw/2026/F2026052.pdf', 13, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p13.png'),
    ('data/raw/2026/F2026052.pdf', 14, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p14.png'),
    ('data/raw/2021/A2021038.pdf', 10, 1.7, None, 'evidence/dairas/identity-research/A2021038-p10.png'),
    ('data/raw/2021/A2021038.pdf', 11, 1.7, None, 'evidence/dairas/identity-research/A2021038-p11.png'),
    ('data/raw/2021/A2021038.pdf', 12, 1.7, None, 'evidence/dairas/identity-research/A2021038-p12.png'),
    ('data/raw/2021/A2021079.pdf', 17, 1.7, None, 'evidence/dairas/identity-research/A2021079-p17.png'),
    ('data/raw/2021/A2021079.pdf', 20, 1.7, None, 'evidence/dairas/identity-research/A2021079-p20.png'),
    ('data/raw/2021/A2021079.pdf', 21, 1.7, None, 'evidence/dairas/identity-research/A2021079-p21.png'),
    ('data/raw/2021/A2021079.pdf', 22, 1.7, None, 'evidence/dairas/identity-research/A2021079-p22.png'),
    ('data/raw/2026/A2026052.pdf', 14, 1.7, None, 'evidence/dairas/identity-research/A2026052-p14.png'),
    ('data/raw/2026/A2026058.pdf', 17, 1.7, None, 'evidence/dairas/identity-research/A2026058-p17.png'),
    ('data/raw/2021/F2021038.pdf', 9, 1.7, None, 'evidence/dairas/identity-research/F2021038-p09.png'),
    ('data/raw/2021/F2021038.pdf', 10, 1.7, None, 'evidence/dairas/identity-research/F2021038-p10.png'),
    ('data/raw/2021/F2021038.pdf', 11, 1.7, None, 'evidence/dairas/identity-research/F2021038-p11.png'),
    ('data/raw/2021/F2021079.pdf', 15, 1.7, None, 'evidence/dairas/identity-research/F2021079-p15.png'),
    ('data/raw/2021/F2021079.pdf', 18, 1.7, None, 'evidence/dairas/identity-research/F2021079-p18.png'),
    ('data/raw/2021/F2021079.pdf', 19, 1.7, None, 'evidence/dairas/identity-research/F2021079-p19.png'),
    ('data/raw/2026/F2026058.pdf', 18, 1.7, None, 'evidence/dairas/identity-research/F2026058-p18.png'),
    ('data/raw/2026/F2026052.pdf', 13, 1.7, None, 'evidence/dairas/identity-research/F2026052-p13.png'),
    ('data/raw/1985/A1985044.pdf', 19, 1.7, None, 'evidence/dairas/identity-research/A1985044-p19.png'),
    ('data/raw/1985/F1985044.pdf', 13, 1.7, None, 'evidence/dairas/identity-research/F1985044-p13.png'),
    ('data/raw/2026/F2026052.pdf', 15, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p15.png'),
    ('data/raw/2026/F2026052.pdf', 16, 1.7, None, 'evidence/dairas/batch-2026/F2026052-p16.png'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        import pymupdf
    except ImportError:
        parser.error('Install requirements-evidence.txt in your virtual environment to render evidence.')
    for source, page, scale, clip, output in RECIPES:
        with pymupdf.open(ROOT / source) as doc:
            data = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                           clip=pymupdf.Rect(clip) if clip else None).tobytes('png')
        dest = ROOT / output
        if dest.exists():
            if dest.read_bytes() != data:
                raise SystemExit(f'Existing evidence differs: {output}. Review a new evidence filename rather than overwrite it.')
        elif args.check:
            raise SystemExit(f'Missing evidence: {output}')
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        print(f'OK {output}')


if __name__ == '__main__':
    main()
