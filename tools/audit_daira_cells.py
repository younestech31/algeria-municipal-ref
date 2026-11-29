#!/usr/bin/env python3
"""Audit all 539 non-null daira fields against UNREVIEWED geometric cell candidates.

Standard-library checks consume the pinned snapshot; only its producer needs
PyMuPDF. Candidate disagreements are not automatically confirmed corrections.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = 'extraction/candidates/daira_cells_v1.json'
DEST = Path('analysis/daira-cell-audit')
IDENTITIES = 'extraction/reviewed_daira_identities.json'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def norm(text):
    return ''.join(c.lower() for c in unicodedata.normalize('NFKD', text)
                   if c.isalpha() and not unicodedata.combining(c))


def add_name(index, name, binding):
    key = norm(name)
    if key:
        records = index.setdefault(key, {})
        records.setdefault(binding['final_code'], binding)


def name_indexes(reference, aliases, packets):
    indexes, expected = {}, defaultdict(set)
    for year in (2021, 2026):
        for final_code, record in reference['communes'].items():
            event = next(e for e in record['history'] if e['year'] == year)
            wilaya, source_code = event['wilaya_code']['value'], event['code']['value']
            index = indexes.setdefault((year, wilaya), {})
            expected[year, wilaya].add(final_code)
            base = {'source_code': source_code, 'final_code': final_code}
            add_name(index, event['name_fr']['value'], {**base, 'method': 'source_stage_name_normalized',
                     'basis': event['name_fr']['basis']})
            for earlier in reversed(record['history']):
                if earlier['year'] < year:
                    add_name(index, earlier['name_fr']['value'], {**base, 'method': 'earlier_stage_name_normalized',
                             'basis': earlier['name_fr']['basis']})
            alias = aliases.get(final_code)
            if alias:
                add_name(index, alias['alias_fr'], {**base, 'method': 'documented_secondary_alias_bridge',
                         'basis': [{'file': 'validation/alias_152.json', 'locator': f'code:{final_code}',
                                    'evidence': alias['evidence']} ]})
    for path, packet in packets:
        year, wilaya = packet['source']['year'], packet['wilaya_code']
        if year not in (2021, 2026):
            continue
        for group in packet['groups']:
            for commune in group['communes']:
                final_code = commune['code']
                if final_code not in expected[year, wilaya]:
                    raise ValueError('Reviewed crosswalk is outside its source-stage wilaya')
                event = next(e for e in reference['communes'][final_code]['history'] if e['year'] == year)
                add_name(indexes[year, wilaya], commune['name_printed'],
                         {'source_code': event['code']['value'], 'final_code': final_code,
                          'method': 'agent_visual_crosswalk_independent_review_pending',
                          'basis': [{'file': path, 'pdf_page': group.get('basis', packet['source'])['pdf_page'], 'table_row': group['table_row']}]})
    return indexes, expected


def identity_sources(item):
    """All primary and (when present) explicitly cited historical page witnesses."""
    return {**item['sources'], **{f'historical_{k}': v for k, v in
                                 item.get('historical_index', {}).get('sources', {}).items()}}


def validate_identity_review(review, reference, snapshot):
    """Validate explicit, manually read bilingual bridges, never edit-distance aliases.

    Evidence text is a recorded agent transcription, NOT an independent approval.
    Arabic names here are limited identity evidence, not a new Arabic release.
    """
    if (review['review_method'] != 'agent_visual_parallel_gazette_transcription' or
        review['independent_review_pending'] is not True or review['release_eligible'] is not False or
        review['current_assignment_grade'] is not None):
        raise ValueError('Identity review must remain an agent-only non-release review')
    seen, accepted = set(), []
    for item in review['records']:
        key = item['year'], item['wilaya_code'], item['daira_member_fr']
        if key in seen:
            raise ValueError('Duplicate identity bridge')
        seen.add(key)
        code = item['code']
        event = next(e for e in reference['communes'][code]['history'] if e['year'] == item['year'])
        if event['wilaya_code']['value'] != item['wilaya_code'] or event['code']['value'] != code:
            raise ValueError('Identity bridge code/wilaya must match the indexed stage')
        sources = item['sources']
        if set(sources) != {'daira_fr', 'daira_ar', 'index_fr', 'index_ar'}:
            raise ValueError('Identity bridge requires both editions of both annexes')
        tables = [t for t in snapshot['tables'] if any(f"{t['id']}:{r['row']}" == item['group_id'] for r in t['rows'])]
        if len(tables) != 1:
            raise ValueError('Identity bridge must cite an explicit cell group')
        table = tables[0]
        row = next(r for r in table['rows'] if f"{table['id']}:{r['row']}" == item['group_id'])
        # Strip only the printed bullet; preserve the name spelling literally.
        lines = [re.sub(r'^[-–•]\s*', '', line.strip()) for line in row['communes_cell'].splitlines()]
        if (table['year'] != item['year'] or table['wilaya_code'] != item['wilaya_code'] or
            sources['daira_fr']['file'] != table['source_file'] or
            sources['daira_fr']['pdf_page'] != table['pdf_page'] or
            sources['daira_fr']['locator'] != item['group_id'] or
            sources['daira_ar']['locator'] != f"wilaya:{item['wilaya_code']}/member:{item['daira_member_ar']}" or
            norm(row['seat_cell']) != norm(item['daira_seat_fr']) or item['daira_member_fr'] not in lines):
            raise ValueError('Identity bridge does not match its literal source cell')
        if (any(sources[k]['locator'] != f'commune:{code}' for k in ('index_fr', 'index_ar')) or
            item['index_name_fr'] != event['name_fr']['value'] or
            not any(b['file'] == sources['index_fr']['file'] and b['page'] == sources['index_fr']['pdf_page']
                    and b['locator'] == f'commune:{code}' for b in event['name_fr']['basis'])):
            raise ValueError('Identity bridge must cite the indexed name/code row, not legacy daira')
        for kind in ('daira', 'index'):
            if sources[f'{kind}_ar']['file'] != sources[f'{kind}_fr']['file'].replace('/F', '/A'):
                raise ValueError('Identity bridge must pair Arabic and French editions of the same issue')
        for basis in identity_sources(item).values():
            expected = f"evidence/dairas/identity-research/{Path(basis['file']).stem}-p{basis['pdf_page']:02}.png"
            if basis['evidence_image'] != expected or basis['printed_page'] < 1:
                raise ValueError('Identity evidence page/image mismatch')
        if item['status'] == 'matched_parallel_arabic':
            if item['daira_member_ar'] != item['index_name_ar']:
                raise ValueError('Identity bridge requires exact Arabic equality; no singularization/fuzzy match')
            accepted.append(item)
        elif item['status'] == 'matched_parallel_arabic_historical_index':
            historical = item.get('historical_index')
            if not historical or historical['year'] >= item['year']:
                raise ValueError('Historical bridge requires an explicitly earlier index')
            previous = next((e for e in reference['communes'][code]['history']
                             if e['year'] == historical['year']), None)
            witnesses = historical['sources']
            if (previous is None or historical['source_code'] != previous['code']['value'] or
                historical['index_name_fr'] != previous['name_fr']['value'] or
                historical['index_name_fr'] != item['index_name_fr'] or
                item['daira_member_ar'] != historical['index_name_ar'] or
                set(witnesses) != {'index_fr', 'index_ar'} or
                witnesses['index_ar']['file'] != witnesses['index_fr']['file'].replace('/F', '/A') or
                any(b['locator'] != f"commune:{historical['source_code']}" for b in witnesses.values()) or
                not any(b['file'] == witnesses['index_fr']['file'] and
                        b['page'] == witnesses['index_fr']['pdf_page'] and
                        b['locator'] == f"commune:{historical['source_code']}" for b in previous['name_fr']['basis'])):
                raise ValueError('Historical bridge requires literal Arabic and French names plus indexed old/new codes')
            # The named earlier row must identify only this entity in its source-stage wilaya.
            same_named = {c for c, r in reference['communes'].items() for e in r['history']
                          if e['year'] == historical['year'] and
                          e['wilaya_code']['value'] == previous['wilaya_code']['value'] and
                          e['name_fr']['value'] == historical['index_name_fr']}
            current_named = {c for c, r in reference['communes'].items() for e in r['history']
                             if e['year'] == item['year'] and e['wilaya_code']['value'] == item['wilaya_code']
                             and e['name_fr']['value'] == item['index_name_fr']}
            if same_named != {code} or current_named != {code}:
                raise ValueError('Historical name/code bridge is ambiguous')
            accepted.append(item)
        elif item['status'] != 'pending_additional_identity_evidence':
            raise ValueError('Unknown identity review status')
    return accepted


def add_identity_bridges(indexes, bridges):
    for item in bridges:
        index = indexes[item['year'], item['wilaya_code']]
        if index.get(norm(item['daira_member_fr'])):
            raise ValueError('Explicit bridge must not override an existing name binding')
        add_name(index, item['daira_member_fr'], {
            'source_code': item['code'], 'final_code': item['code'],
            'method': 'agent_parallel_gazette_identity_bridge_independent_review_pending',
            'basis': [{'file': IDENTITIES, 'locator': f"code:{item['code']}"}, *identity_sources(item).values()]})


def split_members(cell, index):
    """Preserve bullet boundaries; join unbulleted wraps only on unique explicit names.

    No fuzzy matching, no use of a previous daira assignment as identity evidence,
    and no resolving ambiguity by discarding already-used commune codes.
    """
    lines = [line.strip() for line in cell.splitlines() if line.strip()]
    bullet = re.compile(r'^[-–•]\s*')
    chunks = []
    if any(bullet.match(line) for line in lines):
        for line in lines:
            if bullet.match(line):
                chunks.append(bullet.sub('', line).strip())
            elif chunks:
                chunks[-1] += ' ' + line
            else:
                return [{'name_printed': '\n'.join(lines), 'binding': None, 'binding_status': 'unresolved_bullet_prefix'}]
    else:
        i = 0
        while i < len(lines):
            options = [(end, ' '.join(lines[i:end])) for end in range(i + 1, min(len(lines), i + 4) + 1)
                       if norm(' '.join(lines[i:end])) in index]
            if len(options) > 1:
                return [{'name_printed': '\n'.join(lines), 'binding': None, 'binding_status': 'ambiguous_line_segmentation'}]
            if options:
                end, name = options[0]
                chunks.append(name)
                i = end
            else:
                chunks.append(lines[i])
                i += 1
    result = []
    for name in chunks:
        hits = index.get(norm(name), {})
        if len(hits) == 1:
            result.append({'name_printed': name, 'binding': next(iter(hits.values())), 'binding_status': 'unique_name_candidate'})
        else:
            result.append({'name_printed': name, 'binding': None,
                           'binding_status': 'ambiguous_identity' if hits else 'unresolved_identity'})
    return result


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
        raise ValueError('Reference checksum mismatch')
    status = read('release-status.json')
    if status['reference_sha256'] != manifest['reference_sha256'] or status['production_readiness'] != 'blocked':
        raise ValueError('Expected checksum-bound production block; this audit cannot clear it')
    snapshot = read(SNAPSHOT)
    if snapshot['status'] != 'unreviewed_candidate' or snapshot['release_eligible'] is not False:
        raise ValueError('Cell snapshot must remain an unreviewed candidate')
    for path, expected_hash in snapshot['inputs'].items():
        actual = sha((root / path).read_bytes())
        if actual != expected_hash:
            raise ValueError(f'Stale cell snapshot input: {path}')
        inputs[path] = actual
    aliases = {a['code']: a for a in read('validation/alias_152.json')['resolved']}
    packets = []
    for path in ('extraction/reviewed_dairas/adrar_2021_fr.json', 'extraction/reviewed_dairas/oran_1991_fr.json',
                 'extraction/reviewed_dairas/laghouat_2026_fr.json',
                 'extraction/reviewed_dairas/batna_2026_fr.json', 'extraction/reviewed_dairas/medea_2026_fr.json',
                 'extraction/reviewed_dairas/tlemcen_2026_fr.json',
           'extraction/reviewed_dairas/tiaret_2026_fr.json',
           'extraction/reviewed_dairas/msila_2026_fr.json',
           'extraction/reviewed_dairas/biskra_2026_fr.json'):
        packets.append((path, read(path)))
    identity_review = read(IDENTITIES)
    read('schemas/daira-identity-review.schema.json')
    bridges = validate_identity_review(identity_review, reference, snapshot)
    for item in identity_review['records']:
        for basis in identity_sources(item).values():
            for artifact in (basis['file'], basis['evidence_image']):
                inputs[artifact] = sha((root / artifact).read_bytes())
    indexes, expected = name_indexes(reference, aliases, packets)
    add_identity_bridges(indexes, bridges)
    groups, by_source, issues = [], defaultdict(list), []
    for table in snapshot['tables']:
        key = table['year'], table['wilaya_code']
        if key not in indexes:
            raise ValueError('Unknown table wilaya/year')
        for row in table['rows']:
            group = {'id': f"{table['id']}:{row['row']}", 'year': table['year'],
                     'wilaya_code': table['wilaya_code'], 'source_file': table['source_file'],
                     'pdf_page': table['pdf_page'], 'table_id': table['id'], 'row': row['row'],
                     'bbox': row['bbox'], 'cell_bboxes': row['cell_bboxes'],
                     'seat_printed': ' '.join(row['seat_cell'].split()), 'seat_cell': row['seat_cell'],
                     'communes_cell': row['communes_cell'], 'heading_mode': table['heading_mode'],
                     'review_flags': row['review_flags'], 'release_eligible': False,
                     'members': split_members(row['communes_cell'], indexes[key])}
            groups.append(group)
            by_source[key].append(group)
    reconciliations, candidates_by_final = [], defaultdict(list)
    for (year, wilaya), source_groups in sorted(by_source.items()):
        bound = [m['binding']['final_code'] for g in source_groups for m in g['members'] if m['binding']]
        counts = Counter(bound)
        duplicates = sorted(c for c, n in counts.items() if n > 1)
        missing = sorted(expected[year, wilaya] - set(bound))
        unresolved = [{'group_id': g['id'], 'name_printed': m['name_printed'], 'status': m['binding_status']}
                      for g in source_groups for m in g['members'] if not m['binding']]
        reconciliation = {'year': year, 'wilaya_code': wilaya, 'groups': len(source_groups),
                          'expected_communes': len(expected[year, wilaya]), 'bound_members': len(bound),
                          'unique_bound_members': len(set(bound)), 'duplicate_codes': duplicates,
                          'missing_final_codes': missing, 'unresolved': unresolved,
                          'complete_unique_name_binding': not (duplicates or missing or unresolved)}
        reconciliations.append(reconciliation)
        for group in source_groups:
            for member in group['members']:
                if member['binding']:
                    candidates_by_final[member['binding']['final_code']].append((group, member, reconciliation))
    # Check every reviewed group, not only already reported conflicting codes.
    # A visual packet seeded by candidates is separate evidence, not independent approval.
    for path, packet in packets:
        key = packet['source']['year'], packet['wilaya_code']
        if key not in by_source:
            continue  # e.g. the historical Oran 1991 packet
        if len(packet['groups']) != len(by_source[key]):
            raise ValueError(f'Machine/visual group count disagreement: {path}')
        for visual in packet['groups']:
            page = visual.get('basis', packet['source'])['pdf_page']
            hits = [g for g in by_source[key] if g['pdf_page'] == page and
                    norm(g['seat_printed']) == norm(visual['seat_printed'])]
            if len(hits) != 1 or [(m['binding']['final_code'] if m['binding'] else None, norm(m['name_printed']))
                                 for m in hits[0]['members']] != [(c['code'], norm(c['name_printed'])) for c in visual['communes']]:
                raise ValueError(f'Machine cells disagree with stored visual group: {path}/{visual["table_row"]}')
    confirmed = {code for issue in status['issues'] if issue['state'] == 'open' for code in issue['confirmed_codes']}
    confirmed_seats = {c['code']: g['seat_printed'] for _, p in packets
                       for g in p['groups'] for c in g['communes'] if c['code'] in confirmed}
    audit = []
    for code, record in reference['communes'].items():
        if record['daira'] is None:
            continue
        source = record['daira']['basis'][0]['file']
        hits = [t for t in candidates_by_final[code] if t[0]['source_file'] == source]
        row = {'version': reference['version'], 'disclaimer': reference['disclaimer'], 'code': code,
               'wilaya_code': record['wilaya_code']['value'], 'published_seat': record['daira']['value'],
               'published_source': source, 'status': 'unresolved_identity', 'candidate_seat': None,
               'candidate_basis': None, 'binding_method': None, 'binding_basis': None,
               'source_wilaya_reconciled': False, 'review_flags': [], 'release_eligible': False,
               'current_grade_promoted': False}
        if len(hits) == 1:
            group, member, reconciled = hits[0]
            matches = norm(row['published_seat']) == norm(group['seat_printed'])
            outcome = 'candidate_matches_published' if matches else 'candidate_differs_from_published'
            if code in confirmed:
                if matches or norm(group['seat_printed']) != norm(confirmed_seats[code]):
                    raise ValueError('Machine cells disagree with independently stored visual packet; stop audit')
                outcome = 'visually_documented_conflict_independent_review_pending'
            row.update(status=outcome, candidate_seat=group['seat_printed'],
                       candidate_basis={'file': source, 'pdf_page': group['pdf_page'], 'table_id': group['table_id'],
                                        'row': group['row'], 'bbox': group['bbox'], 'cell_bboxes': group['cell_bboxes']},
                       binding_method=member['binding']['method'], binding_basis=member['binding']['basis'],
                       source_wilaya_reconciled=reconciled['complete_unique_name_binding'],
                       review_flags=group['review_flags'] + ([] if group['heading_mode'] == 'explicit_column_heading' else ['inferred_continuation']))
        elif len(hits) > 1:
            row['status'] = 'ambiguous_duplicate_binding'
        audit.append(row)
    if len(audit) != 539 or len({r['code'] for r in audit}) != 539:
        raise ValueError('Audit must account for all and only the 539 non-null daira fields')
    if sum(r['status'] == 'visually_documented_conflict_independent_review_pending' for r in audit) != len(confirmed):
        raise ValueError('Known confirmed conflicts must remain represented explicitly')
    counts = dict(Counter(r['status'] for r in audit))
    visual_codes = {c['code'] for _, packet in packets for g in packet['groups'] for c in g['communes']
                    if reference['communes'][c['code']]['daira'] is not None and
                    any(b['file'] == packet['source']['file'] for b in reference['communes'][c['code']]['daira']['basis'])}

    active_pairs = {(r['published_source'], r['wilaya_code']) for r in audit}
    active_source_rows = sum((g['source_file'], g['wilaya_code']) in active_pairs for g in groups)
    wilaya_summary = []
    for wilaya in sorted({r['wilaya_code'] for r in audit}):
        rows = [r for r in audit if r['wilaya_code'] == wilaya]
        wilaya_summary.append({'wilaya_code': wilaya, 'assignments': len(rows),
                               'statuses': dict(Counter(r['status'] for r in rows))})
    inputs['tools/audit_daira_cells.py'] = sha((root / 'tools/audit_daira_cells.py').read_bytes())
    report = {'schema_version': '1.0', 'version': reference['version'], 'disclaimer': reference['disclaimer'],
              'production_readiness': 'blocked', 'reference_sha256': manifest['reference_sha256'],
              'inputs': inputs, 'machine_snapshot': SNAPSHOT,
              'counts': {'published_fields_in_scope': 539, 'excluded_null_fields': 1002,
                         'visual_packet_non_null_fields': len(visual_codes),
                         'non_null_fields_without_full_visual_packet': len(audit) - len(visual_codes),
                         'candidate_identity_bridges': len(bridges),
                         'source_tables': len(snapshot['tables']), 'source_rows_including_superseded': len(groups),
                         'active_source_rows': active_source_rows,
                         'source_stage_wilaya_pairs': len(by_source),
                         'active_wilayas': len({r['wilaya_code'] for r in audit}),
                         'candidate_statuses': counts, 'current_grade_promotions': 0},
              'identity_review': identity_review,
              'source_reconciliation': reconciliations, 'wilaya_summary': wilaya_summary, 'assignments': audit,
              'limitations': ['Candidate differences beyond the existing visual packet are not confirmed errors.',
                              'Parallel Arabic identity bridges bind candidate identities only; they do not certify full table grouping, add Arabic release fields, or prove current continuity.',
                              'Unique name bindings, including documented secondary bridges, are reconstruction candidates, not official printed codes.',
                              'Cell grouping, multiline seats, and inferred continuations require visual review.',
                              'No amendment-continuity search or independent reviewer approval is asserted.']}
    stream = io.StringIO(newline='')
    columns = list(audit[0])
    writer = csv.DictWriter(stream, columns, lineterminator='\n')
    writer.writeheader()
    for row in audit:
        writer.writerow({k: json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    files = {'report.json': encoded(report), 'assignments.csv': stream.getvalue().encode(),
             'groups.json': encoded({'status': 'unreviewed_candidate', 'release_eligible': False,
                                     'disclaimer': reference['disclaimer'], 'groups': groups}),
             'REPORT.md': render(report).encode()}
    files['SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return report, files


def render(report):
    c = report['counts']
    lines = ['# تدقيق هندسي مرشح لطبقة الدوائر', '',
             '> **الإنتاج ما زال محجوباً.** هذه مقارنة آلية بحدود خلايا الجداول، لا إصداراً مصححاً ولا مراجعة بصرية شاملة.', '',
             report['disclaimer'], '',
             f"شمل التدقيق الإسنادات غير الفارغة الـ**{c['published_fields_in_scope']}** جميعها، في **{c['active_wilayas']} ولاية**. "
             'لم تُرقَّ أي قيمة ولم يُعدّل الإصدار؛ التحذير ملف مستقل.', '',
             f"تغطي حزم القراءة البصرية الكاملة **{c['visual_packet_non_null_fields']} إسناداً** من هذه الحقول؛ "
             f"يبقى **{c['non_null_fields_without_full_visual_packet']} إسناداً** خارج هذه الحزم. "
             'اكتمال جسور الهوية لا يساوي اعتماد حدود خلايا جميع الولايات.', '',
             '## نتائج المقارنة، بدرجاتها لا كأخطاء مؤكدة جميعاً', '', '| التصنيف | العدد |', '|---|---:|']
    for key, count in sorted(c['candidate_statuses'].items()):
        lines.append(f'| `{key}` | {count} |')
    confirmed_count = c['candidate_statuses'].get('visually_documented_conflict_independent_review_pending', 0)
    lines += ['', f'التعارضات المقروءة بصرياً هي {confirmed_count} من حزم أدرار والأغواط وباتنة والمدية وتلمسان وتيارت والمسيلة وبسكرة، وتظل مراجعتها المستقلة معلقة. '
              'بقية الاختلافات **مرشحات تحتاج تدقيقاً بصرياً**، وليست ترقيات آلية إلى تصحيحات JO.', '',
              '## الطريقة', '',
              '- استخراج خلايا ذات عمودين وفق الخطوط المرسومة من PDF باستخدام إصدار مثبت من PyMuPDF؛ '
              'لا تجميع البلديات وفق أول اسم يشبه المقر.',
              '- حفظ النص الخام والصفحة والمستطيل لكل صف ولكل خلية. حدود الخلايا آلية وغير معتمدة بعد.',
              '- العنوان الأقرب رأسياً في العمود هو مرشح الولاية. استكمال الجدول بلا عنوان في أعلى العمود '
              'موسوم `reading_order_continuation_needs_review`، لا حقيقة مؤكدة.',
              '- الربط بالرمز داخل ولاية وطبقة زمنية محددتين، دون fuzzy أو قاعدة «الوحيد المتبقي». '
              'ألياس المصدر الثانوي أو الربط البصري يُذكر صراحةً في `binding_method/binding_basis`، ولا يصبح رمزاً رسمياً مطبوعاً.',
              '- صفوف 2021 الخاصة ببسكرة محفوظة في الاستخراج لكنها لا تغلب ملحق 2026 عند مقارنة الإصدار. '
              'المقارنة تختار ملف السند الذي نسب إليه الإصدار كل قيمة.',
              '- إسنادات null البالغ عددها 1002 خارج هذه المقارنة؛ ومراجعة وهران 1991 ما زالت تاريخية منفصلة.', '',
              '## ترتيب مراجعة مرشح حسب الولاية', '',
              'الترتيب بعدد الاختلافات الآلية، لا بدرجة اليقين القانوني. التوافق الآلي لا يلغي الحاجة إلى المراجعة.', '',
              '| الولاية | الإسنادات | تعارض بصري موثق | اختلاف آلي إضافي | توافق آلي | هوية غير محسومة |',
              '|---|---:|---:|---:|---:|---:|']
    queue = sorted(report['wilaya_summary'], key=lambda r: (-r['statuses'].get('candidate_differs_from_published', 0), r['wilaya_code']))
    for row in queue:
        s = row['statuses']
        lines.append(f"| {row['wilaya_code']} | {row['assignments']} | {s.get('visually_documented_conflict_independent_review_pending', 0)} | {s.get('candidate_differs_from_published', 0)} | {s.get('candidate_matches_published', 0)} | {s.get('unresolved_identity', 0) + s.get('ambiguous_duplicate_binding', 0)} |")
    lines += ['', '## مصالحة الأسماء ولايةً بطبقة', '',
              '| السنة | الولاية | صفوف الدوائر | البلديات المتوقعة | الروابط الفريدة | غير المحسوم | اكتمال الربط الآلي |',
              '|---|---|---:|---:|---:|---:|---|']
    for r in report['source_reconciliation']:
        lines.append(f"| {r['year']} | {r['wilaya_code']} | {r['groups']} | {r['expected_communes']} | {r['unique_bound_members']} | {len(r['unresolved'])} | {r['complete_unique_name_binding']} |")
    lines += ['', '## جسور الهوية من الطبعتين — ليست ترقيات حقول', '',
              'رُبطت الهويات الست مرشحاً بأسانيد صريحة من الطبعتين. خمس منها بالتطابق العربي بين ملحقي 2021/2026؛ '
              'أما 5303 فبالتطابق مع مؤشر 1985 الذي يطبع «فقارات الزاوية / 1110»، وبالاسم الفرنسي الحرفي نفسه '
              'في مؤشري 1985 و2021 (1110 ← 5303). لم نحذف فرق المفرد/الجمع في المؤشر الأحدث. '
              'القراءة للوكيل والمراجعة المستقلة معلقة؛ لا fuzzy ولا قاعدة المتبقي، ولا اعتماد لتجميع الولاية كلها.', '',
              '| الرمز | قراءة ملحق الدوائر FR | العربية في الدوائر | العربية في المؤشر | الحالة | الأسانيد المصورة |',
              '|---|---|---|---|---|---|']
    for item in report['identity_review']['records']:
        links = ' · '.join(f"[{kind} ص{basis['pdf_page']}](../../{basis['evidence_image']})" for kind, basis in identity_sources(item).items())
        lines.append(f"| {item['code']} | {item['daira_member_fr']} | {item['daira_member_ar']} | {item['index_name_ar']} | `{item['status']}` | {links} |")
    unresolved = [r for r in report['source_reconciliation'] if r['unresolved']]
    if unresolved:
        lines += ['', '### أسماء لم تُحسم آلياً', '']
        for row in unresolved:
            for item in row['unresolved']:
                name = item['name_printed'].replace('\n', ' / ')
                lines.append(f"- {row['year']} / {row['wilaya_code']} / `{item['group_id']}`: **{name}** — `{item['status']}`")
    lines += ['', '## التشغيل', '', '```sh', '# اختياري: إعادة استخراج هندسة الجداول من PDF ومقارنتها',
              '.venv/bin/python tools/extract_daira_cells.py --check',
              '# بلا تبعيات الرسم: التحقق من مدخلات ونتائج المقارنة المحفوظة',
              'python tools/audit_daira_cells.py --check',
              'python tools/check_release_readiness.py --expect-blocked', '```', '',
              'المخرجات: `assignments.csv` (صف لكل إسناد)، `groups.json` (خلايا وربط مرشح)، '
              '`report.json` (التغطية والبصمات)، و`SHA256SUMS`.', '',
              '## شرط المتابعة', '',
              'مراجعة مرئية للخلايا المعنية، ثم حسم الأسماء دون تحويل مطابقة ثانوية إلى دليل رسمي، '
              'ومراجعة حالات المقار متعددة الأسطر والاستكمال بين الأعمدة. لا يُرفع التحذير ولا يُنشر إصدار مصحح بمجرد نجاح هذه المقارنة.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, files = build()
    destination = ROOT / DEST
    if args.check:
        actual = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()} if destination.exists() else {}
        if actual != files:
            raise SystemExit('Cell-audit artifacts are stale or missing')
    else:
        destination.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (destination / name).write_bytes(data)
    print('All 539 assignments accounted for; candidate statuses=' + json.dumps(report['counts']['candidate_statuses'], sort_keys=True) + '; production=BLOCKED')


if __name__ == '__main__':
    main()
