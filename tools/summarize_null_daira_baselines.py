#!/usr/bin/env python3
"""Validate code-free historical cells for Tizi Ouzou/Setif; never fill nulls.

Printed wilaya headings are the only codes permitted in these observations.
Aggregate historical/current counts do not establish commune identities.
"""
import argparse
import csv
import io
import json
from pathlib import Path

from jsonschema import Draft202012Validator

try:
    from review_planning_common import ROOT, encode, sha, with_checksums, publish
    from diff_releases import load_release
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, encode, sha, with_checksums, publish
    from tools.diff_releases import load_release

INPUT = Path('extraction/tizi-setif-1991-observations.json')
SCHEMA = Path('schemas/daira-historical-null-baseline.schema.json')
DEST = Path('analysis/daira-continuity/tizi-setif-baselines')
SOURCES = {
    '1991-p11': ('data/raw/1991/F1991041.pdf', 11, 1301, 'evidence/dairas/continuity/F1991041-p11.png'),
    '1991-p12': ('data/raw/1991/F1991041.pdf', 12, 1302, 'evidence/dairas/continuity/F1991041-p12.png'),
    '1991-p14': ('data/raw/1991/F1991041.pdf', 14, 1304, 'evidence/dairas/continuity/F1991041-p14.png'),
    '2021-p9': ('data/raw/2021/F2021038.pdf', 9, 9, 'evidence/dairas/identity-research/F2021038-p09.png'),
    '2026-p13': ('data/raw/2026/F2026052.pdf', 13, 13, 'evidence/dairas/batch-2026/F2026052-p13.png'),
}
MARKERS = [
    ('21-198-p9-tebessa-mascara', '21-198', '2021-p9', ['15', '19'],
     'Sans changement de la wilaya de Tébessa à la wilaya de Mascara'),
    ('26-253-p13-tizi-alger', '26-253', '2026-p13', ['15'],
     'sans changement de la wilaya de Tizi-Ouzou à la wilaya d’Alger'),
    ('26-253-p13-jijel-constantine', '26-253', '2026-p13', ['19'],
     'sans changement de la wilaya de Jijel à la wilaya de Constantine'),
]


def summarize(document, reference, root=ROOT):
    schema = json.loads((root / SCHEMA).read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(document)
    if set(document['sources']) != set(SOURCES):
        raise ValueError('Expected exactly the five reviewed source-page witnesses')
    for source_id, expected in SOURCES.items():
        source = document['sources'][source_id]
        if tuple(source[k] for k in ('file', 'pdf_page', 'printed_page', 'evidence_image')) != expected:
            raise ValueError('Source page/printed-page/image pairing changed')
        for path_key, digest_key in [('file', 'sha256'), ('evidence_image', 'evidence_sha256')]:
            if sha((root / source[path_key]).read_bytes()) != source[digest_key]:
                raise ValueError('Source PDF or evidence image changed')
    if [w['wilaya_code_printed'] for w in document['wilayas']] != ['15', '19']:
        raise ValueError('Only the two selected historical annex headings belong here')
    rows, summaries = [], []
    for wilaya in document['wilayas']:
        code = wilaya['wilaya_code_printed']
        groups = wilaya['groups']
        if wilaya['wilaya_name_printed'] != {'15': 'TIZI OUZOU', '19': 'SETIF'}[code]:
            raise ValueError('Printed heading number/name mismatch')
        expected_cells, expected_members = {'15': (21, 67), '19': (20, 60)}[code]
        if [g['row_in_wilaya'] for g in groups] != list(range(1, expected_cells + 1)):
            raise ValueError('Historical cells must remain unique, complete and consecutively numbered')
        seen_members, seen_seats = set(), set()
        for group in groups:
            row = group['row_in_wilaya']
            if code == '15':
                expected_source, expected_column, page_row = ('1991-p11', 'right', row) if row <= 10 else ('1991-p12', 'left', row - 10)
            else:
                expected_source, expected_column, page_row = '1991-p14', 'left' if row <= 10 else 'right', (row - 1) % 10 + 1
            if (group['source_id'], group['column'], group['row_on_page']) != (expected_source, expected_column, page_row):
                raise ValueError('Lost column boundary or Tizi Ouzou continuation-page location')
            if group['seat_printed'] in seen_seats:
                raise ValueError('Duplicate historical seat cell')
            seen_seats.add(group['seat_printed'])
            for ordinal, member in enumerate(group['members_printed'], 1):
                if member in seen_members:
                    raise ValueError('Duplicate historical member within a wilaya')
                seen_members.add(member)
                rows.append({'wilaya_code_printed': code, 'wilaya_name_printed': wilaya['wilaya_name_printed'],
                    'row_in_wilaya': row, 'row_on_page': page_row, 'column': expected_column,
                    'member_ordinal_in_cell': ordinal, 'seat_printed': group['seat_printed'],
                    'member_printed': member, 'source': document['sources'][expected_source],
                    'identity_crosswalk_status': 'not_attempted', 'current_assignment_grade': None,
                    'independent_review_pending': True, 'release_eligible': False})
        if len(seen_members) != expected_members:
            raise ValueError('Incomplete historical member inventory')
        current = [c for c in reference['communes'].values() if c['wilaya_code']['value'] == code]
        nulls = sum(c['daira'] is None for c in current)
        if nulls != expected_members or len(current) != expected_members:
            raise ValueError('Frozen priority scope changed; do not infer a new code crosswalk')
        summaries.append({'wilaya_code_printed': code, 'historical_cells': len(groups),
            'historical_members_not_code_bound': len(seen_members),
            'frozen_current_null_fields_context_only': nulls,
            'individual_historical_to_current_identities_proven': 0,
            'continuity_certified': False, 'nulls_filled': 0})
    markers = document['later_markers']
    actual = [(m['marker_id'], m['instrument'], m['source_id'], m['selected_wilayas_within_printed_range'], m['marker_printed']) for m in markers]
    if actual != MARKERS:
        raise ValueError('Changed or missing selected unchanged-range marker')
    for note in document['literal_reading_notes']:
        groups = next(w['groups'] for w in document['wilayas'] if w['wilaya_code_printed'] == note['wilaya_code_printed'])
        if note['row_in_wilaya'] > len(groups):
            raise ValueError('Literal-reading note points outside the observed cells')
    # Preserve prominent scan differences instead of repairing them to an index.
    if (document['wilayas'][0]['groups'][15]['seat_printed'] != 'BENNI YENNI' or
            document['wilayas'][1]['groups'][12]['seat_printed'] != 'GUIDJEL' or
            document['wilayas'][1]['groups'][12]['members_printed'] != ['Guijel', 'Ouled Sabor']):
        raise ValueError('Do not silently normalize distinct printed seat/member literals')
    return {'schema_version': '1.0', 'status': 'historical_acquisition_context_only',
        'release_eligible': False, 'chain_complete': False, 'independent_review_pending': True,
        'current_assignment_grade': None, 'code_bindings_attempted': 0, 'current_promotions': 0,
        'summary': {'historical_wilayas': 2, 'historical_cells': sum(len(w['groups']) for w in document['wilayas']),
                    'historical_members_not_code_bound': len(rows), 'later_markers_not_expanded': len(markers),
                    'unique_pdf_files': len({s['file'] for s in document['sources'].values()}),
                    'source_page_witnesses': len(document['sources']), 'nulls_filled': 0,
                    'active_539_tasks_added': 0, 'independent_reviews_completed': 0},
        'wilaya_summaries': summaries, 'sources': document['sources'], 'members': rows,
        'later_markers_not_expanded': markers, 'literal_reading_notes': document['literal_reading_notes'],
        'next_required_evidence': [
            {'wilaya_code_printed': w, 'index_identity_crosswalk': 'pending_for_every_historical_member',
             '1991_to_2021_amendments_and_rectifications': 'not_certified',
             '2021_to_2026_amendments_and_rectifications': 'not_certified',
             'independent_source_and_identity_review': 'pending'} for w in ('15', '19')],
        'limitations': document['limitations']}


def build(root=ROOT):
    manifest, reference = load_release(root / 'releases/2026.1')
    report = summarize(json.loads((root / INPUT).read_bytes()), reference, root)
    report['reference_sha256'] = manifest['reference_sha256']
    paths = [INPUT, SCHEMA, Path('releases/2026.1/reference.json'), Path('tools/summarize_null_daira_baselines.py'),
             Path('tools/review_planning_common.py')]
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in paths}
    output = io.StringIO(newline='')
    columns = ['wilaya_code_printed', 'row_in_wilaya', 'row_on_page', 'column', 'member_ordinal_in_cell',
               'seat_printed', 'member_printed', 'source_file', 'pdf_page', 'printed_page', 'evidence_image']
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    for row in report['members']:
        writer.writerow({**{k: row[k] for k in columns if k in row}, 'source_file': row['source']['file'],
                         **{k: row['source'][k] for k in ('pdf_page', 'printed_page', 'evidence_image')}})
    lines = ['# تيزي وزو وسطيف: خلايا1991 التاريخية — بلا ربط رموز أو قبول حالي', '',
        '**41 خلية /127 عضواً تاريخياً**: تيزي وزو21/67 وسطيف20/60، من ثلاث صفحات أصلية.',
        'هذه قراءات الوكيل فقط. لا تعني توثيق127 إسناداً حالياً، ولا ملء أي حقل null.', '',
        '## خلايا المصدر وحدود الاستكمال', '',
        '| الولاية المطبوعة | الصف ضمن الولاية | المقر المطبوع | جميع الأعضاء بالترتيب | PDF / مطبوعة | العمود / صف الصفحة |',
        '|---|---|---|---|---|---|']
    document = json.loads((root / INPUT).read_bytes())
    for w in document['wilayas']:
        for g in w['groups']:
            s = document['sources'][g['source_id']]
            lines.append(f"| {w['wilaya_code_printed']} | {g['row_in_wilaya']} | {g['seat_printed']} | {'؛ '.join(g['members_printed'])} | {s['pdf_page']} / {s['printed_page']} | {g['column']} / {g['row_on_page']} |")
    lines += ['', '## علامات لاحقة لا نوسعها', '']
    for marker in report['later_markers_not_expanded']:
        s = report['sources'][marker['source_id']]
        lines.append(f"- {marker['instrument']}، PDF{s['pdf_page']}: «{marker['marker_printed']}»؛ سياق للولاية/الولايات {', '.join(marker['selected_wilayas_within_printed_range'])} فقط. بلا تعداد أعضاء.")
    lines += ['', 'علامة2021 تقع بعد جدول تامنغست؛ لا يُنقل أعضاء ذلك الجدول إلى العلامة. علامتا2026 قبل/بعد جدول الجلفة؛ لا تنسب أعضاء الجلفة إلى تيزي وزو أو سطيف.',
        'لا نربط خلايا1991 بهذه العلامات كسلسلة مثبتة، ولا نحول غياب تعديل مكتشف إلى شهادة عدم وجود تعديلات.', '',
        '## المواضع الحساسة', '',
        '- تيزي وزو: الصفوف1–10 في PDF11/1301 يميناً، والصفوف11–21 في PDF12/1302 يساراً. العمود الأيسر ص11 لتيارت، والأيمن ص12 للجزائر، وخارج هذا الاستخراج.',
        '- سطيف: الصفوف1–10 يسار PDF14/1304 والصفوف11–20 يمينها؛ لا تخلط ترتيب العمودين.',
        '- المقر BENNI YENNI والعضو Béni Yenni محفوظان مختلفين؛ والمقر GUIDJEL والعضو Guijel محفوظان دون إصلاح صامت.',
        '- Aghni Goughrane وTizi N’talata وBouzeguène قراءات حرفية لا قواعد تطبيع أسماء أو جسور هوية.', '',
        '## ما أُنجز وما لم ينجز', '',
        '- اكتساب تاريخي مقيد: خلايا كاملة وأعضاء مرتبين وصفحات وصور وبصمات. JSON وCSV لا يحملان أي رمز بلدية.',
        '- عدد null الحالي67 و60 سياق لترتيب البحث فقط؛ تطابق العدد لا يثبت أن كل عضو تاريخي طابق رمزاً حالياً.',
        '- لا يزال مطلوباً ربط الهوية بالمؤشرات وتاريخ الرمز، وتتبع التعديلات والاستدراكات بين1991 و2021 ثم2026، ومراجعة مستقلة.',
        '- لا تغيير لنطاق539 مهمة حالية أو26 مهمة وهران تاريخية أو39 حزمة أو2026.1 أو حجب الإنتاج. صفر ترقيات وصفر null مملوء.', '',
        '## الأدلة وإعادة الإنتاج', '']
    for source_id, s in report['sources'].items():
        lines.append(f"- {source_id}: [{s['evidence_image'].split('/')[-1]}](../../../{s['evidence_image']})؛ PDF{s['pdf_page']} / المطبوعة{s['printed_page']}، والبصمتان في JSON.")
    lines += ['', '```sh', 'python tools/summarize_null_daira_baselines.py --check',
              '(cd analysis/daira-continuity/tizi-setif-baselines && sha256sum -c SHA256SUMS)', '```', '',
              '[قائمة اكتساب المصادر](../../null-daira-backlog/REPORT.md) · [الفجوات القانونية](../RESEARCH_GAPS.md)', '']
    return report, with_checksums({'report.json': encode(report), 'members.code-free.csv': output.getvalue().encode(),
                                  'REPORT.md': '\n'.join(lines).encode()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    publish(files, ROOT / DEST, args.check)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
