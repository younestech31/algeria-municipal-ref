#!/usr/bin/env python3
"""Bounded, code-free 1991/2018 Constantine and Illizi literal comparison.

No code crosswalk, creation/transfer effective date, current acceptance or marker
expansion is inferred. This complements, but does not merge with, Oran review.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE = Path('extraction/constantine-illizi-1991-observations.json')
AFTER = Path('extraction/daira-amendment-observations.json')
DEST = Path('analysis/daira-continuity/constantine-illizi-comparison')


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(before, after, root=ROOT):
    for document in (before, after):
        if (document['release_eligible'] is not False or document['chain_complete'] is not False or
                document['independent_review_pending'] is not True):
            raise ValueError('Historical observations cannot approve current validity')
    if (before['status'] != 'agent_historical_literal_observations_only' or
            before['current_assignment_grade'] is not None or before['before_instrument'] != '91-306' or
            before['after_instrument'] != '18-302'):
        raise ValueError('Unexpected historical comparison scope')
    amendments = [o for o in after['observations'] if o['instrument'] == before['after_instrument']]
    if len(amendments) != 1 or amendments[0]['classification'] != 'annex_amendment':
        raise ValueError('Expected exactly one observed 18-302 annex amendment')
    amendment = amendments[0]
    if sha((root / amendment['source_file']).read_bytes()) != amendment['source_sha256']:
        raise ValueError('Changed 2018 source')
    if sorted(w['wilaya_code'] for w in before['wilayas']) != ['25', '33']:
        raise ValueError('Comparison is bounded to one observation per selected wilaya')
    summaries, comparisons, omitted, markers = [], [], [], []
    for wilaya in before['wilayas']:
        code = wilaya['wilaya_code']
        source = wilaya['source']
        expected_page, expected_printed = {'25': (17, 1307), '33': (21, 1311)}[code]
        if (source['file'] != 'data/raw/1991/F1991041.pdf' or source['pdf_page'] != expected_page
                or source['printed_page'] != expected_printed):
            raise ValueError('Before witness must preserve the reviewed 1991 page/printed-page pair')
        if (sha((root / source['file']).read_bytes()) != source['sha256'] or
                sha((root / source['evidence_image']).read_bytes()) != source['evidence_sha256']):
            raise ValueError('Changed 1991 PDF or image witness')
        groups = wilaya['groups']
        if [g['table_row'] for g in groups] != list(range(1, len(groups) + 1)):
            raise ValueError('Before rows must remain unique and consecutive')
        old_members, old_seats = {}, set()
        for group in groups:
            if group['seat_printed'] in old_seats or not group['members_printed']:
                raise ValueError('Duplicate/empty before cell')
            old_seats.add(group['seat_printed'])
            for name in group['members_printed']:
                if name in old_members:
                    raise ValueError('Duplicate before member')
                old_members[name] = group
        rows = [r for r in amendment['annex_rows'] if r['wilaya_code_printed'] == code]
        new_members, new_seats = {}, set()
        for number, row in enumerate(rows, 1):
            if row['pdf_page'] != {'25': 22, '33': 23}[code]:
                raise ValueError('After row must retain its visually reviewed wilaya page')
            page = next((p for p in amendment['pages'] if p['pdf_page'] == row['pdf_page']), None)
            if page is None or not (root / page['evidence_image']).is_file():
                raise ValueError('Missing after page witness')
            if row['kind'] == 'unchanged_marker':
                if row['members_printed'] or not row['marker_printed']:
                    raise ValueError('Do not enumerate unchanged markers')
                markers.append({'wilaya_code': code, 'row_within_wilaya': number, **row})
            elif row['kind'] == 'literal_members':
                if not row['members_printed'] or row['seat_printed'] in new_seats:
                    raise ValueError('Empty/duplicate after cell')
                new_seats.add(row['seat_printed'])
                for name in row['members_printed']:
                    if name in new_members:
                        raise ValueError('Duplicate after member')
                    new_members[name] = (number, row, page)
            else:
                raise ValueError('Unexpected row kind')
        witnesses = wilaya['member_witnesses']
        old_names = [w['before_member_printed'] for w in witnesses]
        new_names = [w['after_member_printed'] for w in witnesses]
        if (len(set(old_names)) != len(old_names) or len(set(new_names)) != len(new_names) or
                set(new_names) != set(new_members) or not set(old_names) <= set(old_members)):
            raise ValueError('Explicit witnesses must cover exactly the enumerated after members')
        seat_pairs = wilaya['seat_correspondences']
        if (len({s['before_seat_printed'] for s in seat_pairs}) != len(seat_pairs) or
                len({s['after_seat_printed'] for s in seat_pairs}) != len(seat_pairs)):
            raise ValueError('Ambiguous seat correspondence')
        for pair in seat_pairs:
            if (pair['before_seat_printed'] not in old_seats or pair['after_seat_printed'] not in new_seats or
                    pair['method'] != 'explicit_agent_literal_witness'):
                raise ValueError('Seat correspondence must preserve observed literals')
        changed = 0
        for witness in witnesses:
            if witness['method'] != 'explicit_agent_literal_witness':
                raise ValueError('No automatic name normalization or aliases')
            old_name, new_name = witness['before_member_printed'], witness['after_member_printed']
            old = old_members[old_name]
            number, new, page = new_members[new_name]
            paired = [p for p in seat_pairs if p['before_seat_printed'] == old['seat_printed']]
            if len(paired) != 1:
                raise ValueError('Missing explicit correspondence for prior seat')
            different = paired[0]['after_seat_printed'] != new['seat_printed']
            changed += different
            comparisons.append({'wilaya_code': code, **witness, 'before_seat_printed': old['seat_printed'],
                                'before_source': {**source, 'locator': wilaya['source_locator'], 'table_row': old['table_row']},
                                'after_seat_printed': new['seat_printed'],
                                'after_source': {'file': amendment['source_file'], 'sha256': amendment['source_sha256'],
                                                 **page, 'evidence_sha256': sha((root / page['evidence_image']).read_bytes()),
                                                 'row_within_wilaya': number},
                                'relationship': 'different_observed_group' if different else 'same_corresponding_group',
                                'identity_status': 'agent_literal_witness_independent_review_pending'})
        remaining = sorted(set(old_members) - set(old_names))
        omitted.append({'wilaya_code': code, 'before_members_not_enumerated_in_after': remaining})
        summaries.append({'wilaya_code': code, 'before_groups': len(groups), 'before_members': len(old_members),
                          'explicit_after_groups': len(new_seats), 'explicit_after_members': len(new_members),
                          'different_observed_group': changed, 'same_corresponding_group': len(new_members) - changed,
                          'before_members_not_enumerated_in_after': len(remaining),
                          'unchanged_markers_not_expanded': sum(r['kind'] == 'unchanged_marker' for r in rows)})
    return {'schema_version': '1.0', 'status': 'historical_literal_comparison_only',
            'release_eligible': False, 'chain_complete': False, 'independent_review_pending': True,
            'current_assignment_grade': None, 'current_promotions': 0, 'code_bindings_attempted': 0,
            'limitations': before['limitations'], 'wilaya_summaries': summaries,
            'comparisons': comparisons, 'unexpanded_markers': markers, 'not_enumerated_members': omitted}


def build(root=ROOT):
    root = Path(root)
    report = compare(json.loads((root / BEFORE).read_bytes()), json.loads((root / AFTER).read_bytes()), root)
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in
                        [BEFORE, AFTER, Path('tools/compare_2018_annex_observations.py')]}
    lines = ['# قسنطينة وإليزي: مقارنة خلايا 1991 و2018 بلا رموز بلديات', '',
             'قراءات الوكيل فقط؛ لا مراجعة مستقلة ولا شهادة استمرارية أو تأريخ لأول نقل أو إنشاء دائرة.',
             'المقارنة محصورة في الأعضاء المعدودين صراحةً في ملحق 18-302. علامات «دون تغيير» لا تُوسّع.', '',
             '| الولاية | العضو في 1991 | العضو في 2018 | مقر 1991 | مقر 2018 | النتيجة المشاهدة |',
             '|---|---|---|---|---|---|']
    for row in report['comparisons']:
        status = 'مجموعة مختلفة' if row['relationship'] == 'different_observed_group' else 'نفس المجموعة وفق المواءمة الصريحة'
        lines.append(f"| {row['wilaya_code']} | {row['before_member_printed']} | {row['after_member_printed']} | {row['before_seat_printed']} | {row['after_seat_printed']} | {status} |")
    lines += ['', '## التغطية المقيدة', '']
    for summary in report['wilaya_summaries']:
        lines.append(f"- {summary['wilaya_code']}: {summary['before_groups']} خلايا / {summary['before_members']} عضواً في مشاهدة 1991؛ "
                     f"{summary['explicit_after_members']} أعضاء معدودين في {summary['explicit_after_groups']} خلايا 2018؛ "
                     f"{summary['different_observed_group']} اختلاف مجموعة و{summary['same_corresponding_group']} في المجموعة المقابلة نفسها. "
                     f"{summary['before_members_not_enumerated_in_after']} أعضاء سابقين غير معدودين في هذه الصفوف اللاحقة.")
    lines += ['', '- قسنطينة: Aïn Smara مشهودة ضمن EL KHROUB في 1991 ومنفردة في 2018.',
              '- إليزي: Bordj Omar Driss وDebdeb ضمن IN AMENAS في 1991 وفي صفين منفردين في 2018.',
              '- In Amenas / In Aménas محفوظتان حرفياً؛ الربط شاهد صريح للوكيل، لا حذف تلقائي للّكنات.',
              '- Djanet في 2018 «sans changement» فقط؛ لا نعيد تعداد أعضائها ولا نربطهم برموز حديثة.', '',
              '## الأدلة وحدود الاستعمال', '',
              '- [قسنطينة 1991: PDF17 / المطبوعة1307](../../../evidence/dairas/continuity/F1991041-p17.png)، العمود الأيمن أعلى الصفحة.',
              '- [إليزي 1991: PDF21 / المطبوعة1311](../../../evidence/dairas/oran-1991/F1991041-p21.png)، العمود الأيمن أسفل الصفحة.',
              '- [قسنطينة 2018: ص22](../../../evidence/dairas/continuity/F2018072-p22.png) و[إليزي 2018: ص23](../../../evidence/dairas/continuity/F2018072-p23.png).',
              '- بصمات PDFs والصور ومحددات الصفوف في JSON؛ فروق التهجئة محفوظة، ولا تُفترض رموز بلديات غير مطبوعة.',
              '- استكمال لمقارنة [وهران المقيدة](../oran-comparison/REPORT.md)، لا دمج لسجلات قبول أو تعميم قواعد الهوية.',
              '- لا تعديل للحزم الـ39 أو نطاق الحقول الـ539 أو null الـ1002 أو أي ملف في 2026.1. الإنتاج محجوب.', '']
    files = {'report.json': encoded(report), 'REPORT.md': '\n'.join(lines).encode()}
    files['SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return report, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    for name, content in files.items():
        path = ROOT / DEST / name
        if args.check:
            if not path.is_file() or path.read_bytes() != content:
                raise SystemExit(f'Stale bounded 2018 comparison artifact: {name}')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(json.dumps(report['wilaya_summaries'], sort_keys=True))


if __name__ == '__main__':
    main()
