#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
دمج الطور 3 في المرجع الوطني: reference_state_v2 (FINAL) → reference_state_v3
يضيف لكل بلدية إسناد الدائرة، وسجل الدوائر الكامل (550)، وجسر الألياس الموثق،
وتوثيق فروق الأعداد 550 (محسوب بسند JO) مقابل 553/545 (مصادر ثانوية).
v2 يبقى محفوظاً كما هو — لا استبدال صامت.
المخرجات: extraction/reference_state_v3.json + validation/phase3_report.json
"""
import json
from collections import Counter

ROOT = '/home/user/algeria-municipal-ref/'
REF = json.load(open(ROOT + 'extraction/reference_state_v2.json'))
LAY = json.load(open(ROOT + 'extraction/dairas_layer.json'))
ALI = json.load(open(ROOT + 'validation/alias_152.json'))
DIFF = json.load(open(ROOT + 'validation/dairas_diff.json'))

state = REF['state']
layer = LAY['wilayas']

# ---------- سجل الدوائر + الإسناد العكسي ----------
registry = {}            # wcode -> [daira records]
backref = {}             # commune code -> daira info
total_d = 0
for wcode in sorted(layer):
    w = layer[wcode]
    recs = []
    for d in w['dairas']:
        rec = {'daira_fr': d['name_fr'], 'daira_ar': d['name_ar'],
               'ar_source': d['ar_source'], 'seat_fr': d['seat_fr'],
               'source': w['source'], 'communes': d['communes']}
        if d.get('seat_note'):
            rec['seat_note'] = d['seat_note']
        if d.get('communes_ar_annex'):
            rec['communes_ar_annex'] = d['communes_ar_annex']
        recs.append(rec)
        for c in d['communes']:
            backref[c] = {'daira_fr': d['name_fr'], 'daira_ar': d['name_ar'],
                          'wilaya': wcode, 'source': w['source']}
    registry[wcode] = recs
    total_d += len(recs)

# ---------- جسر الألياس الموثق (فقط حيث يغيّر الاسم فعلاً) ----------
def norm(s):
    import re, unicodedata
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'[^A-Z]', '', re.sub(r'[’\'`]', '', s.upper()))

ali_used = 0
for r in ALI['resolved']:
    c = state.get(r['code'])
    if c is None:
        raise SystemExit(f"ألياس لرمز غير موجود: {r['code']}")
    if norm(r['alias_fr']) == norm(c['name']):
        continue                       # جسر عديم الأثر (اسم المستودع = اسم ref)
    c['alias_fr_2026'] = r['alias_fr']
    c['alias_repo_ar'] = r['repo_ar']
    c['alias_evidence'] = r['evidence']
    ali_used += 1

# ---------- حقن الإسناد في سجلات البلديات ----------
missing_backref = [c for c in state if c not in backref]
if missing_backref:
    raise SystemExit(f"بلديات بلا إسناد دائرة: {missing_backref[:10]}")
for code, info in backref.items():
    state[code]['daira'] = info

# ---------- توثيق فروق الأعداد ----------
per_source = Counter(rec['source'] for recs in registry.values() for rec in recs)
counts_doc = {
    'jo_verified_total': total_d,
    'per_source': dict(per_source),
    'secondary_claims': {
        'glama_ai': 553,
        'repo_standalone_dairas_csv': 545,
    },
    'jo_vs_repo_per_wilaya': DIFF['jo_vs_repo'],
    'note': '550 هي المحسومة بسند JO: ملحق DE 26-253 (142 دائرة/21 ولاية) + ملحق DE 21-198 (68/18) '
            '+ المستودع المدقق لبقية الولايات (340/30). مصادر ثانوية تذكر 553 أو 545؛ '
            'الفروق مبينة لكل ولاية في jo_vs_repo_per_wilaya وتُوثَّق ولا تُصحَّح.',
}

REF['meta']['phase3'] = {
    'dairas': {'total': total_d, 'wilayas': len(registry)},
    'assignments': {'assigned': len(backref), 'duplicates': len(DIFF['meta']['duplicates']),
                    'missing': 0, 'phantom': 0},
    'arabic_names': {'seats': total_d, 'missing': 0,
                     'seat_variants_annex_vs_repo': len(DIFF['ar_seat_variants']),
                     'commune_variants_annex_vs_canon': len(DIFF['commune_ar_variants'])},
    'aliases': {'total_in_table': len(ALI['resolved']), 'applied': ali_used},
    'seat_not_commune': DIFF['seat_not_commune'],
    'counts': counts_doc,
    'sources': {
        'dairas_2026_ar': 'ملحق DE 26-253 عربي (A2026052 ص10-18) — 21 ولاية',
        'dairas_2021_ar': 'ملحق DE 21-198 عربي (A2021038 ص8-12) — 18 ولاية',
        'alias_152': 'هوية عربية (101) + إقران يدوي موثق (51، منها تصحيح 1604→Belouizdad)',
        'layer': 'build_dairas_layer v2 (JO أولاً ثم المستودع) + جسور BRIDGE_JO',
    },
}
REF['meta']['reference_version'] = 'v3 (v2 FINAL + طبقة الدوائر + ألياس موثق)'

out_state = {'meta': REF['meta'], 'state': state, 'dairas': registry}
json.dump(out_state, open(ROOT + 'extraction/reference_state_v3.json', 'w'), ensure_ascii=False, indent=1)

# ---------- تحقق ----------
assert len(state) == 1541, len(state)
assert total_d == 550, total_d
assert len(registry) == 69, len(registry)
assert all('daira' in c for c in state.values())
assert sum(len(rc['communes']) for ws in registry.values() for rc in ws) == 1541
rep = {'total_dairas': total_d, 'wilayas': len(registry), 'communes': len(state),
       'aliases_applied': ali_used, 'ok': True}
json.dump(rep, open(ROOT + 'validation/phase3_report.json', 'w'), ensure_ascii=False, indent=1)
print(f"v3 ✓ | دائرة= {total_d} | ولايات= {len(registry)} | بلديات= {len(state)} | ألياس مطبق= {ali_used}")
print('مصادر الدوائر:', dict(per_source))
