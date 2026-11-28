#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بناء ملف التصدير الشامل للمرجع الوطني (ورقة واحدة) — output/reference_national_v3.csv
أعمدة: الرمز، الولاية (رمز/فر/عربي)، البلدية (فر تاريخي/فر 2026/عربي)، الدائرة (فر/عربي/سند)،
مقعد الدائرة؟، الأساس القانوني الأول/الأخير، دليل الألياس.
أسماء الولايات العربية: إملاء الملحقين العربيين (2021/2026) حيث وُجد، وإلا قانون 84-09 عربي.
"""
import csv, json, re, unicodedata

ROOT = '/home/user/algeria-municipal-ref/'
V3 = json.load(open(ROOT + 'extraction/reference_state_v3.json'))
DIFF = json.load(open(ROOT + 'validation/dairas_diff.json'))
W69 = json.load(open(ROOT + 'output/wilayas_69.json'))
LEG = {r['code']: r for r in csv.DictReader(open(ROOT + 'output/communes_national_v2.csv', encoding='utf-8-sig'))}

def norm(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'[^A-Z]', '', re.sub(r'[’\'`]', '', s.upper()))

# ---------- سجل الولايات العربية ----------
WIL_AR = {}
for f in ('extraction/dairas_2026_ar.json', 'extraction/dairas_2021_ar.json'):
    d = json.load(open(ROOT + f))
    for code, w in d['wilayas'].items():
        WIL_AR.setdefault(code, (w['name_ar'], 'ملحق عربي (' + ('26-253' if '2026' in f else '21-198') + ')'))
# قانون 84-09 (JO 46/1984) — النسخة العربية، للولايات غير المغطاة بالملحقين
L84 = {'02': 'الشلف', '04': 'أم البواقي', '06': 'بجاية', '09': 'البليدة', '10': 'البويرة',
       '15': 'تيزي وزو', '16': 'الجزائر', '18': 'جيجل', '19': 'سطيف', '20': 'سعيدة',
       '21': 'سكيكدة', '22': 'سيدي بلعباس', '23': 'عنابة', '24': 'قالمة', '25': 'قسنطينة',
       '27': 'مستغانم', '29': 'معسكر', '31': 'وهران', '34': 'برج بوعريريج', '35': 'بومرداس',
       '36': 'الطارف', '37': 'تندوف', '38': 'تيسمسيلت', '40': 'خنشلة', '41': 'سوق أهراس',
       '42': 'تيبازة', '43': 'ميلة', '44': 'عين الدفلى', '45': 'النعامة', '46': 'عين تموشنت',
       '48': 'غليزان'}
for code, ar in L84.items():
    WIL_AR.setdefault(code, (ar, 'قانون 84-09 (JO 46/1984) نسخة عربية'))
missing_w = [c for c in W69 if c not in WIL_AR]
assert not missing_w, f'ولايات بلا اسم عربي: {missing_w}'

# ---------- مقاعد الدوائر (بلدية مقعد؟) ----------
seat_codes = set()
for wcode, recs in V3['dairas'].items():
    for rec in recs:
        dn = norm(rec['daira_fr'])
        for c in rec['communes']:
            if norm(V3['state'][c]['name']) == dn:
                seat_codes.add(c)

# ---------- الصفوف ----------
rows = [['code', 'wilaya_code', 'wilaya_fr', 'wilaya_ar', 'wilaya_ar_source',
         'commune_fr', 'commune_fr_2026', 'commune_ar',
         'daira_fr', 'daira_ar', 'daira_source', 'is_daira_seat',
         'first_legal_basis', 'last_change_stage', 'last_change_note', 'alias_evidence']]
for code in sorted(V3['state']):
    c = V3['state'][code]
    w = c['wilaya']
    dar, wsrc = WIL_AR[w]
    d = c['daira']
    leg = LEG.get(code, {})
    alias = c.get('alias_fr_2026', '')
    rows.append([
        code, w, W69[w], dar, wsrc,
        c['name'], alias or c['name'], c.get('name_ar', ''),
        d['daira_fr'], d['daira_ar'], d['source'],
        'نعم' if code in seat_codes else '',
        leg.get('first_legal_basis', ''),
        leg.get('last_change_stage', ''),
        leg.get('last_change_note', ''),
        c.get('alias_evidence', ''),
    ])

with open(ROOT + 'output/reference_national_v3.csv', 'w', newline='', encoding='utf-8-sig') as f:
    csv.writer(f).writerows(rows)

# chunks للرفع إلى Sheets (400 صف لكل دفعة)
CH = 400
chunks = [rows[i:i + CH] for i in range(0, len(rows), CH)]
json.dump(chunks, open(ROOT + 'output/reference_national_v3_chunks.json', 'w'), ensure_ascii=False)
print(f"صفوف= {len(rows) - 1} بلدية | أعمدة= {len(rows[0])} | دفعات= {len(chunks)}")
print('مقاعد موسمة:', len(seat_codes), '| ألياس:', sum(1 for r in rows[1:] if r[6] != r[5]))
