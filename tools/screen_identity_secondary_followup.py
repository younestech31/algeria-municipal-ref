#!/usr/bin/env python3
"""Offline secondary-fragment screening ledger. Never accepts an identity or a release."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('extraction/tizi-setif-secondary-followup.json')
DEST = Path('analysis/daira-continuity/secondary-followup')
PRIOR = 'extraction/tizi-setif-identity-source-search.json'
REPOSITORY = 'lexifina/algeria-law'
REF = '7d4d50636585286fc042dcdaad9eedff6f335ffc'
CORRECTION = '1db3370732f681265be5419b2af64ffa6c78ddb2'
EXTRA = {
    CORRECTION: 'decret-executif/2022/22-301-2/texte.md',
    '72a27c58d34dd09a55fee48116bc9b6dd90f9dfa': 'decret-executif/2022/22-301-2/README.md',
    '1705aa4a8609432610b8d0c21597de7c2bbc3d90': 'decret-executif/2022/22-301/README.md',
    '29d5d6d5689a99dc8d4b35128c71fb3231a33dde': 'decret-executif/2022/22-301/art-001.md',
}
CLASSES = {'sectoral_reference', 'tourism_zones_amendment_candidate', 'preamble_and_parser_spillover',
           'lexical_false_positive', 'preamble_reference', 'parser_spillover',
           'sectoral_rectification_candidate', 'secondary_metadata', 'sectoral_scope_context'}
CONCLUSIONS = {'accepted_identities': 0, 'additional_identity_proposals': 0,
               'remaining_historical_members_without_codes': ['Beni Oussine', 'Hammam Sokhna'],
               'nulls_filled': 0, 'active_539_tasks_added': 0, 'full_target_issue_pdfs_acquired': 0}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def exact_keys(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError('Unexpected or missing ledger fields')


def validate(data, root=ROOT):
    root = Path(root)
    exact_keys(data, 'schema_version as_of status release_eligible chain_complete independent_review_pending repository ref prior_search_file prior_search_sha256 assets queries repository_trees required_primary_sources conclusions')
    if (data['schema_version'] != '1.0' or data['as_of'] != '2026-11-28'
            or data['status'] != 'bounded_secondary_followup_not_acceptance'
            or data['release_eligible'] is not False or data['chain_complete'] is not False
            or data['independent_review_pending'] is not True):
        raise ValueError('Secondary screening cannot certify acceptance/completeness')
    if data['repository'] != REPOSITORY or data['ref'] != REF or data['prior_search_file'] != PRIOR:
        raise ValueError('Source repository/revision or prior ledger changed')
    prior_bytes = (root / PRIOR).read_bytes()
    if sha(prior_bytes) != data['prior_search_sha256']:
        raise ValueError('Original bounded search ledger changed')
    prior = json.loads(prior_bytes)
    expected = {r['git_blob_sha']: r['path'] for q in prior['queries'] for r in q['results']}
    if len(expected) != 21:
        raise ValueError('Review any change to the original 21 fragments')
    expected.update(EXTRA)
    seen, texts = {}, {}
    for asset in data['assets']:
        exact_keys(asset, 'path git_blob_sha snapshot sha256 bytes classification screening_note excerpt scope primary_verified identity_accepted')
        blob = asset['git_blob_sha']
        if blob in seen or blob not in expected or expected[blob] != asset['path']:
            raise ValueError('Duplicate, unexpected or mislabelled source fragment')
        snapshot = f'evidence/dairas/secondary-navigation/{blob}.md'
        if asset['snapshot'] != snapshot or not (root / snapshot).resolve().is_relative_to(root.resolve()):
            raise ValueError('Snapshot path escaped the evidence directory')
        raw = (root / snapshot).read_bytes()
        if (len(raw) != asset['bytes'] or sha(raw) != asset['sha256']
                or hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() != blob):
            raise ValueError('Secondary snapshot byte/Git blob integrity mismatch')
        text = raw.decode('utf-8')
        if not asset['excerpt'] or asset['excerpt'] not in text or len(asset['excerpt']) > 900:
            raise ValueError('Screening excerpt must be a bounded literal source substring')
        if (asset['classification'] not in CLASSES or not asset['screening_note']
                or asset['scope'] != 'bounded_secondary_fragment_screen_only'
                or asset['primary_verified'] is not False or asset['identity_accepted'] is not False):
            raise ValueError('A screened fragment is not primary or accepted evidence')
        seen[blob] = asset
        texts[blob] = text
    if set(seen) != set(expected):
        raise ValueError('Missing fragment snapshot')
    correction = seen[CORRECTION]
    if (correction['classification'] != 'sectoral_rectification_candidate'
            or 'Au lieu de : « BENI HOCINE » ; Lire : « BENI OUSSINE »' not in correction['excerpt']
            or 'Page 41' not in texts[CORRECTION]
            or 'relative à l\'investissement' not in texts['29d5d6d5689a99dc8d4b35128c71fb3231a33dde']):
        raise ValueError('Keep the explicit rectification and its investment-sector context separate')
    if (len(data['queries']) != 19
            or len({(q['endpoint'], q['query']) for q in data['queries']}) != 18
            or Counter(q['status'] for q in data['queries']) != {'success': 16, 'rate_limited': 3}):
        raise ValueError('Preserve all bounded query observations, including the three failures')
    for query in data['queries']:
        exact_keys(query, 'endpoint query per_page pages_requested status total_count incomplete_results returned_count error exhaustive results')
        if (query['endpoint'] not in ('search/code', 'search/repositories') or not query['query']
                or query['pages_requested'] != [1] or query['per_page'] not in (30, 100)
                or query['exhaustive'] is not False):
            raise ValueError('Bounded query cannot certify complete coverage')
        if query['status'] == 'success':
            if (type(query['returned_count']) is not int or type(query['total_count']) is not int
                    or query['returned_count'] != len(query['results'])
                    or not 0 <= query['returned_count'] <= query['per_page']
                    or query['total_count'] < query['returned_count']
                    or type(query['incomplete_results']) is not bool or query['error'] is not None):
                raise ValueError('Successful query counts do not reconcile')
        elif query['status'] == 'rate_limited':
            if (any(query[k] is not None for k in ('total_count', 'returned_count', 'incomplete_results'))
                    or query['results'] or not query['error'] or 'rate limit' not in query['error'].lower()):
                raise ValueError('A failed search is unknown, not zero hits')
        else:
            raise ValueError('Unknown query status')
        for result in query['results']:
            exact_keys(result, 'repository path git_blob_sha url classification')
            if result['classification'] != 'navigation_hit_not_primary_evidence':
                raise ValueError('Search hit is navigation only')
            prefix = f"https://github.com/{result['repository']}"
            if query['endpoint'] == 'search/code':
                if (not re.fullmatch(r'[a-f0-9]{40}', result['git_blob_sha'] or '')
                        or not result['path'] or not result['url'].startswith(prefix + '/blob/')):
                    raise ValueError('Missing code-search blob identity')
            elif result['path'] is not None or result['git_blob_sha'] is not None or result['url'] != prefix:
                raise ValueError('Repository hits are not file snapshots')
    if len(data['repository_trees']) != 10:
        raise ValueError('Preserve the ten bounded repository tree observations')
    repositories = set()
    for tree in data['repository_trees']:
        exact_keys(tree, 'repository ref truncated entries pdf_paths target_filename_matches scope')
        if (tree['repository'] in repositories or not re.fullmatch(r'[a-f0-9]{40}', tree['ref'])
                or type(tree['truncated']) is not bool or type(tree['entries']) is not int
                or tree['entries'] < len(tree['pdf_paths']) or len(tree['pdf_paths']) != len(set(tree['pdf_paths']))
                or any(not p.lower().endswith('.pdf') for p in tree['pdf_paths'])
                or tree['scope'] != 'bounded_tree_listing_not_gazette_coverage'):
            raise ValueError('Invalid bounded tree observation')
        repositories.add(tree['repository'])
    expected_requests = [('60/2022', '2022-09-18', 'F2022060.pdf'), ('65/2022', '2022-09-28', 'F2022065.pdf')]
    if len(data['required_primary_sources']) != 2:
        raise ValueError('Keep both original and rectification requests')
    for request, (issue, date, filename) in zip(data['required_primary_sources'], expected_requests):
        exact_keys(request, 'issue publication_date_hint url_hint purpose')
        if (request['issue'] != issue or request['publication_date_hint'] != date
                or request['url_hint'] != 'https://www.joradp.dz/FTP/jo-francais/2022/' + filename
                or not request['purpose']):
            raise ValueError('Unverified acquisition hints changed')
    if data['conclusions'] != CONCLUSIONS or encoded(data['conclusions']) != encoded(CONCLUSIONS):
        raise ValueError('No identities, code bindings, null fills or approvals may be added here')
    return data


def build(root=ROOT):
    root = Path(root)
    data = validate(json.loads((root / SOURCE).read_bytes()), root)
    prior = json.loads((root / PRIOR).read_bytes())
    successes = [q for q in data['queries'] if q['status'] == 'success']
    failures = [q for q in data['queries'] if q['status'] != 'success']
    classes = dict(sorted(Counter(a['classification'] for a in data['assets']).items()))
    summary = {'prior_distinct_fragments_now_excerpt_screened': 21, 'additional_context_fragments_screened': 4,
               'snapshots': len(data['assets']), 'queries_succeeded': len(successes),
               'queries_rate_limited_not_zero_hits': len(failures),
               'repository_trees_listed': len(data['repository_trees']),
               'primary_target_pdfs_acquired': 0, 'accepted_identities': 0,
               'new_identity_proposals': 0, 'remaining_unbound_members': 2,
               'nulls_filled': 0, 'current_promotions': 0}
    report = {'status': data['status'], 'release_eligible': False, 'chain_complete': False,
              'independent_review_pending': True, 'source': str(SOURCE),
              'source_sha256': sha((root / SOURCE).read_bytes()), 'summary': summary,
              'classifications': classes, 'prior_snapshot_not_rewritten': {
                  'queries': len(prior['queries']), 'distinct_results': 21,
                  'read_at_original_search': 1, 'unreviewed_at_original_search': 20},
              'rectification_is_not_a_historical_code_bridge': True,
              'conclusions': data['conclusions'], 'required_primary_sources': data['required_primary_sources']}
    lines = ['# متابعة ثانوية محدودة: استدراك BENI HOCINE / BENI OUSSINE يحتاج الأصل', '',
             '**25 شذرة ثانوية محفوظة ومفحوصة بمقتطفات؛ لا قبول هوية أو ملء null.**', '',
             '## النتيجة المهمة وحدودها', '',
             'نص Lexifina الثانوي لاستدراك المرسوم22-301 يورد:', '',
             '> Au lieu de : « BENI HOCINE » ; Lire : « BENI OUSSINE »', '',
             'لكن موضع التصحيح هو قائمة مناطق ذات اهتمام خاص في **الاستثمار سنة2022**، لا قرار تغيير اسم بلدية بين1985 و1991. المادة1 من النص الثانوي للمرسوم الأصلي تؤكد نطاق الاستثمار. لا يطبع المقتطف رمز1953 ولا يثبت وحده هوية العضو في ملحق1991.', '',
             '**الصفحة41 المذكورة هي الصفحة المصححة في ج.ر60/2022، وليست موضعاً متحققاً للاستدراك في ج.ر65/2022.** التاريخان18/09/2022 و28/09/2022 وروابط PDF من فهرسة ثانوية فقط؛ لم نسترجع العددين أو نقرأ غلافيهما.', '',
             'يبقى Beni Oussine وHammam Sokhna بلا ربط. لا إغلاق لفجوة سند تغيير اسم Oum Ladioul، ولا استنتاجه من مقر سخنة أو من غياب نتائج البحث.', '',
             '## ما أُنجز في البحث', '',
             f"- {summary['queries_succeeded']} استعلاماً ناجحاً و{len(failures)} استعلامات أوقفها حد الخدمة. الفشل محفوظ كقيمة مجهولة، لا صفر نتائج.",
             '- النتائج من الصفحة الأولى فقط؛ عدد الخدمة الإجمالي منفصل عن العدد المسترجع، ونتائج البحث ليست نصوصاً مقروءة تلقائياً.',
             '- فحص شجري10 مستودعات عند معرفات commit مثبتة؛ لا شهادة تغطية ولا تنزيل تلقائي لكل PDF مدرج. شجرة Graph_Rag تحتوي89 ملف PDF لكنها لا تطابق أسماء الأعداد الأربعة المطلوبة؛ لا ادعاء قراءة محتواها.',
             '- حفظ21 شذرة مميزة من نتائج البحث السابق مع4 شذرات سياق جديدة، ببصمتي SHA-256 وGit blob. جرى فحص مقتطفات محددة، وليس اعتماد كامل الأدوات القانونية أو مراجعة أولية مستقلة.',
             '- اللقطة الأصلية5 استعلامات/21 نتيجة/1 مقروءة و20 غير مقروءة بقيت كما كانت وقتها؛ هذه متابعة منفصلة لا تعيد كتابة تاريخ البحث.', '',
             '## فصل الأنواع قبل أي استنتاج قانوني', '',
             '- المادة2 من23-91 تذكر تعديل تسميات ضمن مناطق التوسع السياحي؛ تبقى مرشحاً لفحص الأصل والملحق، لا نرفضها كلياً ولا نعدها تلقائياً جسراً تاريخياً لهذين الاسمين.',
             '- فقرات تغيير اسم مدارس ومعاهد في الحيثيات ليست قرارات تغيير أسماء بلديات.',
             '- «dénominations communes internationales» تخص الأدوية؛ وHocine قد يكون اسم شارع أو شخص، فلا يربط ببلدية.',
             '- اختصاص وكالة توظيف محلية وحدود متنزه أو مسار ترامواي ليست بحد ذاتها تعديلاً لملحق إسناد الدوائر.',
             '- ظهرت مواد من جداول غابات وأدوية ومياه وتعيينات خارج سياق الملف الاسمي في أربع شذرات. حدود ملفات التفريغ الثانوي ليست حدوداً موثوقة للنصوص القانونية الأصلية.', '',
             '## المقتطفات وقرارات الفرز', '',
             '| الشذرة الثانوية | التصنيف المحدود | ملاحظة |', '|---|---|---|']
    for a in data['assets']:
        link = '../../../' + a['snapshot']
        lines.append(f"| [{a['path']}]({link}) | `{a['classification']}` | {a['screening_note']} |")
    lines += ['', '## طلب الأدلة التالي', '',
              '1. الحصول على ج.ر60/2022 الأصلي، وفحص قائمة الاستثمار في الصفحة41 المطبوعة وسياق صف سطيف.',
              '2. الحصول على ج.ر65/2022، وتحديد صفحة الاستدراك الفعلية؛ إبقاء تصحيح قائمة قطاعية منفصلاً عن قرار تغيير اسم عام.',
              '3. البحث عن شاهد تاريخي صريح للرمز والهوية في1985/1991 والاستدراكات؛ لا توسيع125 مقترحاً أو إسناد1953 قبل شاهد كاف ومراجعة مستقلة.',
              '4. الأعداد الكاملة9/1988 و4/1990 ما زالت طلباً منفصلاً؛ البحث الاسمي عن PDF لا يثبت غياب نسخة في مكان آخر.', '',
              'لا تعديل لـ2026.1 أو حزم539/26 أو1002null؛ لا نقل أسماء عربية إلى2026.2 المؤجل. **الحجب مستمر وصفر ترقيات.**', '',
              '```sh', 'python tools/screen_identity_secondary_followup.py --check',
              '(cd analysis/daira-continuity/secondary-followup && sha256sum -c SHA256SUMS)', '```', '',
              '[طبقة125 مقترحاً](../cached-rename-bridges/REPORT.md) · [دليل المصادر الثانوية](../../../docs/IDENTITY_SECONDARY_FOLLOWUP.md)', '']
    outputs = {'report.json': encoded(report), 'REPORT.md': '\n'.join(lines).encode(),
               'primary-source-requests.json': encoded({'status': 'primary_acquisition_pending',
                    'release_eligible': False, 'requests': data['required_primary_sources'],
                    'no_code_bindings_or_identity_approval': True})}
    outputs['SHA256SUMS'] = ''.join(f'{sha(raw)}  {name}\n' for name, raw in sorted(outputs.items())).encode()
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    outputs = build()
    for name, raw in outputs.items():
        path = ROOT / DEST / name
        if args.check:
            if not path.is_file() or path.read_bytes() != raw:
                raise SystemExit(f'Stale secondary-screening output: {path}')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    print(json.dumps(json.loads(outputs['report.json'])['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
