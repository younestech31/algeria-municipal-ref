#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent regression checks for the national reference exports."""
import csv, json, re, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def norm(value):
    value = unicodedata.normalize('NFKD', value or '')
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[’']", '', value.upper()).replace(chr(96), '')
    return re.sub(r'[^A-Z]', '', value)

def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))

def derive_seat_codes(reference):
    codes, ambiguous, unresolved = set(), [], []
    historical, aliases, empty_members, assignments = 0, 0, 0, []
    for wilaya, records in reference['dairas'].items():
        for record in records:
            members = record.get('communes') or []
            assignments.extend(members)
            if not members:
                empty_members += 1
            seat = (record.get('seat_fr') or '').strip()
            key = norm(seat)
            if not key:
                unresolved.append(record)
                continue
            matches = []
            for code in members:
                commune = reference['state'][code]
                old_match = norm(commune.get('name', '')) == key
                alias = commune.get('alias_fr_2026', '')
                alias_match = bool(alias) and norm(alias) == key
                if old_match or alias_match:
                    matches.append((code, old_match, alias_match))
            if len(matches) == 1:
                code, old_match, alias_match = matches[0]
                if code in codes:
                    raise AssertionError(f'duplicate seat commune assignment: {code}')
                codes.add(code)
                if old_match: historical += 1
                else: aliases += 1
            elif len(matches) > 1:
                ambiguous.append((wilaya, record.get('daira_fr'), seat, [m[0] for m in matches]))
            else:
                unresolved.append(record)
    if ambiguous:
        raise AssertionError(f'ambiguous seat mappings: {ambiguous}')
    if len(assignments) != len(set(assignments)):
        raise AssertionError('duplicate commune membership across dairas')
    return codes, {'historical': historical, 'aliases': aliases,
                   'empty_members': empty_members, 'assignments': len(assignments),
                   'unresolved': len(unresolved)}

def main():
    reference = json.loads((ROOT / 'extraction/reference_state_v3.json').read_text(encoding='utf-8'))
    report = json.loads((ROOT / 'validation/seat_assignment_report.json').read_text(encoding='utf-8'))
    rows = read_csv(ROOT / 'output/reference_national_v3.csv')
    headers = list(rows[0].keys())
    codes = [row['code'] for row in rows]
    wilayas = {row['wilaya_code'] for row in rows}
    expected, derived = derive_seat_codes(reference)
    actual = {row['code'] for row in rows if row['is_daira_seat'] == 'نعم'}
    assert len(rows) == 1541 and len(set(codes)) == 1541
    assert wilayas == {f'{n:02d}' for n in range(1, 70)}
    assert all(re.fullmatch(r'\d{4}', code) and row['wilaya_code'] == code[:2]
               for code, row in zip(codes, rows))
    assert all(row['commune_fr'] and row['commune_ar'] and row['daira_fr']
               and row['daira_ar'] and row['daira_source'] for row in rows)
    assert sum(bool(row['alias_evidence']) for row in rows) == 151

    registry = [record for group in reference['dairas'].values() for record in group]
    assert len(reference['dairas']) == 69 and len(registry) == 550
    assert len({(wilaya, record['daira_fr']) for wilaya, records in reference['dairas'].items() for record in records}) == 550
    assert sum(1 for r in registry if not r.get('communes')) == 1
    assert any(r.get('daira_fr') == 'Silet Abalessa' and not r.get('communes')
               for r in reference['dairas']['11'])
    assert derived == {'historical': 471, 'aliases': 33, 'empty_members': 1,
                       'assignments': 1541, 'unresolved': 46}
    assert len(expected) == 504 and actual == expected

    totals = report['totals']
    assert totals['dairas'] == 550 and totals['dairas_with_members'] == 549
    assert totals['dairas_without_members'] == 1 and totals['commune_assignments'] == 1541
    assert totals['unique_assigned_communes'] == 1541 and totals['duplicate_commune_memberships'] == 0
    assert totals['seat_communes_marked'] == 504 and totals['matched_historical_names'] == 471
    assert totals['matched_2026_alias_names'] == 33 and totals['unresolved_daira_seats'] == 46
    assert totals['unresolved_nonblank_seat_names'] == 44 and totals['blank_seat_names'] == 2
    assert totals['explicit_source_notes_nonmember'] == 6 and totals['ambiguous_seat_matches'] == 0

    matrix = [headers] + [[row[h] for h in headers] for row in rows]
    chunks = json.loads((ROOT / 'output/reference_national_v3_chunks.json').read_text(encoding='utf-8'))
    assert [row for chunk in chunks for row in chunk] == matrix

    sheets = read_csv(ROOT / 'output/reference_national_sheets.csv')
    assert len(sheets) == len(rows)
    for source, sheet in zip(rows, sheets):
        assert sheet['code'] == f'="{source["code"]}"'
        assert sheet['wilaya_code'] == f'="{source["wilaya_code"]}"'
        assert all(sheet[h] == source[h] for h in headers[2:])

    no_code = read_csv(ROOT / 'output/reference_national_no_code.csv')
    no_headers = [h for h in headers if h not in ('code', 'wilaya_code')]
    assert len(no_code) == len(rows)
    for source, row in zip(rows, no_code):
        assert all(row[h] == source[h] for h in no_headers)

    expected_push = [['code', 'wilaya_code', 'commune_fr', 'commune_ar',
                      'daira_fr', 'daira_ar', 'is_daira_seat']]
    expected_push.extend([[r['code'], r['wilaya_code'], r['commune_fr'], r['commune_ar'],
                           r['daira_fr'], r['daira_ar'], r['is_daira_seat']] for r in rows])
    actual_push = []
    index = 0
    while (ROOT / f'output/push_chunk_{index}.json').exists():
        actual_push.extend(json.loads((ROOT / f'output/push_chunk_{index}.json').read_text(encoding='utf-8')))
        index += 1
    assert actual_push == expected_push
    print('PASS: 1,541 communes; 69 wilayas; 550 daira records (549 populated + 1 empty).')
    print('PASS: 504 seat flags; 46 unresolved remain unknown; 151 aliases.')
    print('PASS: canonical, no-code, Sheets, and push payloads are row-consistent.')

if __name__ == '__main__':
    main()
