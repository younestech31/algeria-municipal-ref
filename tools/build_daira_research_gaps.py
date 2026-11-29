#!/usr/bin/env python3
"""Build a conservative research coverage ledger, never a legal-chain certificate.

Offline and dependency-free. Gazette identifiers parsed from filenames are planning
metadata only; editions/copies of one issue are grouped, not independent coverage.
No commune/daira values or release files are written.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = Path('extraction/daira-continuity-research.json')
CORPUS = Path('analysis/daira-continuity/local-text-search.json')
DEST = Path('analysis/daira-continuity')


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def issue_hint(path):
    """Return filename hints only. Unknown aliases stay unknown, not invented."""
    name = Path(path).name
    hit = re.fullmatch(r'[AF](\d{4})(\d{3})\.pdf', name)
    if hit:
        return int(hit[1]), int(hit[2])
    hit = re.match(r'(\d{4})-\d{2}-\d{2}_JO(\d{3})_', name)
    if hit:
        return int(hit[1]), int(hit[2])
    hit = re.fullmatch(r'jo(\d+)_(\d{4})_douane\.pdf', name)
    if hit:
        return int(hit[2]), int(hit[1])
    return None


def validate_research(data, root=ROOT):
    if (data['status'] != 'research_navigation_only' or data['chain_complete'] is not False
            or data['release_eligible'] is not False or data['independent_review_pending'] is not True):
        raise ValueError('Research cannot assert legal completeness or acceptance')
    if data['period'] != {'first_year': 1991, 'last_year': 2026}:
        raise ValueError('Review any change to the bounded period')
    discovery = data['secondary_discovery']
    paths = [r['path'] for r in discovery['results']]
    if len(paths) != len(set(paths)):
        raise ValueError('Duplicate secondary result')
    for result in discovery['results']:
        if result['evidence_grade'] != 'secondary_navigation_only' or result['primary_verified_by_this_search'] is not False:
            raise ValueError('Secondary discovery cannot become primary evidence')
        expected = f"https://github.com/{discovery['repository']}/blob/{discovery['ref']}/{result['path']}"
        if result['url'] != expected or not re.fullmatch(r'[a-f0-9]{40}', result['git_blob_sha']):
            raise ValueError('Secondary evidence must be pinned to its recorded repository revision')
    for query in discovery['queries']:
        if query['returned_count'] != len(paths) or query['total_count'] < query['returned_count']:
            raise ValueError('Search result counts do not reconcile')
    for witness in data['local_visual_screening']:
        source = root / witness['source_file']
        if sha(source.read_bytes()) != witness['source_sha256']:
            raise ValueError('Local source digest mismatch')
        if witness['reviewer'] != 'agent' or witness['classification'] not in (
                'contents_screen_only', 'related_administrative_district_instrument'):
            raise ValueError('Bounded visual screening is not independent annex acceptance')
        for page in witness['pages']:
            if page['pdf_page'] < 1 or not (root / page['evidence_image']).is_file():
                raise ValueError('Missing bounded visual witness')
    for task in data['open_tasks']:
        if task['status'] != 'open':
            raise ValueError('Gap closure requires a separately reviewed acceptance design')
    return data


def build(root=ROOT):
    root = Path(root)
    research = validate_research(json.loads((root / RESEARCH).read_text()), root)
    corpus = json.loads((root / CORPUS).read_text())
    pdf_paths = sorted(p.relative_to(root).as_posix() for p in (root / 'data/raw').rglob('*.pdf'))
    if [c['file'] for c in corpus['corpus']] != pdf_paths:
        raise ValueError('Refresh bounded PDF search before planning gaps')
    for c in corpus['corpus']:
        if sha((root / c['file']).read_bytes()) != c['sha256']:
            raise ValueError(f"Stale corpus source: {c['file']}")
    first, last = research['period']['first_year'], research['period']['last_year']
    years, unassigned, outside = [], [], []
    grouped = {year: {} for year in range(first, last + 1)}
    for item in corpus['corpus']:
        hint = issue_hint(item['file'])
        if hint is None:
            unassigned.append(item['file'])
        elif not first <= hint[0] <= last:
            outside.append(item['file'])
        else:
            grouped[hint[0]].setdefault(hint[1], []).append(item)
    for year, issues in grouped.items():
        sources = [c for copies in issues.values() for c in copies]
        years.append({'year': year, 'catalogue_complete': False,
                      'status': 'selected_issue_files_only' if issues else 'no_identified_issue_file',
                      'issue_identifiers_from_filenames': sorted(issues),
                      'distinct_issue_hints': len(issues), 'pdf_paths': len(sources),
                      'pages': sum(c['page_count'] for c in sources),
                      'empty_text_pages': sum(len(c['empty_text_pages']) for c in sources),
                      'matching_pages': sum(len(c['matching_pages']) for c in sources),
                      'issues': [{'issue': issue, 'files': [c['file'] for c in copies]}
                                 for issue, copies in sorted(issues.items())]})
    inputs = {str(path): sha((root / path).read_bytes()) for path in
              [RESEARCH, CORPUS, Path('tools/build_daira_research_gaps.py')]}
    report = {'schema_version': '1.0', 'status': 'research_gaps_open', 'chain_complete': False,
              'release_eligible': False, 'independent_review_pending': True,
              'period': research['period'], 'inputs': inputs,
              'limitations': ['Filename issue identifiers are unverified planning hints, not a complete gazette catalogue.',
                             'Different editions, excerpts and mirrors of one issue do not increase distinct issue coverage.',
                             'Page totals include duplicate copies; no annual completeness denominator is known.',
                             'Years with files are still incomplete; no identified file is not proof of no legal act.'],
              'summary': {'years': len(years), 'years_without_identified_issue_file': sum(not y['issues'] for y in years),
                          'years_certified_complete': 0, 'local_pdf_paths': len(pdf_paths),
                          'in_period_identified_pdf_paths': sum(y['pdf_paths'] for y in years),
                          'unassigned_pdf_paths': len(unassigned), 'outside_period_pdf_paths': len(outside),
                          'distinct_issue_hints': sum(y['distinct_issue_hints'] for y in years)},
              'years': years, 'unassigned_files': unassigned, 'outside_period_files': outside,
              'open_tasks': research['open_tasks']}
    lines = ['# فجوات البحث القانوني للدوائر — لا شهادة اكتمال', '',
             'السنوات 1991–2026؛ هذا فهرس تخطيط مبني على أسماء الملفات وبصماتها، لا سجل نشر رسمي.',
             'الأعداد المتكررة والطبعات العربية/الفرنسية تجمع تحت معرف واحد. أعداد الصفحات تشمل النسخ المتكررة.',
             'لا نعرف إجمالي أعداد كل سنة؛ لذلك لا توجد نسبة اكتمال ولا سنة معتمدة مكتملة.', '',
             f"**{report['summary']['years_without_identified_issue_file']} من {len(years)} سنة بلا ملف عدد محدد الهوية في هذه المجموعة.** جميع الفجوات القانونية مفتوحة.", '',
             '| السنة | معرفات الأعداد من أسماء الملفات فقط | مسارات PDF | صفحات بلا نص / مجموع الصفحات | الحالة |',
             '|---|---|---|---|---|']
    for year in years:
        issues = '، '.join(str(n) for n in year['issue_identifiers_from_filenames']) or '—'
        status = 'ملفات منتقاة، غير مكتمل' if year['issues'] else 'لا ملف عدد محدد الهوية'
        lines.append(f"| {year['year']} | {issues} | {year['pdf_paths']} | {year['empty_text_pages']} / {year['pages']} | {status} |")
    lines += ['', '## حدود ومهام', '',
              '- راجع [الملاحظات القانونية](../../docs/DAIRA_LEGAL_CONTINUITY.md) و[سجل البحث الجديد](../../extraction/daira-continuity-research.json).',
              '- البحث الثانوي على GitHub لا يغطي الأعداد المصورة قبل 2002 ولا يثبت غياب تعديلات أو استدراكات.',
              '- فرز فهرسي العددين 7 و8 لسنة 1992 لا يعني قراءة جميع موادهما أو إغلاق سنة 1992.',
              '- مرسوم 97-292: PDF ص5 / المطبوعة 5، رغم إحالة الفهرس في ص2 إلى ص4؛ مقاطعات إدارية، لا تحويل تلقائي إلى دوائر حالية.',
              '- لا ملف أولي جديد نُزّل في هذه الخطوة؛ الوصول المباشر إلى مضيف الجريدة خارج نطاق الاتصال المسموح في البيئة.', '',
              '### مسارات لا يمكن تعيين عددها من الاسم وحده', '', *[f'- `{p}`' for p in unassigned], '',
              '### المهام المفتوحة', '']
    lines += [f"- **{t['id']}** (أولوية {t['priority']}) — {t['scope']}: {t['action']}" for t in research['open_tasks']]
    lines += ['', 'الإنتاج محجوب؛ لا تغيير لـ2026.1 ولا ترقيات للحقول ولا توقيع مراجعة مستقلة.', '']
    files = {'research-gaps.json': encode(report), 'RESEARCH_GAPS.md': '\n'.join(lines).encode()}
    files['RESEARCH_GAPS_SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return report, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    for name, data in files.items():
        dest = ROOT / DEST / name
        if args.check:
            if not dest.is_file() or dest.read_bytes() != data:
                raise SystemExit(f'Stale research gap artifact: {name}')
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
