#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the canonical national administrative-reference exports."""
import csv, json, re, unicodedata, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep
V3 = json.load(open(ROOT + 'extraction/reference_state_v3.json', encoding='utf-8'))
W69 = json.load(open(ROOT + 'output/wilayas_69.json', encoding='utf-8'))
LEG = {r['code']: r for r in csv.DictReader(open(ROOT + 'output/communes_national_v2.csv', encoding='utf-8-sig'))}


def norm(value):
    value = unicodedata.normalize('NFKD', value or '')
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[’']", '', value.upper()).replace(chr(96), '')
    return re.sub(r'[^A-Z]', '', value)


WIL_AR = {}
for filename in ('extraction/dairas_2026_ar.json', 'extraction/dairas_2021_ar.json'):
    data = json.load(open(ROOT + filename, encoding='utf-8'))
    for code, wilaya in data['wilayas'].items():
        suffix = '26-253' if '2026' in filename else '21-198'
        WIL_AR.setdefault(code, (wilaya['name_ar'], f'ملحق عربي ({suffix})'))

L84 = {'02': 'الشلف', '04': 'أم البواقي', '06': 'بجاية', '09': 'البليدة', '10': 'البويرة',
       '15': 'تيزي وزو', '16': 'الجزائر', '18': 'جيجل', '19': 'سطيف', '20': 'سعيدة',
       '21': 'سكيكدة', '22': 'سيدي بلعباس', '23': 'عنابة', '24': 'قالمة', '25': 'قسنطينة',
       '27': 'مستغانم', '29': 'معسكر', '31': 'وهران', '34': 'برج بوعريريج', '35': 'بومرداس',
       '36': 'الطارف', '37': 'تندوف', '38': 'تيسمسيلت', '40': 'خنشلة', '41': 'سوق أهراس',
       '42': 'تيبازة', '43': 'ميلة', '44': 'عين الدفلى', '45': 'النعامة', '46': 'عين تموشنت',
       '48': 'غليزان'}
for code, arabic_name in L84.items():
    WIL_AR.setdefault(code, (arabic_name, 'قانون 84-09 (JO 46/1984) نسخة عربية'))
missing_wilayas = [code for code in W69 if code not in WIL_AR]
assert not missing_wilayas, f'ولايات بلا اسم عربي: {missing_wilayas}'


def build_seat_assignments(reference):
    seat_codes, unresolved, ambiguous = set(), [], []
    historical, aliases = 0, 0
    total_dairas, empty_members, assignments, explicit_notes = 0, 0, [], 0
    for wilaya_code, records in reference['dairas'].items():
        for record in records:
            total_dairas += 1
            members = record.get('communes') or []
            if not members:
                empty_members += 1
            if record.get('seat_note'):
                explicit_notes += 1
            assignments.extend(members)
            seat_text = (record.get('seat_fr') or '').strip()
            seat_key = norm(seat_text)
            if not seat_key:
                unresolved.append({'wilaya': wilaya_code, 'daira_fr': record.get('daira_fr', ''),
                    'seat_fr': '', 'source': record.get('source', ''), 'reason': 'BLANK_SEAT_NAME',
                    'member_codes': members, 'seat_note': record.get('seat_note')})
                continue
            matches = []
            for code in members:
                member = reference['state'][code]
                old_match = norm(member.get('name', '')) == seat_key
                alias = member.get('alias_fr_2026', '')
                alias_match = bool(alias) and norm(alias) == seat_key
                if old_match or alias_match:
                    matches.append((code, old_match, alias_match))
            if len(matches) == 1:
                code, old_match, alias_match = matches[0]
                if code in seat_codes:
                    raise ValueError(f'Duplicate seat commune assignment: {code}')
                seat_codes.add(code)
                if old_match:
                    historical += 1
                elif alias_match:
                    aliases += 1
            elif len(matches) > 1:
                ambiguous.append({'wilaya': wilaya_code, 'daira_fr': record.get('daira_fr', ''),
                    'seat_fr': seat_text, 'matching_codes': [match[0] for match in matches]})
            else:
                unresolved.append({'wilaya': wilaya_code, 'daira_fr': record.get('daira_fr', ''),
                    'seat_fr': seat_text, 'source': record.get('source', ''),
                    'reason': 'NO_EXACT_MEMBER_NAME_MATCH', 'member_codes': members,
                    'seat_note': record.get('seat_note')})
    if ambiguous:
        raise ValueError(f'Ambiguous seat mappings: {ambiguous}')
    if len(assignments) != len(set(assignments)):
        raise ValueError('A commune is assigned to more than one daira')
    report = {
        'schema_version': 1,
        'matching_method': 'Normalize seat_fr and compare against member commune historical name or alias_fr_2026; exact unique matches only. No fuzzy or inferred mappings.',
        'totals': {
            'wilayas': len(reference['dairas']), 'dairas': total_dairas,
            'dairas_with_members': total_dairas - empty_members,
            'dairas_without_members': empty_members, 'commune_assignments': len(assignments),
            'unique_assigned_communes': len(set(assignments)), 'duplicate_commune_memberships': 0,
            'seat_communes_marked': len(seat_codes), 'matched_historical_names': historical,
            'matched_2026_alias_names': aliases, 'unresolved_daira_seats': len(unresolved),
            'unresolved_nonblank_seat_names': sum(1 for item in unresolved if item['seat_fr']),
            'blank_seat_names': sum(1 for item in unresolved if not item['seat_fr']),
            'explicit_source_notes_nonmember': explicit_notes, 'ambiguous_seat_matches': len(ambiguous)
        },
        'unresolved': unresolved
    }
    return seat_codes, report


seat_codes, seat_report = build_seat_assignments(V3)
totals = seat_report['totals']
if len(V3['state']) != 1541 or totals['dairas'] != 550:
    raise ValueError('Reference totals differ from accepted 1,541 / 550 baseline')
if totals['commune_assignments'] != 1541 or totals['unique_assigned_communes'] != 1541:
    raise ValueError('Every commune must belong to exactly one daira')
if totals['seat_communes_marked'] != 504 or totals['matched_historical_names'] != 471:
    raise ValueError('Seat assignment baseline changed; review source differences before exporting')
if totals['matched_2026_alias_names'] != 33 or totals['unresolved_daira_seats'] != 46:
    raise ValueError('Unresolved seat baseline changed; do not infer new assignments')
if totals['blank_seat_names'] != 2 or totals['dairas_without_members'] != 1:
    raise ValueError('Blank or empty daira baseline changed')

rows = [['code', 'wilaya_code', 'wilaya_fr', 'wilaya_ar', 'wilaya_ar_source',
         'commune_fr', 'commune_fr_2026', 'commune_ar', 'daira_fr', 'daira_ar',
         'daira_source', 'is_daira_seat', 'first_legal_basis', 'last_change_stage',
         'last_change_note', 'alias_evidence']]
for code in sorted(V3['state']):
    commune = V3['state'][code]
    wilaya = commune['wilaya']
    wilaya_ar, wilaya_source = WIL_AR[wilaya]
    daira = commune['daira']
    legal = LEG.get(code, {})
    alias = commune.get('alias_fr_2026', '')
    rows.append([code, wilaya, W69[wilaya], wilaya_ar, wilaya_source,
        commune['name'], alias or commune['name'], commune.get('name_ar', ''),
        daira['daira_fr'], daira['daira_ar'], daira['source'],
        'نعم' if code in seat_codes else '', legal.get('first_legal_basis', ''),
        legal.get('last_change_stage', ''), legal.get('last_change_note', ''),
        commune.get('alias_evidence', '')])

with open(ROOT + 'output/reference_national_v3.csv', 'w', newline='', encoding='utf-8-sig') as stream:
    csv.writer(stream).writerows(rows)
sheets_rows = [rows[0]] + [[f'="{row[0]}"', f'="{row[1]}"', *row[2:]] for row in rows[1:]]
with open(ROOT + 'output/reference_national_sheets.csv', 'w', newline='', encoding='utf-8-sig') as stream:
    csv.writer(stream).writerows(sheets_rows)
no_code_indices = [index for index in range(len(rows[0])) if index not in (0, 1)]
with open(ROOT + 'output/reference_national_no_code.csv', 'w', newline='', encoding='utf-8-sig') as stream:
    csv.writer(stream).writerows([[row[index] for index in no_code_indices] for row in rows])
canonical_chunks = [rows[index:index + 400] for index in range(0, len(rows), 400)]
with open(ROOT + 'output/reference_national_v3_chunks.json', 'w', encoding='utf-8') as stream:
    json.dump(canonical_chunks, stream, ensure_ascii=False)
push_rows = [['code', 'wilaya_code', 'commune_fr', 'commune_ar', 'daira_fr', 'daira_ar', 'is_daira_seat']]
push_rows.extend([[row[0], row[1], row[5], row[7], row[8], row[9], row[11]] for row in rows[1:]])
push_chunks = [push_rows[index:index + 500] for index in range(0, len(push_rows), 500)]
for index, chunk in enumerate(push_chunks):
    with open(ROOT + f'output/push_chunk_{index}.json', 'w', encoding='utf-8') as stream:
        json.dump(chunk, stream, ensure_ascii=False)
expected = {f'push_chunk_{index}.json' for index in range(len(push_chunks))}
for filename in os.listdir(ROOT + 'output'):
    if re.fullmatch(r'push_chunk_\d+\.json', filename) and filename not in expected:
        os.remove(ROOT + 'output/' + filename)
with open(ROOT + 'validation/seat_assignment_report.json', 'w', encoding='utf-8') as stream:
    json.dump(seat_report, stream, ensure_ascii=False, indent=2)

print(f"Communes={len(rows) - 1} | Wilayas={len(W69)} | declared dairas={seat_report['totals']['dairas']}")
print(f"Seat communes marked={len(seat_codes)} | unresolved seats={seat_report['totals']['unresolved_daira_seats']}")
