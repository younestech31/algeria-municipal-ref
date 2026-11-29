#!/usr/bin/env python3
"""Compare literal Oran 1991/2018 observations without applying a temporal patch.

Uses explicit agent identity witnesses and seat correspondences, never fuzzy name
matching, automatic aliasing, or an assumption that unchanged markers enumerate
members. The output is historical research only, not a current dataset candidate.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = Path('extraction/oran-temporal-comparison.json')
BEFORE = Path('extraction/reviewed_dairas/oran_1991_fr.json')
AFTER = Path('extraction/daira-amendment-observations.json')
REFERENCE = Path('releases/2026.1/reference.json')
DEST = Path('analysis/daira-continuity/oran-comparison')


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(spec, before, observations, reference, root=ROOT):
    if (spec['status'] != 'agent_temporal_comparison_only' or spec['release_eligible'] is not False
            or spec['chain_complete'] is not False or spec['independent_review_pending'] is not True
            or spec['current_assignment_grade'] is not None or spec['wilaya_code'] != '31'):
        raise ValueError('Historical comparison cannot approve current assignments')
    for source in spec['sources'].values():
        if (sha((root / source['file']).read_bytes()) != source['sha256'] or
                sha((root / source['evidence_image']).read_bytes()) != source['evidence_sha256']):
            raise ValueError('Historical source or image digest mismatch')
    if before['scope'] != 'historical_annex_transcription_only' or before['independent_review_pending'] is not True:
        raise ValueError('Before packet must retain its historical pending-review scope')
    later = [o for o in observations['observations'] if o['instrument'] == '18-302']
    if (len(later) != 1 or observations['release_eligible'] is not False
            or observations['chain_complete'] is not False or observations['independent_review_pending'] is not True):
        raise ValueError('Expected one agent-only 18-302 observation')
    later = later[0]
    if later['classification'] != 'annex_amendment':
        raise ValueError('Later observation must be an annex amendment')
    for key, file, page in [('annex_1991', before['source']['file'], before['source']['pdf_page']),
                            ('annex_2018', later['source_file'], 22)]:
        if spec['sources'][key]['file'] != file or spec['sources'][key]['pdf_page'] != page:
            raise ValueError('Comparison source locator mismatch')
    rows = [r for r in later['annex_rows'] if r['wilaya_code_printed'] == '31']
    if any(r['pdf_page'] != spec['sources']['annex_2018']['pdf_page'] or
           r['kind'] not in ('literal_members', 'unchanged_marker') for r in rows):
        raise ValueError('Later row must cite the exact observed page and row kind')
    literal = [r for r in rows if r['kind'] == 'literal_members']
    markers = [r for r in rows if r['kind'] == 'unchanged_marker']
    if any(r['members_printed'] for r in markers):
        raise ValueError('Unchanged markers cannot enumerate membership')
    after_by_name = {}
    for row in literal:
        for name in row['members_printed']:
            if name in after_by_name:
                raise ValueError('Duplicate literal later member')
            after_by_name[name] = row
    old_codes = [c['code'] for g in before['groups'] for c in g['communes']]
    if len(old_codes) != len(set(old_codes)):
        raise ValueError('Duplicate historical code')
    maps = spec['seat_correspondences']
    if len({m['before_table_row'] for m in maps}) != len(maps) or len({m['after_seat_printed'] for m in maps}) != len(maps):
        raise ValueError('Ambiguous explicit seat correspondence')
    for m in maps:
        old = [g for g in before['groups'] if g['table_row'] == m['before_table_row']]
        new = [r for r in literal if r['seat_printed'] == m['after_seat_printed']]
        if (len(old) != 1 or len(new) != 1 or old[0]['seat_printed'] != m['before_seat_printed'] or
                m['method'] != 'explicit_agent_comparison_of_cited_cells_not_an_alias_rule'):
            raise ValueError('Seat correspondence must cite actual literal cells')
    witnesses = spec['identity_witnesses']
    names = [w['annex_2018_member_printed'] for w in witnesses]
    codes = [w['code_printed_in_1985_index'] for w in witnesses]
    if len(set(codes)) != len(codes) or len(set(names)) != len(names) or set(names) != set(after_by_name):
        raise ValueError('Witnesses must cover exactly the explicitly enumerated later members')
    comparisons = []
    for w in witnesses:
        code = w['code_printed_in_1985_index']
        if (w['identity_status'] != 'agent_candidate_independent_review_pending' or
                w['basis'] != f'index_1985/right-column/commune:{code}'):
            raise ValueError('Identity witness is not an independent or fuzzy acceptance')
        groups = [g for g in before['groups'] if any(c['code'] == code and c['name_printed'] == w['annex_1991_member_printed'] for c in g['communes'])]
        if len(groups) != 1:
            raise ValueError('Identity does not match exact prior member/code observation')
        old = groups[0]
        new = after_by_name[w['annex_2018_member_printed']]
        correspondence = [m for m in maps if m['before_table_row'] == old['table_row']]
        if len(correspondence) != 1:
            raise ValueError('No explicit seat correspondence for before cell')
        commune = reference['communes'][code]
        if commune['daira'] is not None:
            raise ValueError('This comparison must not implicitly extend non-null acceptance scope')
        basis = commune['code']['basis']
        index = spec['sources']['index_1985']
        if not any(b['file'] == index['file'] and b['page'] == index['pdf_page'] and b['locator'] == f'commune:{code}' for b in basis):
            raise ValueError('Printed index code must use the cited immutable code basis')
        same_group = correspondence[0]['after_seat_printed'] == new['seat_printed']
        comparisons.append({**w, 'before_table_row': old['table_row'], 'before_seat_printed': old['seat_printed'],
                            'after_seat_printed': new['seat_printed'], 'after_pdf_page': new['pdf_page'],
                            'relationship': 'same_corresponding_group' if same_group else 'different_observed_group',
                            'frozen_reference_name': commune['name_fr']['value'],
                            'index_vs_frozen_name_literal_difference': w['index_name_printed'] != commune['name_fr']['value'],
                            'annex_vs_index_name_literal_difference': w['annex_2018_member_printed'] != w['index_name_printed'],
                            'frozen_daira': commune['daira']})
    return {'schema_version': '1.0', 'status': 'historical_observed_difference_only', 'chain_complete': False,
            'release_eligible': False, 'independent_review_pending': True, 'current_assignment_grade': None,
            'sources': spec['sources'], 'limitations': spec['limitations'], 'seat_correspondences': maps,
            'summary': {'before_members': len(old_codes), 'explicit_after_members_compared': len(comparisons),
                        'before_members_not_enumerated_in_2018': len(set(old_codes) - set(codes)),
                        'different_observed_group': sum(c['relationship'] == 'different_observed_group' for c in comparisons),
                        'same_corresponding_group': sum(c['relationship'] == 'same_corresponding_group' for c in comparisons),
                        'unchanged_marker_rows_not_expanded': len(markers),
                        'index_vs_frozen_literal_differences': sum(c['index_vs_frozen_name_literal_difference'] for c in comparisons),
                        'current_promotions': 0}, 'comparisons': comparisons, 'unexpanded_markers': markers}


def build(root=ROOT):
    root = Path(root)
    paths = [SPEC, BEFORE, AFTER, REFERENCE]
    spec, before, after, reference = [json.loads((root / p).read_text()) for p in paths]
    report = compare(spec, before, after, reference, root)
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in paths + [Path('tools/compare_oran_annexes.py')]}
    lines = ['# وهران: مقارنة مشاهدات 1991 و2018 — لا تطبيق تعديل', '',
             'هذه مقارنة تاريخية لستة أعضاء معدودين صراحة في خليتين سنة 2018؛ ليست قائمة وهران كاملة ولا وضعها الحالي.',
             'الرموز مطبوعة في مؤشر 1985 فقط، لا في ملحقي الدوائر؛ جسور الهوية ومواءمة المقرين قراءات وكيل معلقة المراجعة المستقلة.', '',
             '| الرمز المشاهد في مؤشر 1985 | اسم المؤشر المقروء | اسم ملحقي 1991/2018 | مقر 1991 | مقر 2018 | المقارنة |',
             '|---|---|---|---|---|---|']
    for c in report['comparisons']:
        status = 'مجموعة مختلفة في المشاهدتين' if c['relationship'] == 'different_observed_group' else 'نفس المجموعة وفق المواءمة الصريحة'
        lines.append(f"| {c['code_printed_in_1985_index']} | {c['index_name_printed']} | {c['annex_1991_member_printed']} / {c['annex_2018_member_printed']} | {c['before_seat_printed']} | {c['after_seat_printed']} | {status} |")
    lines += ['', '## نطاق ما ثبت وما لم يثبت', '',
              '- Misserghin: اختلاف واحد بين مجموعتي الانتماء المشاهدتين، لا إثبات لتاريخ أول نقل أو نفي تعديلات وسيطة.',
              '- خمسة أعضاء في نفس المجموعة وفق مواءمة المقرين الصريحة؛ اختلاف BOUTLETIS / Boutlelis محفوظ، لا قاعدة ألياس عامة.',
              '- 20 عضواً من حزمة 1991 لم يُعد تعدادهم في الخلايا المعدودة سنة 2018. لا نسخ آلي لهم من علامات «دون تغيير» الثلاث.',
              '- جميع حقول الدائرة لهذه الرموز الستة null في المرجع المجمد، ولم تتغير. لا إضافة إلى نطاق الحقول الـ539 أو سجل الحزم الـ39.', '',
              '## فروق قراءة المؤشر عن الإصدار المجمد', '',
              'هذه قراءة بصرية جديدة لمؤشر 1985، لا اعتماد مستقل لنصه أو لهويات الأعضاء. الفروق التالية مرشحات مراجعة فقط، لا تصحيح صامت للاسم:', '']
    for c in report['comparisons']:
        if c['index_vs_frozen_name_literal_difference']:
            lines.append(f"- `{c['code_printed_in_1985_index']}`: في الإصدار **{c['frozen_reference_name']}**، وفي قراءة الصورة **{c['index_name_printed']}**.")
    lines += ['', '## الأدلة', '']
    for key, source in report['sources'].items():
        lines.append(f"- {key}: [الصورة](../../../{source['evidence_image']}) — PDF ص{source['pdf_page']}، المطبوعة {source['printed_page']}؛ بصمة الملف والصورة في JSON.")
    lines += ['', 'سلسلة التعديلات غير مكتملة؛ المراجعة المستقلة معلقة؛ لا قبول حالي ولا ترقيات حقول.', '']
    files = {'report.json': encode(report), 'REPORT.md': '\n'.join(lines).encode()}
    files['SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return report, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    for name, data in files.items():
        dest = ROOT / DEST / name
        if args.check:
            if not dest.exists() or dest.read_bytes() != data:
                raise SystemExit(f'Stale Oran comparison artifact: {name}')
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
