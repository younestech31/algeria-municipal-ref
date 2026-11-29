#!/usr/bin/env python3
"""Validate visual review packets and publish an out-of-band advisory, not a new release."""
import argparse
import csv
import hashlib
import io
import json
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = Path('validation/daira-review')
PACKETS = ('extraction/reviewed_dairas/adrar_2021_fr.json',
           'extraction/reviewed_dairas/oran_1991_fr.json',
           'extraction/reviewed_dairas/laghouat_2026_fr.json',
           'extraction/reviewed_dairas/batna_2026_fr.json',
           'extraction/reviewed_dairas/medea_2026_fr.json',
           'extraction/reviewed_dairas/tlemcen_2026_fr.json',
           'extraction/reviewed_dairas/tiaret_2026_fr.json',
           'extraction/reviewed_dairas/msila_2026_fr.json',
           'extraction/reviewed_dairas/biskra_2026_fr.json')


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def norm(text):
    return ''.join(c.lower() for c in unicodedata.normalize('NFKD', text)
                   if c.isalpha() and not unicodedata.combining(c))


def validate_packet(packet, reference, legacy):
    """Structural/identity checks; never certify legal continuity or independent review."""
    w = packet['wilaya_code']
    if packet['scope'] != 'historical_annex_transcription_only' or packet['current_assignment_grade'] is not None:
        raise ValueError('Historical review cannot assign a current JO grade')
    if not packet['independent_review_pending'] or packet['continuity_status'] != 'pending_later_amendment_search':
        raise ValueError('Independent review and continuity are still pending in this packet contract')
    rows = [g['table_row'] for g in packet['groups']]
    if rows != list(range(1, len(rows) + 1)):
        raise ValueError('Table rows must be consecutive and unique')
    codes = [c['code'] for g in packet['groups'] for c in g['communes']]
    if len(set(codes)) != len(codes):
        raise ValueError('Duplicate commune code in review packet')
    expected = {c for c, r in reference['communes'].items() if r['wilaya_code']['value'] == w}
    if set(codes) != expected:
        raise ValueError('Review packet must cover the selected wilaya exactly; missing/foreign code')
    by_code = {}
    for group in legacy['dairas'][w]:
        for code in group['communes']:
            if code in by_code:
                raise ValueError('Duplicate legacy membership')
            by_code[code] = group
    comparisons = []
    source = packet['source']
    images = {source['evidence_image'], *source.get('additional_evidence_images', [])}
    for group in packet['groups']:
        basis = group.get('basis', source)
        if basis['evidence_image'] not in images:
            raise ValueError('Group evidence image is not declared in packet source')
        members = {c['code'] for c in group['communes']}
        for commune in group['communes']:
            code = commune['code']
            if code[:2] != w:
                raise ValueError('Code prefix does not match wilaya')
            identity = commune.get('identity_basis')
            if identity is not None:
                history = reference['communes'][code]['history']
                stage = next(e for e in history if e['year'] == source['year'])
                method = identity['method']
                eligible = [e for e in history if (e['year'] < source['year'] if
                            method == 'earlier_stage_name_normalized' else e['year'] == source['year'])]
                if (identity['final_code'] != code or identity['source_code'] != stage['code']['value'] or
                    method not in ('source_stage_name_normalized', 'earlier_stage_name_normalized') or
                    not any(norm(e['name_fr']['value']) == norm(commune['name_printed']) and
                            e['name_fr']['basis'] == identity['basis'] for e in eligible)):
                    raise ValueError('Identity basis must match an explicit indexed historical name/code')
            published = reference['communes'][code]['daira']
            prior = by_code[code]
            if published and published['value'] != prior['daira_fr']:
                raise ValueError('Unexpected reference/legacy daira disagreement')
            same_members = members == set(prior['communes'])
            same_seat = norm(prior['daira_fr']) == norm(group['seat_printed'])
            if same_seat:
                outcome = 'seat_assignment_matches'
            elif same_members:
                outcome = 'same_membership_different_printed_seat'
            else:
                outcome = 'assignment_conflict'
            comparisons.append({'version': reference['version'], 'disclaimer': reference['disclaimer'],
                'packet_id': packet['packet_id'], 'code': code,
                'printed_commune': commune['name_printed'], 'reviewed_seat': group['seat_printed'],
                'published_seat': published['value'] if published else None,
                'legacy_seat': prior['daira_fr'], 'outcome': outcome,
                'same_membership_set': same_members,
                'source_file': packet['source']['file'], 'pdf_page': basis['pdf_page'],
                'printed_page': basis['printed_page'], 'table_row': group['table_row'],
                'source_locator': basis['locator'],
                'evidence_image': basis['evidence_image'],
                'temporal_status': packet['continuity_status'], 'current_assignment_grade': None})
    return comparisons


def build(root=ROOT):
    root = Path(root)
    inputs = {}

    def read(path):
        data = (root / path).read_bytes()
        inputs[path] = sha(data)
        return json.loads(data)

    reference = read('releases/2026.1/reference.json')
    manifest = read('releases/2026.1/manifest.json')
    if inputs['releases/2026.1/reference.json'] != manifest['reference_sha256']:
        raise ValueError('Immutable reference checksum mismatch')
    legacy = read('extraction/reference_state_v3.json')
    packets, comparisons = [], []
    read('schemas/daira-review.schema.json')
    for path in PACKETS:
        packet = read(path)
        source = packet['source']
        for artifact in [source['file'], source['evidence_image'], *source.get('additional_evidence_images', [])]:
            inputs[artifact] = sha((root / artifact).read_bytes())
        for group in packet['groups']:
            for commune in group['communes']:
                for identity_source in commune.get('identity_basis', {}).get('basis', []):
                    artifact = identity_source['file']
                    inputs[artifact] = sha((root / artifact).read_bytes())
        comparisons.extend(validate_packet(packet, reference, legacy))
        packets.append(packet)
    for path in ('tools/validate_daira_reviews.py', 'tools/parse_dairas_decrees.py',
                 'tools/check_release_readiness.py', 'tools/render_daira_review_evidence.py'):
        inputs[path] = sha((root / path).read_bytes())
    conflicts = [r for r in comparisons if r['outcome'] == 'assignment_conflict' and r['published_seat'] is not None]
    # Count only contradictions to the annex actually cited by the frozen field;
    # an earlier annex alone does not prove a present-day amendment/contradiction.
    conflicts = [r for r in conflicts if any(b['file'] == r['source_file']
                 for b in reference['communes'][r['code']]['daira']['basis'])]
    issue = {'id': 'DAIRA-2026.1-001', 'severity': 'critical', 'state': 'open',
             'title': 'Seat-anchor grouping shifts commune assignments despite correct counts',
             'confirmed_codes': sorted(r['code'] for r in conflicts),
             'confirmed_count': len(conflicts),
             'potential_scope': 'All 539 non-null daira assignments from the same extraction pipeline require cell-level re-audit; not all are asserted wrong.',
             'sources': [path for path, packet in zip(PACKETS, packets)
                         if any(r['packet_id'] == packet['packet_id'] for r in conflicts)],
             'confirmed_by_packet': {p['packet_id']: sum(r['packet_id'] == p['packet_id'] for r in conflicts)
                                     for p in packets if any(r['packet_id'] == p['packet_id'] for r in conflicts)},
             'cause': 'Legacy seat_match started blocks at the previous search cursor instead of the actual current-seat index.',
             'mitigation': 'Do not serve 2026.1 daira fields as production-validated; do not tag or publish this release as ready. Preserve frozen files and issue a reviewed successor.',
             'fix_scope': 'Parser regression corrected for candidate generation; no frozen extraction or release artifact regenerated.'}
    if not conflicts:
        raise ValueError('Expected known defect disappeared; review the advisory before changing readiness')
    advisory = {'schema_version': '1.0', 'updated': '2026-11-28', 'version': reference['version'],
                'reference_sha256': manifest['reference_sha256'], 'disclaimer': reference['disclaimer'],
                'production_readiness': 'blocked', 'affected_fields': ['daira'],
                'other_fields': 'Not invalidated by this advisory, but no independent blanket certification is implied.',
                'issues': [issue], 'details': 'validation/daira-review/REPORT.md',
                'policy': 'This is an out-of-band status advisory. It does not alter immutable release bytes or grant new legal grades.'}
    summaries = []
    for packet in packets:
        rows = [r for r in comparisons if r['packet_id'] == packet['packet_id']]
        summaries.append({'packet_id': packet['packet_id'], 'wilaya_code': packet['wilaya_code'],
                          'dairas': len(packet['groups']), 'communes': len(rows),
                          'historical_membership_sets_matching_legacy': sum(r['same_membership_set'] for r in rows),
                          'assignment_conflicts': sum(r['outcome'] == 'assignment_conflict' for r in rows),
                          'independent_review_pending': True, 'current_grade_promotions': 0})
    report = {'version': reference['version'], 'disclaimer': reference['disclaimer'],
              'reference_sha256': manifest['reference_sha256'], 'inputs': inputs,
              'production_readiness': 'blocked', 'issues': [issue],
              'packets': summaries, 'comparisons': comparisons, 'current_grade_promotions': 0}
    out = io.StringIO(newline='')
    columns = ['packet_id', 'code', 'printed_commune', 'legacy_seat', 'published_seat', 'reviewed_seat',
               'outcome', 'same_membership_set', 'source_file', 'pdf_page', 'printed_page', 'table_row',
               'source_locator', 'evidence_image', 'temporal_status', 'current_assignment_grade', 'version', 'disclaimer']
    writer = csv.DictWriter(out, columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(comparisons)
    files = {'report.json': encode(report), 'comparisons.csv': out.getvalue().encode(),
             'REPORT.md': render(report, packets).encode()}
    files['SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return report, advisory, files


def render(report, packets):
    lines = ['# مراجعة الدوائر: تحذير إصدار وتجربة توثيق', '',
             '> **حالة الإنتاج: محجوب لحقول الدوائر في 2026.1.** سلامة البصمة والأعداد ليست إثباتاً لصحة الإسناد.', '',
             report['disclaimer'], '',
             '## تعارضات موثقة بصرياً — مراجعة مستقلة معلقة', '',
             'أدرار: ج.ر 38/2021، ص8. الأغواط وباتنة: ج.ر 52/2026، ص10؛ المدية: ص13؛ تلمسان: ص11–12؛ تيارت: ص12؛ المسيلة: ص14؛ بسكرة: ص11. '
             'هذه مقارنة بالملحق الذي أحال إليه الحقل المنشور، لا إثباتاً لاستمرار الحكم دون تعديلات لاحقة.', '',
             'الخلل في `seat_match`: يبدأ المقطع عند مؤشر البحث السابق (`ptr`) بدلاً من موضع المقر الحالي (`idx`). '
             'فتنزاح البلديات التالية للمقر إلى المجموعة المجاورة، مع بقاء المجموع والتفرد صحيحين. '
             'الاختبارات السابقة أثبتت البنية وإعادة الإنتاج، لا صحة جميع حدود خلايا الجدول.', '',
             f"ثُبتت **{report['issues'][0]['confirmed_count']} إسنادات مخالفة** في الصفحات المقروءة. "
             'الإصلاح التالي مرشح موثق للمراجعة، وليس استبدالاً صامتاً ولا شهادة بسريان جميع الإسنادات حتى 2026.', '',
             '| البلدية | الرمز | في الإصدار | في خلية الملحق المشار إليه |', '|---|---|---|---|']
    for row in report['comparisons']:
        if row['published_seat'] is not None and row['outcome'] == 'assignment_conflict':
            lines.append(f"| {row['printed_commune']} | {row['code']} | {row['published_seat']} | {row['reviewed_seat']} |")
    lines += ['', '## تجربة وهران — ج.ر 41/1991، صفحة PDF 21 / مطبوعة 1311', '',
              'قُرئت **9 دوائر و26 بلدية** من الجدول المصوّر، وتطابقت مجموعات البلديات التسع مع '
              'الطبقة الثانوية السابقة. هذا سند تاريخي حقيقي، لكنه لا يثبت عدم وجود تعديلات بين 1991 و2026، '
              'ولذلك **صفر ترقيات إلى jo للوضع الحالي**. تبقى إسنادات وهران null في الإصدار الأصلي.', '',
              'يظهر المقر في المسح **BOUTLETIS** بينما البلدية **Boutlelis**؛ احتُفظ بالفرق '
              'وقُصّت صورة مكبرة له. هذا مثال على سبب رفض تعميم «أول اسم مطابق للمقر» بديلاً عن خطوط الجدول.', '']
    for packet in packets:
        source = packet['source']
        lines += [f"### {packet['packet_id']}", '',
                  f"[صفحة الدليل](../../{source['evidence_image']}) · [PDF](../../{source['file']}#page={source['pdf_page']})", '',
                  '| صف الحزمة | صفحة PDF / صف المصدر | المقر كما قرئ | البلديات: رمز التتبع / الاسم المطبوع |', '|---|---|---|---|']
        for group in packet['groups']:
            members = '؛ '.join(f"{c['code']} {c['name_printed']}" for c in group['communes'])
            basis = group.get('basis', source)
            locator = basis.get('locator', f"row:{group['table_row']}")
            lines.append(f"| {group['table_row']} | [ص{basis['pdf_page']}](../../{basis['evidence_image']}) / `{locator}` | {group['seat_printed']} | {members} |")
    lines += ['', '## ما تغير وما لم يتغير', '',
              '- `release-status.json` تحذير مستقل مرتبط ببصمة المرجع؛ لا إعادة كتابة لأي ملف تحت `releases/2026.1/`.',
              '- صحح مؤشر بداية المجموعة في المحلل، وصار يرفض المقر المفقود أو الملتبس أو البلديات الافتتاحية غير المسندة، '
              'بدلاً من إلحاقها بجارها. لا يكفي نجاح المطابقة لقبول الجدول دون مراجعة خلاياه.',
              '- المحلل القديم يتطلب الآن `--output-dir` منفصلاً، ويرفض الكتابة فوق مصادر الإصدار؛ '
              'مخرجاته موسومة `unreviewed_candidate` ولا تمحو الحالات غير المحسومة بتبرير إملائي.',
              '- رموز البلديات ليست مطبوعة في هذه الجداول؛ الربط بالرمز صريح وقابل للتدقيق، '
              'لكنه إعادة بناء تحتاج مراجعة مستقلة، لا سند JO رقمي مخترع.',
              '- القراءة البصرية أجراها الوكيل؛ لم تُنجز مراجعة بشرية مستقلة بعد. '
              'حزمة التوثيق تاريخية، ولا تضيف أسماء عربية ولا تعالج 858 اسماً ثانوياً.',
              '- العدد التركيبي 550 لا يصحح الإسنادات الخاطئة. يلزم إعادة تدقيق 539 إسناداً غير null '
              'من نفس خط الاستخراج؛ هذا نطاق خطر، لا ادعاء بأن جميعها خاطئة.', '',
              '## بوابة القبول', '',
              '```sh', 'python tools/validate_daira_reviews.py --check',
              'python tools/check_release_readiness.py  # يخرج 2: الإنتاج محجوب عمداً',
              'python tools/check_release_readiness.py --expect-blocked  # يتحقق من استمرار الحجب في CI',
              'python tools/build_release.py --check  # يثبت عدم تعديل الإصدار', '```', '',
              'نجاح CI يعني نجاح فحوص الاتساق والحجب، لا أن الإصدار أصبح جاهزاً للإنتاج.', '',
              '## التالي', '',
              '1. مراجعة مستقلة لجميع حزم القراءة والربط بالرموز.',
              '2. استكمال سلسلة تعديلات 91-306 لوهران وتوثيق الاستمرار دون الاستدلال بالصمت وحده.',
              '3. استخراج بقية ملحقي 2021/2026 وفق حدود الخلايا وتدقيق الاستثناءات، لا ترقيع أعداد المجموع.',
              '4. إنشاء إصدار مصحح جديد بفرق معلن؛ يبقى 2026.1 محفوظاً مع تحذيره. '
              'لا API ولا وسم نشر للإصدار المعيب.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, advisory, files = build()
    dest = ROOT / DEST
    if args.check:
        actual = {p.name: p.read_bytes() for p in dest.iterdir() if p.is_file()} if dest.exists() else {}
        if actual != files or not (ROOT / 'release-status.json').exists() or (ROOT / 'release-status.json').read_bytes() != encode(advisory):
            raise SystemExit('Stale daira review artifacts/advisory; rebuild the out-of-band review only.')
    else:
        dest.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (dest / name).write_bytes(data)
        (ROOT / 'release-status.json').write_bytes(encode(advisory))
    print(f"Review verified: {len(report['comparisons'])} historical bindings, {report['issues'][0]['confirmed_count']} confirmed release conflicts; readiness=BLOCKED; promotions=0")


if __name__ == '__main__':
    main()
