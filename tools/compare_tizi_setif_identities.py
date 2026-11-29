#!/usr/bin/env python3
"""Pending-only explicit historical identity proposals, never current assignments.

No name normalization, fuzzy matching, pairing by elimination, alias generation,
release writing, or acceptance. Frozen-name differences are separate readings.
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
    import summarize_null_daira_baselines as historical
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, encode, sha, with_checksums, publish
    from tools.diff_releases import load_release
    from tools import summarize_null_daira_baselines as historical

INPUT = Path('extraction/tizi-setif-1985-1991-identity-witnesses.json')
SCHEMA = Path('schemas/daira-historical-identity-proposals.schema.json')
SEARCH = Path('extraction/tizi-setif-identity-source-search.json')
DEST = Path('analysis/daira-continuity/tizi-setif-identities')
UNBOUND_NAMES = {'15': {'Aït Yahia Moussa'}, '19': {'Guellal', 'Beni Oussine', 'Hammam Sokhna'}}
UNBOUND_CODES = ['1556', '1932', '1948', '1953']


def member_key(row):
    return row['wilaya_code_printed'], row['annex_row_in_wilaya'], row['annex_member_ordinal']


def compare(spec, baseline, reference, root=ROOT):
    schema = json.loads((root / SCHEMA).read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(spec)
    # Revalidate source images, full-cell boundaries and non-expanded markers.
    historical.summarize(baseline, reference, root)
    source_anchors = {f'index-1985-p{page}': ('data/raw/1985/F1985044.pdf', page, 1044 + page,
                         f'evidence/dairas/continuity/F1985044-p{page:02d}.png') for page in (8, 15, 16, 17, 18)}
    if set(spec['sources']) != set(source_anchors):
        raise ValueError('All five observed index title/table pages are required')
    for key, source in spec['sources'].items():
        if tuple(source[k] for k in ('file', 'pdf_page', 'printed_page', 'evidence_image')) != source_anchors[key]:
            raise ValueError('Index page, printed page or image substituted')
        if (sha((root / source['file']).read_bytes()) != source['sha256'] or
                sha((root / source['evidence_image']).read_bytes()) != source['evidence_sha256']):
            raise ValueError('Index PDF or image checksum changed')
    expected_codes = [f'{wilaya}{n:02d}' for wilaya, count in [('15', 67), ('19', 60)] for n in range(1, count + 1)]
    index_rows = spec['index_rows']
    if [row['code_printed'] for row in index_rows] != expected_codes:
        raise ValueError('Index must retain every printed code once in observed row order')
    index = {}
    frozen_differences = []
    for row in index_rows:
        code, w = row['code_printed'], row['wilaya_code_printed']
        n = int(code[2:])
        if code[:2] != w or row['row_in_wilaya'] != n:
            raise ValueError('Index code/heading/row mismatch')
        if w == '15':
            page, ordinal = (15, n) if n <= 44 else (16, n - 44)
        else:
            page, ordinal = (17, n) if n <= 26 else (18, n - 26)
        column = 'right' if page in (15, 17) else 'left'
        location = 'upper-table' if page in (16, 18) else 'lower-table' if page == 17 else 'full-column-table'
        if (row['source_id'], row['row_on_page'], row['column'], row['table_location']) != (f'index-1985-p{page}', ordinal, column, location):
            raise ValueError('Lost index continuation or table-column boundary')
        # The historical stage, not a modern same-looking name/code, locates the frozen comparison.
        candidates = [(c, h) for c in reference['communes'].values() for h in c['history']
                      if h['year'] == 1985 and h['code']['value'] == code and h['wilaya_code']['value'] == w]
        if len(candidates) != 1:
            raise ValueError('Ambiguous/missing frozen 1985 stage')
        commune, stage = candidates[0]
        if commune['daira'] is not None or stage['name_fr']['grade'] != 'jo':
            raise ValueError('This comparison is scoped to excluded daira fields with a frozen primary index basis')
        bases = stage['name_fr']['basis']
        if not any(b.get('file') == 'data/raw/1985/F1985044.pdf' and page in b.get('pages', []) for b in bases):
            raise ValueError('Frozen 1985 name must refer to this original PDF page/range')
        frozen = stage['name_fr']['value']
        compared = {**row, 'source': spec['sources'][row['source_id']],
                    'frozen_1985_name_literal': frozen,
                    'frozen_name_comparison': 'same_literal' if frozen == row['commune_name_printed'] else 'different_literal_not_applied'}
        index[code] = compared
        if frozen != row['commune_name_printed']:
            frozen_differences.append(compared)
    members = {(w['wilaya_code_printed'], g['row_in_wilaya'], ordinal):
               {'member': member, 'seat': g['seat_printed'], 'source': baseline['sources'][g['source_id']],
                'column': g['column'], 'row_on_page': g['row_on_page']}
               for w in baseline['wilayas'] for g in w['groups']
               for ordinal, member in enumerate(g['members_printed'], 1)}
    used_members, used_codes, proposals, unresolved = set(), set(), [], []
    for witness in spec['identity_proposals']:
        key, code = member_key(witness), witness['index_code_printed']
        if key not in members or members[key]['member'] != witness['annex_member_printed']:
            raise ValueError('Proposed annex identity must preserve the observed cell member/ordinal')
        if key in used_members or code in used_codes or code not in index or key[0] != index[code]['wilaya_code_printed']:
            raise ValueError('Duplicate, unknown or cross-wilaya proposed identity')
        if (witness['index_commune_name_printed'] != index[code]['commune_name_printed'] or
                code in UNBOUND_CODES or witness['annex_member_printed'] in UNBOUND_NAMES[key[0]]):
            raise ValueError('Do not invent a missing material rename bridge or silently repair an index literal')
        used_members.add(key)
        used_codes.add(code)
        proposals.append({**witness, 'index_witness': index[code],
            'annex_seat_printed': members[key]['seat'], 'annex_source': members[key]['source'],
            'annex_column': members[key]['column'], 'annex_row_on_page': members[key]['row_on_page'],
            'literal_relationship': 'same_literal' if witness['annex_member_printed'] == witness['index_commune_name_printed'] else 'distinct_literal_explicit_proposal',
            'identity_status': 'agent_proposal_independent_review_pending',
            'accepted_identity': False, 'release_eligible': False, 'current_assignment_grade': None})
    for row in spec['unresolved_annex_members']:
        key = member_key(row)
        if key not in members or key in used_members or row['annex_member_printed'] != members[key]['member']:
            raise ValueError('Missing, duplicate or changed unresolved historical member')
        used_members.add(key)
        unresolved.append({**row, 'annex_seat_printed': members[key]['seat'],
                           'annex_source': members[key]['source'], 'index_code_printed': None})
    if (used_members != set(members) or spec['unpaired_index_codes_not_assigned'] != UNBOUND_CODES or
            set(index) - used_codes != set(UNBOUND_CODES)):
        raise ValueError('Every historical member must be proposed once or explicitly unresolved; no elimination pairing')
    for w, names in UNBOUND_NAMES.items():
        if {u['annex_member_printed'] for u in unresolved if u['wilaya_code_printed'] == w} != names:
            raise ValueError('Materially different historical names must stay unresolved')
    requests = [{'wilaya_code_printed': w,
        'unresolved_1991_names_not_code_bound': sorted(UNBOUND_NAMES[w]),
        'unpaired_1985_index_rows_not_assigned': [index[c] for c in UNBOUND_CODES if c.startswith(w)],
        'requirement': 'Acquire an explicit primary rename/identity instrument and independently review it. These are two unpaired sets, NOT an inferred mapping.',
        'status': 'primary_identity_evidence_pending', 'release_eligible': False} for w in ('15', '19')]
    return {'schema_version': '1.0', 'status': 'unaccepted_historical_identity_proposals_only',
        'release_eligible': False, 'chain_complete': False, 'independent_review_pending': True,
        'current_assignment_grade': None, 'current_promotions': 0,
        'summary': {'index_rows_visually_observed': len(index_rows), 'historical_annex_members': len(members),
            'explicit_identity_proposals_not_accepted': len(proposals), 'unresolved_annex_members_without_codes': len(unresolved),
            'unpaired_index_rows_not_assigned': len(UNBOUND_CODES),
            'proposals_with_same_literal': sum(p['literal_relationship'] == 'same_literal' for p in proposals),
            'proposals_with_distinct_literals': sum(p['literal_relationship'] != 'same_literal' for p in proposals),
            'frozen_1985_name_literal_differences_not_applied': len(frozen_differences),
            'accepted_identities': 0, 'nulls_filled': 0, 'active_539_tasks_added': 0},
        'index_sources': spec['sources'], 'index_rows': list(index.values()), 'identity_proposals': proposals,
        'unresolved_annex_members': unresolved, 'primary_identity_source_requests': requests,
        'frozen_1985_literal_differences_not_applied': frozen_differences,
        'later_markers_not_expanded': baseline['later_markers'], 'limitations': spec['limitations']}


def validate_search(ledger):
    if (ledger['status'] != 'bounded_secondary_navigation_only' or ledger['release_eligible'] is not False or
            ledger['chain_complete'] is not False or ledger['independent_review_pending'] is not True or
            ledger['primary_identity_evidence_found'] is not False or ledger['repository'] != 'lexifina/algeria-law'):
        raise ValueError('Secondary navigation cannot supply a primary identity bridge')
    reviewed = 0
    total = 0
    for query in ledger['queries']:
        if (query['returned_count'] != len(query['results']) or query['total_count'] != query['returned_count'] or
                query['incomplete_results'] is not False):
            raise ValueError('Search counts/limitations changed; inspect the navigation ledger')
        total += len(query['results'])
        for result in query['results']:
            if result['primary_verified'] is not False:
                raise ValueError('Search hits are not primary gazette verification')
            if result['classification'] == 'reviewed_secondary_sectoral_reference_not_rename_bridge':
                reviewed += 1
                if result['git_blob_sha'] != 'c5027e731c6b9d2c2aba782fc5fe62ef60be1962':
                    raise ValueError('Only the explicitly read secondary article was screened')
            elif result['classification'] != 'unreviewed_secondary_search_hit_not_identity_evidence':
                raise ValueError('Unreviewed hits cannot be classified as legal evidence')
    if len(ledger['queries']) != 5 or total != 21 or reviewed != 1:
        raise ValueError('Expected the bounded five-query, one-article screen')
    return {'queries': 5, 'returned_result_entries': total, 'secondary_articles_read': reviewed,
            'unreviewed_result_entries': total - reviewed, 'new_primary_identity_bridges': 0}


def build(root=ROOT):
    manifest, reference = load_release(root / 'releases/2026.1')
    report = compare(json.loads((root / INPUT).read_bytes()), json.loads((root / historical.INPUT).read_bytes()), reference, root)
    report['reference_sha256'] = manifest['reference_sha256']
    search = json.loads((root / SEARCH).read_bytes())
    report['secondary_search_summary'] = validate_search(search)
    paths = [INPUT, SCHEMA, SEARCH, Path('extraction/daira-continuity-research.json'), historical.INPUT, historical.SCHEMA, Path('tools/compare_tizi_setif_identities.py'),
             Path('tools/summarize_null_daira_baselines.py'), Path('tools/review_planning_common.py'), Path('releases/2026.1/reference.json')]
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in paths}
    columns = ['wilaya_code_printed', 'annex_row_in_wilaya', 'annex_member_ordinal', 'annex_member_printed',
               'annex_seat_printed', 'index_1985_code_proposal_not_accepted', 'index_commune_name_printed', 'status']
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    all_rows = report['identity_proposals'] + report['unresolved_annex_members']
    for row in sorted(all_rows, key=member_key):
        writer.writerow({**{k: row[k] for k in columns if k in row},
            'index_1985_code_proposal_not_accepted': row.get('index_code_printed') or '',
            'status': row.get('identity_status', row.get('status'))})
    s = report['summary']
    lines = ['# تيزي وزو وسطيف: شواهد مؤشر1985 ومقترحات هوية لأعضاء1991', '',
        f"**127 صف مؤشر مقروء /123 اقتراح هوية غير مقبول /4 أعضاء دون ربط رموز في هذه اللقطة السابقة.**", '',
        'تحديث لاحق منفصل: [صور قراري تغيير الاسم](../cached-rename-bridges/REPORT.md) تضيف مقترحين غير مقبولين ليصبح الإجمالي125، مع بقاء اسمين دون ربط. هذه اللقطة الأصلية لا تُعاد كتابتها لقبول الهويات أو إغلاق فجواتها بأثر رجعي.', '',
        'مؤشر البلديات: القرار الوزاري المشترك المؤرخ22/06/1985، ج.ر44 المنشور23/10/1985؛ عنوانه ومادته الأولى في PDF8/1052.',
        '**عمود SIEGES في هذا المؤشر مقار البلديات، وليس مقار الدوائر.** لا نستخرج منه أي إسناد دائرة.',
        'كل رمز مقترح أدناه مطبوع في مؤشر1985، لا في ملحق الدوائر1991. جميع الروابط مقترحات للوكيل تحتاج مراجعة مستقلة.', '',
        '## أربع هويات لم نحسمها', '',
        'الجدولان التاليان يعرضان مجموعتين منفصلتين لكل ولاية، وليسا أزواج أسماء قديمة/جديدة. لا نربط بالباقي بعد المطابقة، ولا نستبدل سند تغيير الاسم بمصدر ثانوي.', '']
    for request in report['primary_identity_source_requests']:
        lines.append(f"### الولاية {request['wilaya_code_printed']}")
        lines.append('- أعضاء1991 بلا رموز: ' + '؛ '.join(request['unresolved_1991_names_not_code_bound']) + '.')
        lines.append('- صفوف مؤشر1985 غير مسندة لأي من هؤلاء: ' + '؛ '.join(f"{r['code_printed']} / {r['commune_name_printed']}" for r in request['unpaired_1985_index_rows_not_assigned']) + '.')
        lines.append('- المطلوب: نص أصلي صريح لتغيير الاسم/الهوية، ثم مراجعة مستقلة؛ لا نستنتج أن كل صف يقابل عضواً معيناً.\n')
    lines += ['## مقترحات الهوية الـ123', '',
        f"تطابق حرفي في{s['proposals_with_same_literal']} اقتراحاً، وصيغ حرفية مختلفة في{s['proposals_with_distinct_literals']} اقتراحاً صريحاً. حتى التطابق الحرفي ليس اعتماد هوية أو استمرارية قانونية.", '',
        '| الولاية | صف1991 | العضو1991 | الرمز في مؤشر1985 — مقترح فقط | اسم البلدية في مؤشر1985 | PDF / مطبوعة / صف1985 |',
        '|---|---|---|---|---|---|']
    for p in report['identity_proposals']:
        i = p['index_witness']; source = i['source']
        lines.append(f"| {p['wilaya_code_printed']} | {p['annex_row_in_wilaya']} | {p['annex_member_printed']} | {p['index_code_printed']} | {p['index_commune_name_printed']} | {source['pdf_page']} / {source['printed_page']} / {i['row_on_page']} |")
    lines += ['', '## فروق القراءة عن الأسماء المجمدة — لم تُطبّق', '',
        f"وجدت قراءة الوكيل{s['frozen_1985_name_literal_differences_not_applied']} فرقاً حرفياً عن أسماء مرحلة1985 المحفوظة. تشمل اختلافات التشكيل والتهجئة ومرشحات أخطاء الاستخراج؛ ليست كلها أحكام تصحيح، ولا تغير أي حقل جو أو اسم رسمي في الإصدار.", '',
        '| الرمز المطبوع1985 | الاسم المجمد لمرحلة1985 | قراءة الوكيل من الصورة | PDF / مطبوعة |', '|---|---|---|---|']
    for row in report['frozen_1985_literal_differences_not_applied']:
        source = row['source']
        lines.append(f"| {row['code_printed']} | {row['frozen_1985_name_literal']} | {row['commune_name_printed']} | {source['pdf_page']} / {source['printed_page']} |")
    lines += ['', '## بحث ثانوي محدود عن أسانيد الهوية', '',
        'خمسة استعلامات في lexifina/algeria-law أعادت21 مدخلاً؛ قرئت مقالة ثانوية واحدة وبقي20 مدخلاً دون قراءة. لا نص أولي جديد أو جسر هوية مكتسب.',
        'المقالة14-136/2014، المادة1 المنقولة ثانوياً، تذكر Guelal Boutaleb ضمن منشأة كهربائية. ليست هذه الإحالة سند تغيير اسم Guellal أو إسناد دائرة، ولا نزعم مراجعة كامل المرسوم أو العدد.',
        'استعلاما Oued Ksari وOum Ladioul لم يعيدا نتائج؛ هذا لا يثبت عدم وجود نص. نقص مادة ما قبل2002 والاستدراكات في المستودع مانع لتعميم البحث على الفترة1985–1991.',
        'بيانات النتائج وبصمات Git blob والتصنيفات في `extraction/tizi-setif-identity-source-search.json`؛ النتائج غير المقروءة ليست تعديلات أو أسانيد مقبولة.', '',
        '## الأدلة والحدود', '',
        '- تيزي وزو: الرموز1501–1544 في PDF15/1059 يميناً، و1545–1567 في PDF16/1060 أعلى اليسار.',
        '- سطيف: الرموز1901–1926 في PDF17/1061 أسفل اليمين، و1927–1960 في PDF18/1062 أعلى اليسار.',
        '- لا نقل من أعمدة تيارت/الجزائر/الجلفة/جيجل/سعيدة/سكيكدة المجاورة. محدد العمود والصف والبصمات في JSON.',
        '- لا نغير مشاهدات1991 الأصلية الخالية من الرموز أو قوالب قبول539/26 بإضافة مهام لهذه الهويات؛123 اقتراحاً لا تعني123 إسناداً حالياً معتمداً.',
        '- علامات2021/2026 الثلاث باقية دون توسيع؛ فحص التعديلات والاستدراكات والمراجعة المستقلة مطلوبان حتى بعد قبول هوية عضو تاريخي.',
        '-2026.1 محفوظ، وجميع1002 حقول daira الفارغة باقية، وصفر ترقيات. لا اقتراح تصحيح اسم مطبق ولا إصدار خلف أو API.', '',
        '## إعادة الإنتاج', '', '```sh', 'python tools/compare_tizi_setif_identities.py --check',
        '(cd analysis/daira-continuity/tizi-setif-identities && sha256sum -c SHA256SUMS)', '```', '',
        '[خلايا1991 الخالية من الرموز](../tizi-setif-baselines/REPORT.md) · [قائمة اكتساب المصادر](../../null-daira-backlog/REPORT.md)', '']
    return report, with_checksums({'report.json': encode(report), 'identity-proposals.csv': output.getvalue().encode(),
        'primary-identity-source-requests.json': encode({'status': 'acquisition_requests_only', 'release_eligible': False,
            'requests': report['primary_identity_source_requests']}), 'REPORT.md': '\n'.join(lines).encode()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    publish(files, ROOT / DEST, args.check)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
