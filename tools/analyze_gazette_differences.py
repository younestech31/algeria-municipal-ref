#!/usr/bin/env python3
"""Reproduce the selected-gazette comparison without changing an immutable release."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YEARS = (1985, 1998, 2021, 2026)
OUTPUT = Path('analysis/gazette-differences')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()


def csv_bytes(rows, columns):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, columns, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: json.dumps(row[k], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                         if isinstance(row[k], (dict, list)) else row[k] for k in columns})
    return out.getvalue().encode()


def analyze(root=ROOT):
    root = Path(root)
    inputs = {}

    def read(path):
        data = (root / path).read_bytes()
        inputs[str(path)] = digest(data)
        return json.loads(data)

    release_dir = Path('releases/2026.1')
    reference = read(release_dir / 'reference.json')
    manifest = read(release_dir / 'manifest.json')
    if inputs[str(release_dir / 'reference.json')] != manifest['reference_sha256']:
        raise ValueError('Reference checksum mismatch')
    arabic = read(release_dir / 'arabic-provenance.json')
    audit = read(release_dir / 'audit.json')
    for name in ('arabic-provenance.json', 'audit.json'):
        if inputs[str(release_dir / name)] != manifest['files'][name]:
            raise ValueError(f'Release artifact checksum mismatch: {name}')
    legacy = read('extraction/reference_state_v3.json')
    actions98 = read('extraction/changes_1998.json')
    daira_diff = read('validation/dairas_diff.json')
    legal = read('docs/LEGAL_BASIS.json')
    for source in legal['sources']:
        for key in ('file', 'text_file'):
            if key in source:
                path = source[key]
                inputs[path] = digest((root / path).read_bytes())
    inputs['tools/analyze_gazette_differences.py'] = digest((root / 'tools/analyze_gazette_differences.py').read_bytes())
    new_names, annex_coverage = {}, {}
    for y in YEARS:
        annex = read(f'extraction/annexe_{y}_fr.json')
        sections = [s for s in annex['sections'] if 'wilaya_code' in s and s.get('communes')]
        listed = [c['code'] for s in sections for c in s['communes']]
        annex_coverage[str(y)] = {'wilaya_sections': len(sections),
                                 'wilaya_codes': sorted(s['wilaya_code'] for s in sections),
                                 'raw_listed_rows': len(listed),
                                 'commune_rows': sum(c != '1600' for c in listed),
                                 'excluded_city_entities': sum(c == '1600' for c in listed)}
        if len(listed) != len(set(listed)):
            raise ValueError(f'Duplicate annex code at {y}')
        if y in (2021, 2026):
            for section in sections:
                new_names[section['wilaya_code']] = section['wilaya_name']
    stages = {y: {} for y in YEARS}
    for final_code, rec in reference['communes'].items():
        identity = rec['history'][0]['code']['value']
        if final_code not in legacy['state']:
            raise ValueError('Reference/legacy coverage mismatch')
        legacy_events = {int(h['stage'].split('/')[-1][:4]): h for h in legacy['state'][final_code]['history']}
        for event in rec['history']:
            y = event['year']
            if y in legacy_events:
                old = legacy_events[y]
                if (old['code'], old['wilaya']) != (event['code']['value'], event['wilaya_code']['value']):
                    raise ValueError(f'History disagreement: {final_code}/{y}')
            if identity in stages[y]:
                raise ValueError('Duplicate original identity')
            stages[y][identity] = event
    snapshots = {}
    for y, state in stages.items():
        codes = [r['code']['value'] for r in state.values()]
        if len(codes) != 1541 or len(set(codes)) != 1541:
            raise ValueError(f'Invalid code bijection at {y}')
        grouped = defaultdict(list)
        for event in state.values():
            code, wilaya = event['code']['value'], event['wilaya_code']['value']
            if code[:2] != wilaya or code == '1600':
                raise ValueError(f'Invalid commune code {code}')
            grouped[wilaya].append(code)
        snapshots[str(y)] = {w: {'count': len(c), 'codes': sorted(c)} for w, c in sorted(grouped.items())}
    movements, text_changes, transitions = [], [], {}
    for before_year, after_year in zip(YEARS, YEARS[1:]):
        rows, lexical = [], []
        for identity in sorted(stages[before_year]):
            before, after = stages[before_year][identity], stages[after_year][identity]
            row = {'year': after_year, 'entity_code_1985': identity,
                   'from_wilaya': before['wilaya_code']['value'], 'to_wilaya': after['wilaya_code']['value'],
                   'from_code': before['code']['value'], 'to_code': after['code']['value'],
                   'name_before': before['name_fr']['value'], 'name_after': after['name_fr']['value'],
                   'basis_before': before['code']['basis'], 'basis_after': after['code']['basis'],
                   'match': after.get('match'), 'note': after['note'],
                   'version': reference['version'], 'disclaimer': reference['disclaimer']}
            if row['from_code'] != row['to_code'] or row['from_wilaya'] != row['to_wilaya']:
                rows.append(row)
            if row['name_before'] != row['name_after']:
                lexical.append({**row, 'classification': 'textual_difference_not_independent_proof_of_legal_renaming',
                                'basis_before': before['name_fr']['basis'], 'basis_after': after['name_fr']['basis']})
        flows = Counter((r['from_wilaya'], r['to_wilaya']) for r in rows if r['from_wilaya'] != r['to_wilaya'])
        donors = []
        for w in sorted({a for a, b in flows}):
            before_codes = set(snapshots[str(before_year)][w]['codes'])
            after_codes = set(snapshots[str(after_year)].get(w, {}).get('codes', []))
            outgoing = {r['from_code'] for r in rows if r['from_wilaya'] == w and r['to_wilaya'] != w}
            if before_codes - after_codes != outgoing:
                raise ValueError(f'Code-diff does not reconcile {after_year}/{w}')
            donors.append({'wilaya': w, 'before': len(before_codes), 'outgoing': len(outgoing),
                           'after': len(after_codes), 'removed_codes': sorted(outgoing)})
        transitions[str(after_year)] = {
            'from_year': before_year, 'to_year': after_year,
            'wilayas_before': len(snapshots[str(before_year)]), 'wilayas_after': len(snapshots[str(after_year)]),
            'wilaya_transfers': sum(flows.values()),
            'actual_code_changes': sum(r['from_code'] != r['to_code'] for r in rows),
            'within_wilaya_code_changes': sum(r['from_code'] != r['to_code'] and r['from_wilaya'] == r['to_wilaya'] for r in rows),
            'textual_name_changes': len(lexical), 'donor_count': len(donors), 'donors': donors,
            'flows': [{'from': a, 'to': b, 'count': n, 'to_name': new_names.get(b, 'GGA'),
                       'from_codes': sorted(r['from_code'] for r in rows if r['from_wilaya'] == a and r['to_wilaya'] == b),
                       'to_codes': sorted(r['to_code'] for r in rows if r['from_wilaya'] == a and r['to_wilaya'] == b)}
                      for (a, b), n in sorted(flows.items())],
        }
        movements.extend(rows)
        text_changes.extend(lexical)
    legacy98 = Counter(r['action'] for r in actions98['changes'])
    # An action label in an earlier reconstruction is not a numeric code change.
    same98 = [r for r in actions98['changes'] if r['action'] == 'recode_GGA']
    transitions['1998']['legacy_action_labels'] = dict(legacy98)
    transitions['1998']['recode_GGA_with_actual_code_change'] = sum(r['code_1985'] != r['code_1998'] for r in same98)
    stable_recent = []
    stable_entire_chain = []
    for n in range(1, 49):
        w = f'{n:02d}'
        code_sets = [set(snapshots[str(y)][w]['codes']) for y in YEARS]
        if code_sets[1] == code_sets[2] == code_sets[3]:
            stable_recent.append(w)
        if code_sets[0] == code_sets[1] == code_sets[2] == code_sets[3]:
            stable_entire_chain.append(w)
    totals = {y: sum(w['count'] for w in ws.values()) for y, ws in snapshots.items()}
    result = {'version': reference['version'], 'disclaimer': reference['disclaimer'],
              'scope': 'Selected gazette layers 44/1985, 23/1998, 79/2021, 58/2026 plus their legal basis and separate daira layer; no national replacement annex is claimed.',
              'reference_sha256': manifest['reference_sha256'], 'inputs': dict(sorted(inputs.items())),
              'national_totals': totals, 'annex_coverage': annex_coverage,
              'snapshots': snapshots, 'transitions': transitions,
              'movements': movements, 'textual_name_changes': text_changes,
              'unchanged_code_sets_1998_to_2026': stable_recent,
              'unchanged_code_sets_1985_to_2026': stable_entire_chain,
              'dairas': {'reconstructed_total': audit['daira_counts']['reconstruction'],
                         'per_source': audit['daira_counts']['by_source'],
                         'jo_direct_dairas': reference['counts']['jo_dairas'],
                         'secondary_dairas': reference['counts']['secondary_dairas'],
                         'communes_without_jo_daira': reference['counts']['communes_without_jo_daira'],
                         'secondary_claims': {'glama': 553, 'repo_csv': 545},
                         'discrepancies': daira_diff['jo_vs_repo'],
                         'requested_05_vs_recorded_30': 'unresolved; preserve recorded 30, do not silently substitute 05'},
              'arabic_grades': arabic['grades'], 'legal_sources': legal['sources']}
    count_rows = [{'wilaya_code': f'{n:02d}', **{str(y): snapshots[str(y)].get(f'{n:02d}', {}).get('count', 0) for y in YEARS},
                   'version': reference['version'], 'disclaimer': reference['disclaimer']} for n in range(1, 70)]
    cols = ['year', 'entity_code_1985', 'from_wilaya', 'to_wilaya', 'from_code', 'to_code',
            'name_before', 'name_after', 'basis_before', 'basis_after', 'match', 'note', 'version', 'disclaimer']
    files = {'report.json': encode(result), 'REPORT.md': render(result).encode(),
             'code-movements.csv': csv_bytes(movements, cols),
             'name-differences.csv': csv_bytes(text_changes, cols + ['classification']),
             'wilaya-counts.csv': csv_bytes(count_rows, ['wilaya_code', *map(str, YEARS), 'version', 'disclaimer'])}
    files['SHA256SUMS'] = ''.join(f'{digest(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return result, files


def render(report):
    lines = ['# فروق أعداد الجريدة المرتبطة بالمرجع البلدي', '', f"> {report['disclaimer']}", '',
             'تحليل مولّد من تاريخ الإصدار `2026.1`، مطابق لرموز وانتماءات `reference_state_v3.json`؛ ليس إصدار بيانات جديداً.',
             'النطاق أربعة ملاحق للمؤشر وأسانيدها القانونية، لا مقارنة عامة بين الجرائد. النسخة `2026.1` لم تُعدّل.', '',
             '## 1. الفصل بين القانون والمؤشر', '',
             '| السند | دوره وحدوده |', '|---|---|']
    for source in report['legal_sources']:
        pages = ', '.join(map(str, source['pages'])) if source['pages'] else 'غير مفحوصة على مستوى المادة'
        suffix = f"#page={source['pages'][0]}" if source['pages'] else ''
        lines.append(f"| [{source['instrument']}](../../{source['file']}{suffix}) — ج.ر {source['issue']}/{source['year']}، ص PDF {pages} | {source['role_ar']} |")
    lines += ['', '### نطاق الملاحق الأربعة، لا عدد النقلات فقط', '',
              '| ملحق المؤشر | أقسام الولايات المنشورة | صفوف البلديات | كيان مدينة مستبعد | السند |',
              '|---|---:|---:|---:|---|']
    for year, issue, date, pages in ((1985, 44, '23/10/1985', '9–30'),
                                    (1998, 23, '19/04/1998', '9–11'),
                                    (2021, 79, '17/10/2021', '13–19'),
                                    (2026, 58, '12/08/2026', '8–25')):
        coverage = report['annex_coverage'][str(year)]
        lines.append(f"| {year} | {coverage['wilaya_sections']} | {coverage['commune_rows']} | {coverage['excluded_city_entities']} | [ج.ر {issue}، {date}](../../data/raw/{year}/F{year}{issue:03d}.pdf)، ص PDF {pages} |")
    lines += ['', 'صفوف 2021 البالغ عددها 162 تشمل المحتفظ بها والمنقولة (59 نقلة فقط)؛ '
              'وصفوف 2026 البالغ عددها 404 تشمل المحتفظ بها والمنقولة (108 نقلات فقط). '
              'صفوف 1998 الخام 143، لكن 1600 كيان مدينة لا بلدية، فيبقى 142 صف بلدية. '
              'لذلك لا يجوز مساواة حجم الملحق الجزئي بعدد النقلات ولا بالإجمالي الوطني.', '',
              'الملاحق 44/1985 و23/1998 و79/2021 و58/2026 تمثل المؤشر الأصلي وتعديلاته. '
              'ج.ر 79/2021 لا ينشئ الولايات العشر بمفرده، ولا ج.ر 58/2026 ينشئ الإحدى عشرة بمفرده. '
              'لا يُستنتج من بقاء الرموز دون تغيير أن جميع النصوص القانونية الأخرى لم تمس الولاية.', '',
              'تواريخ 2021 و2026 في الجداول هي طبقات المؤشر، لا التاريخ الوحيد للوجود القانوني أو لاكتمال نقل الاختصاصات. '
              'أجل 31/12/2026 منصوص عليه؛ اعتبار 01/01/2027 بدءاً آلياً لكل الآثار ليس نتيجة أثبتها هذا التحليل. '
              'ولا نعتمد تقدير «نحو 1540» لسنة 1984: العدّ المعاد بناؤه هنا يبدأ بملحق 1985.', '',
              '## 2. المحصلة العددية الدقيقة', '',
              '| الطبقة | البلديات | الولايات | نقل بين الولايات | تغيّر رمز فعلي | تغيّر رمز داخل الولاية | فروق نصية للاسم الفرنسي |',
              '|---|---:|---:|---:|---:|---:|---:|', '| 1985 | 1541 | 48 | — | — | — | — |']
    for year, t in report['transitions'].items():
        lines.append(f"| {year} | {report['national_totals'][year]} | {t['wilayas_after']} | {t['wilaya_transfers']} | {t['actual_code_changes']} | {t['within_wilaya_code_changes']} | {t['textual_name_changes']} |")
    lines += ['', '**تمييز 1998:** التصنيف التاريخي `recode_GGA=33` إعادة نشر/تثبيت لبلديات الجزائر '
              'الـ33، لكن عدد التغيرات الرقمية داخل هذه الفئة **0**. النقل الفعلي 24 = 4 من 09 + 6 من 35 + 14 من 42. '
              'النطاق المنقول من تيبازة هو **1644–1657**، لا يبدأ من 1646. '
              'سجل `1624` يبقى `1624` عند الانتقال من Bains Romains إلى Hammamet؛ `1644` هو Aïn Bénian المنقول.', '',
              'الاختلاف النصي قد يكون همزة فرنسية/تهجئة/قراءة OCR أو اسماً تاريخياً مختلفاً؛ '
              'ليس كل اختلاف نصي مرسوماً مستقلاً بإعادة تسمية. '
              'مجموع النقلات 191 حدثاً في السلسلة (24 + 59 + 108)، لا زيادة في عدد البلديات.', '']
    for year, t in report['transitions'].items():
        lines += [f'## 3 — طبقة {year} مقارنة بطبقة {t["from_year"]}', '',
                  f"عدد الولايات المانحة: **{t['donor_count']}**. الأسماء المعروضة للوجهة مأخوذة من الاستخراج؛ الرموز هي مفاتيح المطابقة.", '',
                  '| من | إلى | الاسم في الاستخراج | العدد |', '|---|---|---|---:|']
        for flow in t['flows']:
            lines.append(f"| {flow['from']} | {flow['to']} | {flow['to_name']} | {flow['count']} |")
        lines += ['', '| المانحة | قبل | خرج | بعد | رموز المصدر التي خرجت |', '|---|---:|---:|---:|---|']
        for donor in t['donors']:
            lines.append(f"| {donor['wilaya']} | {donor['before']} | {donor['outgoing']} | {donor['after']} | {', '.join(donor['removed_codes'])} |")
        lines += ['', '<details>', '<summary>كل النقلات رمزاً برمز، مع الاسم قبل/بعد</summary>', '',
                  '| رمز 1985 للتتبع | المصدر | الوجهة | الاسم قبل | الاسم بعد |', '|---|---|---|---|---|']
        for row in report['movements']:
            if row['year'] == int(year):
                lines.append(f"| {row['entity_code_1985']} | {row['from_code']} | {row['to_code']} | {row['name_before']} | {row['name_after']} |")
        lines += ['', '</details>', '']
    lines += ['## 4. الولايات بلا فرق مجموعة رموز', '',
              'من بعد طبقة 1998 إلى 2026: ' + '، '.join(report['unchanged_code_sets_1998_to_2026']) + '.', '',
              'عبر السلسلة كاملة منذ 1985: ' + '، '.join(report['unchanged_code_sets_1985_to_2026']) + '.', '',
              'هذا حكم عن مجموعات الرموز في الملاحق المحددة، لا عن جميع الحدود أو الأسماء أو النصوص الإدارية. '
              '09 و16 و35 و42 لها حركة في 1998 فقط ضمن هذه السلسلة.', '',
              '## 5. الدوائر وFR/AR: طبقتان منفصلتان عن فرق الرموز', '',
              '- الإجمالي التركيبي 550 دائرة، لا 550 بلدية ولا 550 دائرة موثقة مباشرة على مستوى الصف: '
              '210 دائرة من الملحقين و340 من المستودع الثانوي؛ 1002 إسناد بلدية يبقى بلا دائرة JO في `2026.1`.',
              '- دعاوى 553 و545 محفوظة كمقارنات ثانوية. الفروق المسجلة تخص 30 و33 و55 و58؛ '
              'ذكر 05 بدلاً من 30 في الطلب غير محسوم، ولا يُستبدل الدليل بصمت.',
              '- العربية: `jo=682` و`jo_alias=1` (4241) و`secondary=858`. إجمالي ما نُسب للجريدة سابقاً 683، '
              'لكنه ليس 683 نقلاً حرفياً. لا تُرقّى العربية الثانوية استناداً إلى تشابه الاسم.',
              '- لا قاعدة قانونية هنا تعطي الفرنسية أسبقية آلية على الأصل العربي؛ الفرنسية موسومة في ملفاتها بأنها ترجمة. '
              'مطابقة الرموز مع الفرنسية المدققة إجراء استخراج، لا حكم بالتفوق القانوني. يُحفظ خلاف الطبعتين '
              'وتوثّق القراءة المختارة، والتصحيح ليس `jo` حرفياً لمجرد رجحانه.',
              '- فروق بنى/بني و«المقارين» ونحوها تتبع ملحقها وحقلها تحديداً (بعضها من طبقة الدوائر)، '
              'ولا تُعمّم على جميع الأسماء أو على ملحق مؤشر آخر.', '',
              '## 6. المنهج وحدود الاستدلال', '',
              '1. نثبّت هوية تتبع داخلية برمز 1985، ثم نقارن نفس الكيان عبر أربع لقطات. '
              'لا نفرّق مجموعتي الرموز الوطنيتين وحدهما: الرمز قد يتكرر لكيان آخر تاريخياً.',
              '2. نتحقق من تفرد 1541 رمزاً في كل لقطة، ومن البادئة والانتماء ومن غياب 1600 (كيان مدينة الجزائر). '
              'لكل مانحة نثبت أن رموز قبل ناقص رموز بعد تساوي رموز النقلات الخارجة.',
              '3. أساس كل نقلة محفوظ في `code-movements.csv` و`report.json`، ونطاق الصفحة موصوف كما في الإصدار: '
              '`annex_range` ليس صفحة صف محددة. `match/note` استنتاجات المستودع وليسا اقتباساً تشريعياً.',
              '4. الأسماء من التاريخ الحرفي للإصدار. الفروق الـ25 بين القراءة الأحدث ودمج v3 تظل في تدقيق الإصدار؛ '
              'الألياس الـ151 لا تُحل محل الأسماء هنا. لا يُرقّى القياس أو fuzzy إلى سند تشريعي جديد.',
              '5. إصدار 1985 ضعيف OCR و1998 بصري في مواضع كثيرة؛ 2021/2026 أسهل نصياً '
              'مع مشاكل RTL. هذا التحليل لا يعيد OCR ولا يزعم إعادة تدقيق كل صورة PDF.', '',
              '## 7. الملفات وإعادة الإنتاج', '',
              '- `report.json`: اللقطات ورموز كل ولاية، النقلات، الأسانيد، وفهرس مصادر قانونية ببصمات المدخلات.',
              '- `code-movements.csv`: 191 نقلة/تغيير رمز مع أساس قبل/بعد، محفوظة الأصفار كنص.',
              '- `name-differences.csv`: الفروق النصية الفرنسية، لا قائمة قرارات إعادة تسمية.',
              '- `wilaya-counts.csv`: 69 ولاية × أربع طبقات؛ الصفر يعني غير موجودة في تلك اللقطة.',
              '- `SHA256SUMS`: بصمات هذه المخرجات فقط؛ لا تعديل ولا استبدال لبصمات الإصدار.', '',
              '```sh', 'python tools/analyze_gazette_differences.py', 'python tools/analyze_gazette_differences.py --check',
              '(cd analysis/gazette-differences && sha256sum -c SHA256SUMS)', 'python tools/build_release.py --check', '```', '',
              'فهرس الأسانيد المختارة: [`docs/LEGAL_BASIS.json`](../../docs/LEGAL_BASIS.json). '
              'بصمة المرجع الذي حُلّل:', '', f"`{report['reference_sha256']}`", '',
              'هذا تقرير تحليلي مشتق قابل لإعادة البناء، وليس إصداراً قانونياً جديداً ولا نشراً حكومياً.']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = analyze()
    destination = ROOT / OUTPUT
    if args.check:
        actual = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()} if destination.exists() else {}
        if actual != files:
            raise SystemExit('Analysis artifacts are missing or stale; rebuild the derived report, not the immutable release.')
    else:
        destination.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (destination / name).write_bytes(data)
    print('Verified selected-gazette differences: ' + ', '.join(f"{y}={t['wilaya_transfers']} transfers" for y, t in report['transitions'].items()))


if __name__ == '__main__':
    main()
