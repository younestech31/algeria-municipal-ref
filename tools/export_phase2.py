#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تصدير الجدول المرجعي الوطني v2 (CSV + JSON خريطة الولايات)."""
import json, csv
from collections import defaultdict

doc = json.load(open('extraction/reference_state_v2.json'))
st = doc['state']
d85 = json.load(open('extraction/annexe_1985_fr.json'))
d21 = json.load(open('extraction/annexe_2021_fr.json'))
d26 = json.load(open('extraction/annexe_2026_fr.json'))

# أسماء الولايات الرسمية: 01-48 من ملحق 1985، 49-58 من ملحق 2021، 59-69 من ملحق 2026
wnames = {}
for s in d85['sections']:
    wnames[s['wilaya_code']] = s.get('wilaya_name', '').title()
for w in d21['wilayas_new']:
    wnames[f"{w['code']:02d}"] = w['name']
for w in d26['wilayas_new']:
    wnames[f"{w['code']:02d}"] = w['name']
# تصحيحات تهجئة الولايات (المصادر الرسمية)
wnames['11'] = 'Tamanrasset'
wnames['16'] = "Alger"
wnames['28'] = "M'Sila"

json.dump({k: wnames[k] for k in sorted(wnames)}, open('output/wilayas_69.json', 'w'), ensure_ascii=False, indent=1)

with open('output/communes_national_v2.csv', 'w', newline='', encoding='utf-8-sig') as f:
    wr = csv.writer(f)
    wr.writerow(['code', 'commune', 'commune_alt_ons2008', 'chef_lieu', 'wilaya_code', 'wilaya',
                 'commune_ar', 'chef_lieu_ar', 'name_ar_source',
                 'code_1985', 'first_legal_basis', 'last_change_stage', 'last_change_note'])
    for code, r in st.items():
        h0, hN = r['history'][0], r['history'][-1]
        wr.writerow([code, r['name'], r.get('name_alt_ons2008', ''), r.get('seat', ''),
                     r['wilaya'], wnames.get(r['wilaya'], ''),
                     r.get('name_ar', ''), r.get('seat_ar', ''), r.get('name_ar_src', ''),
                     h0['code'], h0['stage'],
                     hN['stage'], hN.get('note', '')])

# ملخص
cnt = defaultdict(int)
for r in st.values(): cnt[r['wilaya']] += 1
summary = {'totals': {'communes': len(st), 'wilayas': len(cnt)},
           'wilayas': {k: {'name': wnames[k], 'communes': cnt[k]} for k in sorted(cnt)},
           'legal_stages': ['Décret 85-20 + AIM 22/06/1985 (JO 44) — القاعدة: 1541 بلدية/48 ولاية',
                            'AIM 21/03/1998 (JO 23) — GGA: 33 إعادة ترميز + 24 نقل',
                            'AIM 12/09/2021 (JO 79) — 10 ولايات جديدة 49-58',
                            'AIM 05/05/2026 (JO 58) — 11 ولاية جديدة 59-69'],
           'sources': {'1985': 'F1985044 (تصويري، استخراج مدقق + A1985044 عربي)',
                       '1998': 'F1998023 ص9-11 (قراءة بصرية كاملة)',
                       '2021': 'annexe_2021_fr.json (مستخرج سابقاً)',
                       '2026': 'annexe_2026_fr.json (مستخرج سابقاً)',
                       'ons_alias': 'Armature urbaine 2008 (تدقيق متقاطع فقط)'}}
json.dump(summary, open('output/reference_summary_v2.json', 'w'), ensure_ascii=False, indent=1)
print("exports: output/communes_national_v2.csv, output/wilayas_69.json, output/reference_summary_v2.json")
