#!/usr/bin/env python3
"""Incremental, unaccepted rename identity proposals from cached facsimiles.

Original code-free 1991 cells and 123-proposal/four-unresolved snapshot remain
separate inputs. This overlay cannot update aliases, packets, releases or gates.
"""
import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

try:
    from review_planning_common import ROOT, encode, sha, with_checksums, publish
    from diff_releases import load_release
    import compare_tizi_setif_identities as identity
    import verify_cached_gazette_facsimiles as facsimiles
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, encode, sha, with_checksums, publish
    from tools.diff_releases import load_release
    from tools import compare_tizi_setif_identities as identity
    from tools import verify_cached_gazette_facsimiles as facsimiles

INPUT = Path('extraction/tizi-setif-cached-rename-observations.json')
SCHEMA = Path('schemas/daira-cached-rename-observations.schema.json')
DEST = Path('analysis/daira-continuity/cached-rename-bridges')
ANCHORS = {
    'oued-ksari-1989': ('1556', '15', 'Oued Ksari', 'Oued Ksari', 'Aït Yahia Moussa',
        'وادي قصاري', 'آيت يحي موسى', '1989-11-12', 1990, 4, '1990-01-24',
        'F1990004_p25.png', 'A1990004_pg29.png', 'F1990004_p01.png'),
    'guellal-1987': ('1948', '19', 'Guelal Boutaleb', 'Guellal Boutaleb', 'Guellal',
        'قلال بوطالب', 'قلال', '1987-11-11', 1988, 9, '1988-03-02',
        'F1988009_p14.png', 'A1988009_pg19.png', 'F1988009_p01.png'),
}


def compare(spec, cache, prior_spec, baseline, reference, root=ROOT):
    schema = json.loads((root / SCHEMA).read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(spec)
    integrity = facsimiles.verify(cache, root)
    prior = identity.compare(prior_spec, baseline, reference, root)
    sources = {a['file']: a for a in cache['assets']}
    context = spec['arabic_1985_context']
    source = context['source']
    if tuple(source[k] for k in ('file', 'pdf_page', 'printed_page', 'evidence_image')) != (
            'data/raw/1985/A1985044.pdf', 25, 1625, 'evidence/dairas/continuity/A1985044-p25.png'):
        raise ValueError('Arabic 1985 witness must retain the observed PDF/printed-page pair')
    if (sha((root / source['file']).read_bytes()) != source['sha256'] or
            sha((root / source['evidence_image']).read_bytes()) != source['evidence_sha256']):
        raise ValueError('Local Arabic 1985 PDF/image changed')
    expected_context = [('1932', 'right', 15, 'أم العجول', 'سخنة'),
                        ('1948', 'right', 31, 'قلال بوطالب', 'قلال بوطالب'),
                        ('1953', 'left', 4, 'بني حسين', 'بني حسين')]
    keys = ('code_printed', 'column', 'row_within_wilaya_on_page', 'commune_name_ar_printed', 'municipal_seat_ar_printed')
    if [tuple(r[k] for k in keys) for r in context['rows']] != expected_context:
        raise ValueError('Do not convert the municipal-seat context into a rename or normalize Arabic names')
    if [b['bridge_id'] for b in spec['bridges']] != list(ANCHORS):
        raise ValueError('Overlay is limited to the two read bilingual rename acts')
    unbound = {identity.member_key(u): u for u in prior['unresolved_annex_members']}
    index = {r['code_printed']: r for r in prior['index_rows']}
    proposed, used = [], set()
    for bridge in spec['bridges']:
        key = bridge['wilaya_code_printed'], bridge['annex_row_in_wilaya'], bridge['annex_member_ordinal']
        fields = ('index_code_1985', 'wilaya_code_printed', 'index_name_fr_1985', 'old_fr_printed', 'new_fr_printed',
                  'old_ar_printed', 'new_ar_printed', 'instrument_date', 'issue_year', 'issue_number', 'publication_date')
        anchor = ANCHORS[bridge['bridge_id']]
        if tuple(bridge[k] for k in fields) != anchor[:11]:
            raise ValueError('Do not alter the observed act literals, dates, wilaya or historical index code')
        if (key not in unbound or key in used or unbound[key]['annex_member_printed'] != bridge['new_fr_printed'] or
                bridge['annex_member_fr_1991'] != bridge['new_fr_printed']):
            raise ValueError('Rename overlay must point to exactly the prior unresolved 1991 member')
        used.add(key)
        code = bridge['index_code_1985']
        if code not in prior_spec['unpaired_index_codes_not_assigned'] or index[code]['commune_name_printed'] != bridge['index_name_fr_1985']:
            raise ValueError('Missing separate historical index witness; no alias self-seeding')
        relation = 'same_literal' if bridge['old_fr_printed'] == bridge['index_name_fr_1985'] else 'distinct_literals_explicit_agent_proposal'
        if bridge['index_to_act_old_label_relation'] != relation:
            raise ValueError('Preserve Guelal / Guellal as distinct literals, not silent normalization')
        page_sources = {}
        for field, filename, role, language in zip(('fr_page_asset', 'ar_page_asset', 'issue_cover_asset'),
                anchor[11:], ('operative_page', 'operative_page', 'issue_cover'), ('fr', 'ar', 'fr')):
            path = 'evidence/dairas/cached-facsimiles/' + filename
            if bridge[field] != path or path not in sources:
                raise ValueError('Act/cover page substitution or missing acquired facsimile')
            asset = sources[path]
            if (asset['year'], asset['issue'], asset['role'], asset['language']) != (
                    bridge['issue_year'], bridge['issue_number'], role, language):
                raise ValueError('Observed issue/edition/role does not match the cached page')
            page_sources[field] = asset
        proposed.append({**bridge, 'status': 'facsimile_supported_agent_identity_proposal_not_accepted',
            'index_1985_witness': index[code], 'annex_1991_witness': unbound[key],
            'cached_page_sources': page_sources, 'full_issue_pdf_verified': False,
            'government_origin_authenticated': False, 'release_eligible': False,
            'current_assignment_grade': None, 'daira_transfer_inferred': False})
    remaining = [u for key, u in unbound.items() if key not in used]
    if {r['annex_member_printed'] for r in remaining} != {'Beni Oussine', 'Hammam Sokhna'}:
        raise ValueError('The remaining two names must not be paired by elimination or municipal-seat hints')
    requests = {
        'unresolved_1991_names_not_code_bound': [r['annex_member_printed'] for r in remaining],
        'unpaired_1985_index_rows_not_assigned': [index[c] for c in ('1932', '1953')],
        'requirement': 'These are two unpaired sets, not a rename mapping. Obtain explicit primary identity evidence; municipal seat Sokhna is not a commune-name change.',
        'status': 'primary_identity_evidence_pending', 'release_eligible': False}
    return {'schema_version': '1.0', 'status': 'incremental_cached_rename_proposals_not_accepted',
        'release_eligible': False, 'chain_complete': False, 'independent_review_pending': True,
        'current_assignment_grade': None, 'accepted_identities': 0, 'current_promotions': 0,
        'summary': {'prior_explicit_proposals_not_accepted': 123, 'prior_unresolved_historical_members': 4,
            'bilingual_rename_acts_observed_in_cached_pages': len(proposed),
            'additional_identity_proposals_not_accepted': len(proposed), 'combined_identity_proposals_not_accepted': 123 + len(proposed),
            'remaining_historical_members_without_codes': len(remaining), 'full_issue_pdfs_acquired': 0,
            'accepted_identities': 0, 'nulls_filled': 0, 'active_539_tasks_added': 0},
        'cache_integrity': integrity, 'rename_bridge_proposals': proposed,
        'arabic_1985_context_not_a_rename': context, 'remaining_unresolved_members': remaining,
        'remaining_primary_identity_source_request': requests,
        'later_markers_not_expanded': baseline['later_markers'], 'limitations': spec['limitations'] + cache['limitations']}


def build(root=ROOT):
    manifest, reference = load_release(root / 'releases/2026.1')
    report = compare(json.loads((root / INPUT).read_bytes()), json.loads((root / facsimiles.MANIFEST).read_bytes()),
        json.loads((root / identity.INPUT).read_bytes()), json.loads((root / identity.historical.INPUT).read_bytes()), reference, root)
    report['reference_sha256'] = manifest['reference_sha256']
    paths = [INPUT, SCHEMA, facsimiles.MANIFEST, identity.INPUT, identity.SCHEMA, identity.historical.INPUT,
        identity.historical.SCHEMA, Path('releases/2026.1/reference.json'),
        Path('tools/compare_cached_rename_bridges.py'), Path('tools/compare_tizi_setif_identities.py'),
        Path('tools/summarize_null_daira_baselines.py'), Path('tools/verify_cached_gazette_facsimiles.py'),
        Path('tools/review_planning_common.py')]
    report['inputs'] = {str(p): sha((root / p).read_bytes()) for p in paths}
    lines = ['# صور قراري تغيير اسم: شاهدان إضافيان للهوية، لا قبول إصدار', '',
        '**123 اقتراحاً سابقاً +2 مقترحين مسندين بصور قرارين =125 اقتراح هوية غير مقبول؛ اسمان تاريخيان بلا رموز.**', '',
        '## طبيعة المصدر وحدوده', '',
        '- ست صور PNG استرجعت من مرآة GitHub عامة غير حكومية؛ أربع صفحات متن بلغتين وغلافان. ليست ستة ملفات PDF ولا أعداداً كاملة.',
        '- بصمة SHA-256 تخص بايتات PNG فقط؛ Git blob يثبت تطابق الملف مع المرآة، لا أصالة النشر الحكومي أو استقلال المراجع.',
        '- رقم الصفحة المطبوعة مقروء؛ أرقام PDF المتوقعة من أسماء ملفات المرآة غير متحققة ولا توضع في محدد PDF مثبت.',
        '- المرآة يملكها صاحب المستودع نفسه؛ تقاريرها مسارات اكتشاف لا موافقة مستقلة، وقد قرأ الوكيل الصور بنفسه.', '',
        '## القراران المقروءان', '',
        '| تاريخ القرار | تاريخ النشر / العدد | النص الفرنسي القديم | النص الفرنسي الجديد | صفحة FR / AR المطبوعة | شاهد الرمز1985 المنفصل |',
        '|---|---|---|---|---|---|']
    for p in report['rename_bridge_proposals']:
        fr = p['cached_page_sources']['fr_page_asset']; ar = p['cached_page_sources']['ar_page_asset']
        lines.append(f"| {p['instrument_date']} | {p['publication_date']} / {p['issue_number']}/{p['issue_year']} | {p['old_fr_printed']} | {p['new_fr_printed']} | {fr['printed_page']} / {ar['printed_page']} | {p['index_code_1985']} / {p['index_name_fr_1985']} |")
    lines.append('')
    for p in report['rename_bridge_proposals']:
        fr = p['cached_page_sources']['fr_page_asset']; ar = p['cached_page_sources']['ar_page_asset']
        lines.append(f"- العربية: «{p['old_ar_printed']}» ثم «{p['new_ar_printed']}». [الفرنسية](../../../{fr['file']}) و[العربية](../../../{ar['file']}).")
    lines += ['', '### فصل يجب الحفاظ عليه', '',
        '- 1556 مطبوع في مؤشر1985، لا في قرار12/11/1989؛ الاسم القديم مطابق حرفياً، والاسم الجديد مشاهد في خلية1991 ضمن DRAA EL MIZAN. هذا اقتراح هوية إضافي لا قبول إسناد حالي.',
        '- 1948 مطبوع في مؤشر1985 باسم Guelal Boutaleb، بينما قرار11/11/1987 يطبع Guellal Boutaleb. اختلاف اللام محفوظ كشاهد مختلف الصيغة، مع سياق الاسم العربي من مؤشر1985؛ لا تطبيع صامت أو ادعاء تطابق فرنسي حرفي.',
        '- لا تاريخ سريان valid_from مستنتج، ولا تغيير رمز أو دائرة من قرار تغيير اسم بلدية. لا شهادة باكتمال تعديلات1991–2026 أو الاستدراكات.',
        '- في الصفحة العربية381 عنوان قرار قلال أسفل العمود الأيمن، بينما استكمال الحيثيات والمادة1 في العمود الأيسر؛ لا تخلط المادة الخاصة بأولاد حركات في العمود الأيمن مع قلال.', '',
        '## ما بقي دون ربط', '',
        '- أعضاء1991: **Beni Oussine** و**Hammam Sokhna**، بلا رموز مقترحة في هذه الطبقة.',
        '- صفا1932/Oum Ladioul و1953/Béni Hocine غير مسندين إليهما. ليست هذه أزواج أسماء قديمة/جديدة.',
        '- مؤشر1985 العربي PDF25/1625 يطبع1932 «أم العجول» ومقرها البلدي «سخنة»، و1953 «بني حسين». اسم المقر ليس سنداً لتغيير اسم البلدية، ولا ننشئ جسر نقل حرفي بين حسين وOussine.',
        '- [صورة مؤشر1985 العربي](../../../evidence/dairas/continuity/A1985044-p25.png) من PDF محلي متحقق، منفصلة عن صور المرآة.', '',
        '## المخرجات والقبول', '',
        '- مشاهدات1991 الأصلية ولقطة123 اقتراحاً/4 معلقين محفوظتان كمدخلين سابقين؛ هذه طبقة إضافية لا تعيد كتابة تاريخ الأدلة ولا تسجل موافقة.',
        '- جميع125 مقترحاً تحتاج مراجعة مستقلة؛ لا أسماء عربية منقولة إلى2026.2 المؤجل، ولا aliases أو حزم قبول جديدة.',
        '- 2026.1 محفوظ، و1002 حقل null باقية؛539 مهمة حالية و26 تاريخية لوهران دون توسعة. الحجب مستمر وصفر ترقيات.', '',
        '```sh', 'python tools/verify_cached_gazette_facsimiles.py --check',
        'python tools/compare_cached_rename_bridges.py --check',
        '(cd analysis/daira-continuity/cached-rename-bridges && sha256sum -c SHA256SUMS)', '```', '',
        '[المقترحات السابقة](../tizi-setif-identities/REPORT.md) · [خلايا1991](../tizi-setif-baselines/REPORT.md)', '']
    return report, with_checksums({'report.json': encode(report), 'REPORT.md': '\n'.join(lines).encode(),
        'remaining-identity-source-request.json': encode(report['remaining_primary_identity_source_request'])})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    publish(files, ROOT / DEST, args.check)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
