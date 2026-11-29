#!/usr/bin/env python3
"""Prioritize acquisition for excluded secondary daira claims; never fill nulls.

The old source label says 'مدقق JO' but is retained ONLY as an unverified legacy
label. Frozen audit grade=secondary governs this backlog, not that label.
"""
import argparse
import csv
import io
import json
from pathlib import Path

try:
    from review_planning_common import ROOT, encode, sha, with_checksums, publish
    from diff_releases import load_release
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, encode, sha, with_checksums, publish
    from tools.diff_releases import load_release

DEST = Path('analysis/null-daira-backlog')


def make_backlog(reference, audit, legacy, historical):
    expected = {code for code, c in reference['communes'].items() if c['daira'] is None}
    history_members = {c['code']: {'packet_id': historical['packet_id'], 'table_row': g['table_row'],
                       'seat_printed': g['seat_printed'], 'member_printed': c['name_printed']}
                       for g in historical['groups'] for c in g['communes']}
    if historical['independent_review_pending'] is not True or historical['current_assignment_grade'] is not None:
        raise ValueError('Historical Oran evidence cannot be treated as current acceptance')
    groups, seen = [], set()
    for wilaya, entries in sorted(legacy['dairas'].items()):
        for ordinal, group in enumerate(entries, 1):
            selected = [code for code in group['communes'] if code in expected]
            if not selected:
                continue
            if len(selected) != len(group['communes']):
                raise ValueError('Mixed published/excluded legacy group needs explicit scope review')
            members = []
            for code in sorted(selected):
                if code in seen:
                    raise ValueError('Duplicate excluded code in legacy claims')
                seen.add(code)
                commune = reference['communes'][code]
                excluded = audit['excluded_fields'][code]['daira']
                if (excluded['grade'] != 'secondary' or excluded['value'] != group['daira_fr'] or
                        any(b['kind'] != 'secondary' for b in excluded['basis']) or
                        commune['wilaya_code']['value'] != wilaya):
                    raise ValueError('Backlog must reconcile the frozen exclusion, not a newly upgraded label')
                stages = [{'year': e['year'], 'code': e['code']['value'], 'wilaya_code': e['wilaya_code']['value']}
                          for e in commune['history']]
                members.append({'code': code, 'current_index_name': commune['name_fr'],
                                'frozen_daira': None, 'excluded_secondary_claim': excluded,
                                'index_code_history_not_daira_history': stages,
                                'historical_oran_agent_witness': history_members.get(code)})
            origins = sorted({next(e['wilaya_code'] for e in m['index_code_history_not_daira_history']
                                    if e['year'] == 1985) for m in members})
            groups.append({'group_id': f'secondary:{wilaya}:{ordinal}', 'wilaya_code': wilaya,
                           'legacy_group_ordinal': ordinal, 'unverified_legacy_daira_label': group['daira_fr'],
                           'unverified_legacy_source_label': group['source'], 'evidence_grade': 'secondary',
                           'status': 'primary_source_acquisition_pending', 'release_eligible': False,
                           'origin_wilaya_hints_from_1985_index': origins,
                           'members_affected': len(members), 'members': members,
                           'historical_oran_witnesses_not_current': sum(m['historical_oran_agent_witness'] is not None for m in members)})
    if seen != expected:
        raise ValueError('Backlog must cover exactly all frozen null fields')
    groups.sort(key=lambda g: (-g['members_affected'], g['wilaya_code'], g['legacy_group_ordinal']))
    for rank, group in enumerate(groups, 1):
        group['acquisition_priority_rank'] = rank
    wilayas = [{'wilaya_code': w, 'null_members': sum(g['members_affected'] for g in groups if g['wilaya_code'] == w),
                'excluded_secondary_groups': sum(g['wilaya_code'] == w for g in groups),
                'historical_oran_witnesses_not_current': sum(g['historical_oran_witnesses_not_current'] for g in groups if g['wilaya_code'] == w)}
               for w in sorted({g['wilaya_code'] for g in groups})]
    wilayas.sort(key=lambda w: (-w['null_members'], w['wilaya_code']))
    return {'schema_version': '1.0', 'status': 'acquisition_backlog_only', 'release_eligible': False,
            'independent_review_completed': False, 'chain_complete': False, 'current_promotions': 0,
            'priority_method': 'Descending affected members only; not legal priority or evidence strength.',
            'summary': {'excluded_null_fields': len(seen), 'excluded_secondary_groups': len(groups),
                        'current_wilayas': len(wilayas), 'historical_oran_witnesses_not_current': len(expected & set(history_members)),
                        'nulls_filled': 0, 'active_539_tasks_added': 0}, 'wilayas': wilayas, 'groups': groups,
            'limitations': ['All listed daira labels remain secondary, including the legacy source label claiming JO verification.',
                           'Index-code history is not a daira-affiliation history or proof of identity at a historical annex.',
                           '1991 full-issue PDF is an acquisition lead only; no page-level current claim is inferred.',
                           'Oran historical witnesses need independent identity review and subsequent amendment continuity; do not fill nulls.',
                           'Constantine/Illizi code-free observations and 1997 Grand Algiers administrative districts do not establish current code membership.',
                           'All 31 wilayas and 340 excluded groups remain outside the active 539-field acceptance scope.']}


def build(root=ROOT):
    manifest, reference = load_release(root / 'releases/2026.1')
    audit = json.loads((root / 'releases/2026.1/audit.json').read_bytes())
    legacy_path = 'extraction/reference_state_v3.json'
    if sha((root / legacy_path).read_bytes()) != manifest['inputs'][legacy_path]:
        raise ValueError('Legacy input differs from the frozen manifest')
    legacy = json.loads((root / legacy_path).read_bytes())
    historical_path = 'extraction/reviewed_dairas/oran_1991_fr.json'
    historical = json.loads((root / historical_path).read_bytes())
    report = make_backlog(reference, audit, legacy, historical)
    paths = ['releases/2026.1/reference.json', 'releases/2026.1/audit.json', legacy_path, historical_path,
             'tools/build_null_daira_backlog.py', 'tools/review_planning_common.py']
    report['inputs'] = {p: sha((root / p).read_bytes()) for p in paths}
    report['reference_sha256'] = manifest['reference_sha256']
    baseline_path = 'extraction/tizi-setif-1991-observations.json'
    report['historical_baseline_navigation'] = {
        'file': baseline_path, 'sha256': sha((root / baseline_path).read_bytes()),
        'report': 'analysis/daira-continuity/tizi-setif-baselines/REPORT.md',
        'scope': 'Code-free historical cells only; not a current assignment crosswalk.',
        'code_bindings_attempted': 0, 'nulls_filled': 0}
    identity_path = 'extraction/tizi-setif-1985-1991-identity-witnesses.json'
    report['historical_identity_navigation'] = {
        'file': identity_path, 'sha256': sha((root / identity_path).read_bytes()),
        'report': 'analysis/daira-continuity/tizi-setif-identities/REPORT.md',
        'scope': 'Original 123-proposal/four-unresolved snapshot only; see the later cached-rename overlay.',
        'accepted_identities': 0, 'nulls_filled': 0}
    rename_path = 'extraction/tizi-setif-cached-rename-observations.json'
    report['cached_rename_overlay_navigation'] = {
        'file': rename_path, 'sha256': sha((root / rename_path).read_bytes()),
        'report': 'analysis/daira-continuity/cached-rename-bridges/REPORT.md',
        'scope': 'Two incremental facsimile-supported proposals, not independent approval; two names remain code-unbound.',
        'accepted_identities': 0, 'nulls_filled': 0}
    followup_path = 'extraction/tizi-setif-secondary-followup.json'
    report['secondary_identity_followup_navigation'] = {
        'file': followup_path, 'sha256': sha((root / followup_path).read_bytes()),
        'report': 'analysis/daira-continuity/secondary-followup/REPORT.md',
        'scope': 'Secondary investment-list rectification candidate only; no historical code bridge or primary PDF acquired.',
        'accepted_identities': 0, 'nulls_filled': 0}
    report['source_acquisition_leads'] = [{'file': 'data/raw/1991/F1991041.pdf',
        'sha256': sha((root / 'data/raw/1991/F1991041.pdf').read_bytes()),
        'scope': 'Historical annex lead only; use origin-wilaya hints, then trace intervening amendments. No current row/codes accepted.',
        'pdf_page': None, 'primary_cell_review_pending': True}]
    output = io.StringIO(newline='')
    columns = ['priority_rank', 'group_id', 'wilaya_code', 'code', 'current_index_name',
               'excluded_secondary_daira', 'grade', 'frozen_daira', 'historical_oran_witness_not_current']
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    for group in report['groups']:
        for member in group['members']:
            writer.writerow({'priority_rank': group['acquisition_priority_rank'], 'group_id': group['group_id'],
                'wilaya_code': group['wilaya_code'], 'code': member['code'], 'current_index_name': member['current_index_name']['value'],
                'excluded_secondary_daira': group['unverified_legacy_daira_label'], 'grade': 'secondary', 'frozen_daira': '',
                'historical_oran_witness_not_current': member['historical_oran_agent_witness'] is not None})
    lines = ['# قائمة اكتساب مصادر إسنادات الدوائر المستبعدة', '',
             '**1002 حقل null / 340 مجموعة ثانوية / 31 ولاية حالية. لا ترقية ولا ملء null.**',
             'ترتيب الأولوية بحجم الأعضاء المتأثرين فقط، لا بقوة الدليل أو أهمية قانونية.', '',
             '## تنبيه مصدر لا يجوز تجاوزه', '',
             'وصف المدخل القديم «مدقق JO» محفوظ كوسم تاريخي غير متحقق. الدرجة الفعلية في التدقيق المجمد `secondary`، ولا تتحول إلى jo بهذا الوصف.',
             'الأسماء والرموز في المؤشر لا تثبت إسناد الدائرة. الأصل الإداري في 1985 إشارة بحث لا تاريخ انتماء دائرة.',
             '26 شاهداً تاريخياً لوهران لا يملؤون حقولها الحالية؛ وتاريخ الجزائر الكبرى لا يُحوّل تلقائياً إلى دوائر حالية.', '',
             '## ترتيب الولايات حسب عدد الحقول الناقصة', '', '| الولاية | حقول null | مجموعات ثانوية | شواهد وهران التاريخية غير الحالية |',
             '|---|---|---|---|']
    for w in report['wilayas']:
        lines.append(f"| {w['wilaya_code']} | {w['null_members']} | {w['excluded_secondary_groups']} | {w['historical_oran_witnesses_not_current']} |")
    lines += ['', '## تقدم اكتساب تاريخي — بلا ربط رموز', '',
              '[تيزي وزو وسطيف1991](../daira-continuity/tizi-setif-baselines/REPORT.md): 41 خلية كاملة /127 عضواً تاريخياً من ثلاث صفحات أصلية، مع ثلاث علامات نطاق لاحقة لا نوسعها. هذه ليست127 إسناداً حالياً موثقاً؛ لا ربط رموز ولا ملء null، والأعداد1002/340/31 لا تتناقص.', '',
              '[شواهد مؤشر1985](../daira-continuity/tizi-setif-identities/REPORT.md): 127 صفاً مقروءاً و123 اقتراح هوية غير مقبول، مع4 أعضاء1991 دون ربط رموز. لا نقابل الأسماء بالاستبعاد أو بمقار البلديات في عمود SIEGES؛ يلزم سند أولي للهويات المعلقة ومراجعة مستقلة واستمرارية قبل أي ملء null.', '',
              'تحديث لاحق منفصل: [صور قراري تغيير الاسم](../daira-continuity/cached-rename-bridges/REPORT.md) تضيف مقترحين غير مقبولين ليصبح الإجمالي125، مع اسمين بلا ربط. ست صور مسترجعة من مرآة غير حكومية، وليست ملفات PDF كاملة لعددي1988/1990؛ لا موافقة مستقلة أو ملء null.', '',
              '[متابعة ثانوية للاستدراك القطاعي2022](../daira-continuity/secondary-followup/REPORT.md): BENI HOCINE → BENI OUSSINE في قائمة الاستثمار، لا قبول ربط الرمز1953. حُفظت25 شذرة مع مقتطفات فرز؛ ما زال ج.ر60/2022 و65/2022 مطلوبين، ويبقى الاسمان بلا رموز. الاستعلام الذي حدته الخدمة ليس صفر نتائج.', '',
              '## خطوات كل مجموعة', '',
              '1. تحديد خلية أصلية بمقرها وجميع أعضائها ومحدد الصفحة/الصف، لا مطابقة اسم المقر وحده.',
              '2. ربط الأعضاء بالمؤشر المناسب وتاريخ الرمز؛ لا إسقاط رمز حالي على ملحق قديم.',
              '3. تتبع التعديلات والاستدراكات والاستكمال وعبارات «دون تغيير»، مع إبقاء الفجوات معلنة.',
              '4. مراجعة مستقلة ثم قرار قبول منفصل وإصدار خلف؛ لا تطبيق من هذه القائمة.', '',
              'الملفات: `backlog.json` و`members.csv`؛ [فجوات البحث القانوني](../daira-continuity/RESEARCH_GAPS.md).', '']
    return report, with_checksums({'backlog.json': encode(report), 'members.csv': output.getvalue().encode(), 'REPORT.md': '\n'.join(lines).encode()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    publish(files, ROOT / DEST, args.check)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
