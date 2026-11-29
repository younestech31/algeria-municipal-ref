#!/usr/bin/env python3
"""Compare three bounded Tlemcen memberships and separate index-code witnesses.

1991/2025/2026 annex observations are NOT a certified temporal chain. The 1985 and
2026 index codes stay separate: this tool assigns no codes to 2025 cells, makes
no release corrections, and cannot approve its own evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = Path('extraction/tlemcen-1991-2025-2026-observations.json')
AMENDMENTS = Path('extraction/daira-amendment-observations.json')
REFERENCE = Path('releases/2026.1/reference.json')
AUDIT = Path('validation/daira-review/report.json')
DEST = Path('analysis/daira-continuity/tlemcen-timeline')


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(spec, amendments, reference, audit, root=ROOT):
    if (spec['status'] != 'agent_tlemcen_timeline_observations_only' or spec['release_eligible'] is not False or
            spec['chain_complete'] is not False or spec['independent_review_pending'] is not True or
            spec['current_assignment_grade'] is not None):
        raise ValueError('Historical timeline is pending-only evidence, not current approval')
    anchors = {'annex_1991': ('data/raw/1991/F1991041.pdf', 10, 1300),
               'annex_2025': ('data/raw/2025/F2025015.pdf', 6, 6),
               'annex_2026_tlemcen': ('data/raw/2026/F2026052.pdf', 12, 12),
               'annex_2026_el_aricha': ('data/raw/2026/F2026052.pdf', 15, 15),
               'index_1985': ('data/raw/1985/F1985044.pdf', 14, 1058),
               'index_2026_tlemcen': ('data/raw/2026/F2026058.pdf', 16, 16),
               'index_2026_el_aricha': ('data/raw/2026/F2026058.pdf', 22, 22)}
    if set(spec['sources']) != set(anchors):
        raise ValueError('Timeline must retain all seven observed source-page witnesses')
    for key, source in spec['sources'].items():
        if (source['file'], source['pdf_page'], source['printed_page']) != anchors[key]:
            raise ValueError('Source must retain the observed PDF/printed-page pair')
        if (sha((root / source['file']).read_bytes()) != source['sha256'] or
                sha((root / source['evidence_image']).read_bytes()) != source['evidence_sha256']):
            raise ValueError('Source/image hash mismatch')
    before = spec['before_cell']
    old_source = spec['sources'][before['source']]
    if (old_source['file'] != 'data/raw/1991/F1991041.pdf' or old_source['pdf_page'] != 10 or
            old_source['printed_page'] != 1300 or before['locator'] != 'wilaya:13/left-column/row:6' or
            before['wilaya_code_printed'] != '13'):
        raise ValueError('Wrong reviewed 1991 cell witness')
    pair = spec['seat_correspondence']
    if (pair['before_seat_printed'] != before['seat_printed'] or pair['after_seat_printed'] != 'Sebdou' or
            pair['method'] != 'explicit_agent_literal_witness'):
        raise ValueError('Seat correspondence must preserve the explicit observed literals')
    if (amendments['release_eligible'] is not False or amendments['chain_complete'] is not False or
            amendments['independent_review_pending'] is not True):
        raise ValueError('Amendment observations must remain pending')
    selected = [a for a in amendments['observations'] if a['instrument'] == '25-87']
    if len(selected) != 1 or selected[0]['classification'] != 'annex_amendment':
        raise ValueError('Expected one 25-87 annex observation')
    amendment = selected[0]
    source = spec['sources']['annex_2025']
    if (source['file'] != amendment['source_file'] or source['sha256'] != amendment['source_sha256'] or
            source['pdf_page'] != 6 or source['printed_page'] != 6):
        raise ValueError('2025 source must retain the reviewed page')
    members_2025, markers = {}, []
    for number, row in enumerate(amendment['annex_rows'], 1):
        if row['wilaya_code_printed'] != '13' or row['pdf_page'] != 6:
            raise ValueError('Foreign 2025 wilaya/page')
        if row['kind'] == 'unchanged_marker':
            if row['members_printed'] or not row['marker_printed']:
                raise ValueError('Do not enumerate unchanged markers')
            markers.append(row)
        elif row['kind'] == 'literal_members':
            if not row['members_printed']:
                raise ValueError('Empty literal 2025 cell')
            for name in row['members_printed']:
                if name in members_2025:
                    raise ValueError('Duplicate 2025 member')
                members_2025[name] = (number, row)
        else:
            raise ValueError('Unknown 2025 row kind')
    witnesses = spec['member_witnesses']
    names = [w['name_printed_in_all_selected_sources'] for w in witnesses]
    codes = [w['index_2026']['code_printed'] for w in witnesses]
    if (len(names) != 3 or len(set(names)) != 3 or len(set(codes)) != 3 or
            len(set(before['members_printed'])) != len(before['members_printed']) or
            set(names) != set(before['members_printed']) or set(names) != set(members_2025)):
        raise ValueError('Witnesses must cover exactly the selected prior cell and later literal members')
    if audit['reference_sha256'] != sha((root / REFERENCE).read_bytes()):
        raise ValueError('Prior audit does not bind the immutable reference')
    comparisons = []
    for witness in witnesses:
        name = witness['name_printed_in_all_selected_sources']
        if witness['identity_status'] != 'agent_exact_literal_witness_independent_review_pending':
            raise ValueError('No independent or fuzzy identity acceptance')
        code = witness['index_2026']['code_printed']
        commune = reference['communes'][code]
        for year, index_key in [(1985, 'index_1985'), (2026, 'index_2026')]:
            observed = witness[index_key]
            source = spec['sources'][observed['source']]
            stage = next(e for e in commune['history'] if e['year'] == year)
            observed_code = observed['code_printed']
            if (stage['code']['value'] != observed_code or stage['name_fr']['value'] != name or
                    observed['locator'] != f'commune:{observed_code}' or
                    not any(b['file'] == source['file'] and b['page'] == source['pdf_page'] and
                            b['locator'] == observed['locator'] for b in stage['code']['basis'])):
                raise ValueError('Code/name witness must match its own indexed stage, not a current code copied backward')
        packet_basis = witness['packet_2026']
        if packet_basis['code'] != code:
            raise ValueError('2026 packet/code mismatch')
        packet = json.loads((root / packet_basis['file']).read_bytes())
        if (packet['packet_id'] != packet_basis['packet_id'] or packet['source']['year'] != 2026 or
                packet['independent_review_pending'] is not True):
            raise ValueError('Expected a pending 2026 packet')
        groups = [g for g in packet['groups'] if g['table_row'] == packet_basis['table_row'] and
                  any(c['code'] == code and c['name_printed'] == name for c in g['communes'])]
        if len(groups) != 1:
            raise ValueError('No exact 2026 packet cell/member witness')
        group = groups[0]
        cell_basis = group.get('basis', packet['source'])
        source_key = 'annex_2026_tlemcen' if code[:2] == '13' else 'annex_2026_el_aricha'
        source = spec['sources'][source_key]
        if (packet['source']['file'] != source['file'] or cell_basis['pdf_page'] != source['pdf_page'] or
                cell_basis['printed_page'] != source['printed_page'] or cell_basis['evidence_image'] != source['evidence_image']):
            raise ValueError('2026 cell must retain group-specific source/page/image')
        number, row = members_2025[name]
        if {c['name_printed'] for c in group['communes']} != set(row['members_printed']):
            raise ValueError('The bounded 2025/2026 membership-set comparison changed; review explicitly')
        prior = [r for r in audit['comparisons'] if r['packet_id'] == packet['packet_id'] and r['code'] == code]
        if (len(prior) != 1 or prior[0]['reviewed_seat'] != group['seat_printed'] or
                prior[0]['pdf_page'] != source['pdf_page']):
            raise ValueError('Timeline must reconcile with the existing 539-field agent comparison')
        comparisons.append({'name_printed': name, 'annex_1991_seat': before['seat_printed'],
                            'annex_2025_seat': row['seat_printed'], 'annex_2025_row': number,
                            'annex_2026_seat': group['seat_printed'], 'annex_2026_source': source_key,
                            'annex_2026_locator': cell_basis['locator'],
                            'observed_1991_to_2025': 'same_corresponding_group' if row['seat_printed'] == pair['after_seat_printed'] else 'different_observed_group',
                            'observed_2025_to_2026': 'same_literal_seat_and_member_set' if row['seat_printed'] == group['seat_printed'] else 'different_literal_seat',
                            'index_code_witnesses': {'1985': witness['index_1985'], '2026': witness['index_2026']},
                            'frozen_reference_code': code, 'frozen_daira': commune['daira'],
                            'existing_agent_outcome': prior[0]['outcome'],
                            'identity_status': witness['identity_status']})
    return {'schema_version': '1.0', 'status': 'bounded_historical_timeline_only', 'release_eligible': False,
            'chain_complete': False, 'independent_review_pending': True, 'current_assignment_grade': None,
            'sources': spec['sources'], 'limitations': spec['limitations'],
            'summary': {'members_compared': len(comparisons),
                        'different_observed_1991_2025_group': sum(r['observed_1991_to_2025'] == 'different_observed_group' for r in comparisons),
                        'same_observed_2025_2026_seat_and_members': sum(r['observed_2025_to_2026'] == 'same_literal_seat_and_member_set' for r in comparisons),
                        'different_index_code_1985_2026': sum(r['index_code_witnesses']['1985']['code_printed'] != r['index_code_witnesses']['2026']['code_printed'] for r in comparisons),
                        'existing_agent_conflicts_referenced': sum(r['existing_agent_outcome'] == 'assignment_conflict' for r in comparisons),
                        'new_active_conflicts_added': 0, 'current_promotions': 0,
                        'unchanged_markers_not_expanded': len(markers), 'codes_assigned_to_2025_annex': 0},
            'comparisons': comparisons, 'unexpanded_markers': markers}


def build(root=ROOT):
    root = Path(root)
    spec, amendments, reference, audit = [json.loads((root / p).read_bytes()) for p in [SPEC, AMENDMENTS, REFERENCE, AUDIT]]
    report = compare(spec, amendments, reference, audit, root)
    paths = [SPEC, AMENDMENTS, REFERENCE, AUDIT, Path('tools/compare_tlemcen_timeline.py')]
    paths += [Path(w['packet_2026']['file']) for w in spec['member_witnesses']]
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in paths}
    lines = ['# سبدو والعريشة والقور: مشاهدات 1991 ← 2025 ← 2026', '',
             'مقارنة ثلاثة أعضاء فقط، لا قائمة تلمسان كاملة ولا شهادة باستمرارية السريان أو تاريخ أول نقل.',
             'رموز المؤشر أدلة منفصلة من 1985 و2026، وليست رموزاً مطبوعة في ملحق 2025.', '',
             '| العضو | مقر 1991 | مقر 2025 | مقر 2026 | رمز المؤشر 1985 | رمز المؤشر 2026 | حقل الدائرة المجمد |',
             '|---|---|---|---|---|---|---|']
    for row in report['comparisons']:
        lines.append(f"| {row['name_printed']} | {row['annex_1991_seat']} | {row['annex_2025_seat']} | {row['annex_2026_seat']} | {row['index_code_witnesses']['1985']['code_printed']} | {row['index_code_witnesses']['2026']['code_printed']} | {row['frozen_daira']['value']} |")
    lines += ['', '## حدود النتيجة', '',
              '- SEBDOU في 1991 تضم Sebdou وEl Gor وEl Aricha. في صفوف 2025: Sebdou منفردة، وEl Aricha مع El Gor؛ اختلافا مجموعة مشاهدان، لا تأريخ لأول نقل.',
              '- خليتا 2026 تعيدان هاتين المجموعتين ضمن ولايتي تلمسان والعريشة؛ ثبات المقر والعضوية في المشاهدتين ليس شهادة بعدم وجود تعديل بينهما.',
              '- رمز العريشة 1332 في الشاهد القديم و6301 في الأحدث؛ والقور 1310 ثم 6302. هذا تغير رمز مؤشر لا نقل دائرة إضافي أو تاريخ سريان مستنبط. 1335 باقٍ في شاهدي المؤشر.',
              '- الأسماء والرموز مطبوعة في صفحات المؤشر المشار إليها. لا ننسخ رموز 2026 إلى خلية 2025 ولا ننسب للملاحق رموزاً لا تطبعها.',
              '- تعارض القور 6302 مع Sidi Djillali المجمدة موجود أصلاً ضمن الـ283؛ ليس تعارضاً إضافياً. حقول الإصدار ودرجة jo لم تتغير ولم تعتمد مستقلاً.',
              '- علامات «دون تغيير» الثلاث في 2025 غير موسعة، وبقية تلمسان خارج هذه المقارنة.', '', '## الأدلة', '']
    for key, source in spec['sources'].items():
        lines.append(f"- {key}: [الصورة](../../../{source['evidence_image']}) — PDF ص{source['pdf_page']} / المطبوعة {source['printed_page']}؛ البصمات في JSON.")
    lines += ['', 'المراجعة المستقلة وسلسلة التعديلات معلقتان. نطاق الحقول الـ539 ونتيجته 283 تعارضاً +256 توافقاً لا يتغيران. الإنتاج محجوب؛ صفر ترقيات.', '']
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
                raise SystemExit(f'Stale bounded Tlemcen timeline: {name}')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
