#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بناء طبقة الدوائر الوطنية (69 ولاية) بدمج ثلاثة مصادر بأسبقية:
  1. ملحق DE 26-253 (JO n°52/2026)  — extraction/dairas_2026.json  — 21 ولاية
  2. ملحق DE 21-198 (JO n°38/2021)  — extraction/dairas_2021.json  — 17 ولاية إضافية (07 مغطاة بـ2026)
  3. مستودع algerie-decoupage (مدقق ضد JO) — باقي الولايات (31)
لكل بلدية من reference_state_v2 (1541) إسناد دائرة واحد بالضبط.
المخرجات: extraction/dairas_layer.json + validation/dairas_diff.json
"""
import json, csv, re, unicodedata
from collections import defaultdict

ROOT = '/home/user/algeria-municipal-ref/'
REF = json.load(open(ROOT + 'extraction/reference_state_v2.json'))
D26 = json.load(open(ROOT + 'extraction/dairas_2026.json'))['wilayas']
D21 = json.load(open(ROOT + 'extraction/dairas_2021.json'))['wilayas']
REPO_DAIRAS = list(csv.DictReader(open(ROOT + 'data/raw/external/algerie-decoupage/data/daira_actuelle/dairas_actuelle.csv')))
REPO_COMMUNES = list(csv.DictReader(open(ROOT + 'data/raw/external/algerie-decoupage/data/communes_actuelle/communes_actuelle.csv')))
# جدول ألياس الناقصة (validation/alias_152.json) — جسر مطابقة بين أسماء ref (شوائب OCR-1985/أسماء سابقة) وأسماء المستودع الحالية
ALIAS = {r['code']: r['alias_fr'] for r in json.load(open(ROOT + 'validation/alias_152.json'))['resolved']}
RIADH = list(csv.DictReader(open(ROOT + 'data/raw/external/riadh_dairas.tsv'), delimiter='\t'))
# ملحقا الدوائر بالنسختين العربيتين — أسبقية المقعد الرسمي العربي على riadh/المستودع
A26AR = json.load(open(ROOT + 'extraction/dairas_2026_ar.json'))['wilayas']
A21AR = json.load(open(ROOT + 'extraction/dairas_2021_ar.json'))['wilayas']
AR_ANNEX = {'dairas_2026.json': A26AR, 'dairas_2021.json': A21AR}
AR_ANNEX_SRC = {'dairas_2026.json': 'ملحق DE 26-253 عربي (JO n°52/2026)',
                'dairas_2021.json': 'ملحق DE 21-198 عربي (JO n°38/2021)'}
# جسور أسماء JO → إملاء ref/repo (فروق طبعة موثقة)
BRIDGE_JO = {('52', 'Tamter'): 'Tamtert'}   # ملحق 21-198 FR يطبع 'Tamter'، والعربي/repo 'Tamtert'/'تامترت'

# ---------- التسوية الفرنسية (منهجية diff_fr_ar) ----------
def norm_fr(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = s.upper()
    s = re.sub(r'[’\'`]', '', s)
    s = re.sub(r'[^A-Z]', '', s)
    return s

# هيكل سواكن: مطابقة مرنة للتهجئات المتعددة (Fenoghil/Fenoughil، Temacine/Tamacine، Blidat Ameur/Blidet Amor)
def skel(s):
    t = norm_fr(s)
    t = re.sub(r'[AEIOUY]', '', t)
    # انهيار التكرار
    t = re.sub(r'(.)\1+', r'\1', t)
    return t

# فهرس أسماء الدوائر العربية من riadh + المستودع (مفتاح: تسوية fr)
AR_FROM = {}
for r in RIADH:
    k = norm_fr(r['daira'])
    if k and r.get('daira_ar', '').strip():
        AR_FROM.setdefault(k, ('riadh2002', r['daira_ar'].strip()))
for r in REPO_DAIRAS:
    k = norm_fr(r['LbDaira'])
    if k and r.get('LbDaira_AR', '').strip():
        # أسبقية المستودع (أحدث) على riadh 2002
        AR_FROM[k] = ('repo2026', r['LbDaira_AR'].strip())

def ar_for(daira_fr, seat_fr):
    for cand in (daira_fr, seat_fr):
        k = norm_fr(cand)
        if k in AR_FROM:
            return AR_FROM[k]
    for cand in (daira_fr, seat_fr):
        k = skel(cand)
        hits = [v for kk, v in AR_FROM.items() if skel(kk) == k]
        if len(hits) == 1:
            return hits[0]
    return (None, '')

# ---------- بلديات reference_state حسب الولاية ----------
ref_communes = defaultdict(list)   # wcode -> [(code, name_fr, name_ar)]
for code, c in REF['state'].items():
    ref_communes[c['wilaya']].append((code, c['name'], c.get('name_ar', '')))

# فهرس مطابقة أسماء JO -> رمز مرجعي (داخل الولاية)
def name_index(wcode):
    idx = defaultdict(list)
    for code, fr, ar in ref_communes[wcode]:
        idx[norm_fr(fr)].append(code)
        if ar:
            idx[ar.replace(' ', '')].append(code)
        al = ALIAS.get(code)
        if al:
            idx[norm_fr(al)].append(code)   # مفتاح الاسم الحالي (جسر الألياس)
    return idx

# ---------- المصدر 3: المستودع (تجميع بلدية-بلدية) ----------
repo_comm_by_wd = defaultdict(list)   # (wcode, daira_fr) -> [(code, name_fr)]
repo_daira_info = {}                  # (wcode, daira_fr) -> (ar, seat)
for r in REPO_COMMUNES:
    w = r['CdWilaya_2026']
    d = r['LbDaira'].strip()
    # الرمز المرجعي: نطابق بالاسم داخل الولاية (الرموز بالمستودع 6-أرقام بترقيم داخلي متغير)
    repo_comm_by_wd[(w, d)].append((r['LbCommune'].strip(), r['LbCommune_AR'].strip()))
for r in REPO_DAIRAS:
    w = r['CdWilaya_2026']
    repo_daira_info.setdefault((w, r['LbDaira'].strip()),
                               (r['LbDaira_AR'].strip(), r['LbChefLieuDaira'].strip()))

# ---------- بناء لكل ولاية ----------
layer = {}     # wcode -> {source, dairas:[{name_fr,name_ar,seat_fr,seat_note,communes:[codes]}], problems:[]}
report = {'per_wilaya': [], 'jo_vs_repo': [], 'unmatched': [], 'ar_missing': [], 'seat_not_commune': [],
          'ar_seat_variants': [], 'commune_ar_variants': []}
SRC_NAME = {'dairas_2026.json': 'DE 26-253 (JO n°52/2026)',
            'dairas_2021.json': 'DE 21-198 (JO n°38/2021)',
            'repo': 'algerie-decoupage (مدقق JO، وضع 2026)'}

def build_from_jo(wcode, jo_w, src):
    """jo_w: {name, dairas:[{seat, communes:[names]}]}؛ الملحق العربي الموازي من AR_ANNEX[src]"""
    ar_w = AR_ANNEX[src].get(wcode)
    idx = name_index(wcode)
    used = set()
    dairas = []
    probs = []
    code_ar = {}                      # رمز البلدية -> اسمها بالملحق العربي (بالرمز لا بالموضع)
    for di, d in enumerate(jo_w['dairas']):
        seat = d.get('seat', '')
        ar_comms = ar_w['dairas'][di]['communes_ar'] if ar_w and di < len(ar_w['dairas']) else []
        codes = []
        for j, cn0 in enumerate(d['communes']):
            cn = BRIDGE_JO.get((wcode, cn0), cn0)   # جسر فرق الطبعة
            k = norm_fr(cn)
            hit = [c for c in idx.get(k, []) if c not in used]
            if not hit:
                # المرحلة 2: هيكل سواكن داخل الولاية (تصادم واحد فقط)
                sk = skel(cn)
                cands = [code for code, fr, _ar in ref_communes[wcode]
                         if skel(fr) == sk and code not in used]
                hit = cands[:1] if len(cands) == 1 else []
            if not hit:
                # محاولة بالمطابقة العربية
                hit = [c for c, fr, ar in ref_communes[wcode] if ar and ar.replace(' ', '') == cn.replace(' ', '') and c not in used]
            if hit:
                codes.append(hit[0]); used.add(hit[0])
                if j < len(ar_comms):
                    code_ar[hit[0]] = ar_comms[j]
            else:
                probs.append(f"بلدية JO بلا رمز مرجعي: {cn}")
        dairas.append({'name_fr': seat, 'seat_fr': seat, 'communes': codes})
    # أسماء البلديات العربية: المقارنة بالرمز ضد reference_state (توثيق الفروق بين النسختين)
    ref_ar = {code: ar for code, fr, ar in ref_communes[wcode]}
    for code in code_ar:
        ra = ref_ar.get(code, '')
        if ra and code_ar[code] != ra:
            report['commune_ar_variants'].append(
                {'wilaya': wcode, 'code': code, 'annex_ar': code_ar[code], 'ref_ar': ra})
    for i, d in enumerate(dairas):
        fb_src, fb_ar = ar_for(d['name_fr'], d['seat_fr'])   # ar_for يرجع (المصدر، الاسم)
        if ar_w and i < len(ar_w['dairas']):
            sa = ar_w['dairas'][i]['seat_ar']
            d['name_ar'], d['ar_source'] = sa, AR_ANNEX_SRC[src]
            d['communes_ar_annex'] = [code_ar.get(c, '') for c in d['communes']]
            if fb_ar and fb_ar != sa:
                report['ar_seat_variants'].append({'wilaya': wcode, 'seat_fr': d['name_fr'],
                                                   'annex_ar': sa, 'fallback_ar': fb_ar, 'fallback_src': fb_src})
        else:
            d['name_ar'], d['ar_source'] = fb_ar, fb_src
            d['communes_ar_annex'] = []
            if not fb_ar:
                report['ar_missing'].append((wcode, d['name_fr']))
    # مقعد ليس بلدية ضمن الدائرة؟
    all_codes = {code: {'name_fr': fr} for code, fr, _ar in ref_communes[wcode]}
    for d in dairas:
        cnorm = norm_fr(d['seat_fr'])
        members = [all_codes[c]['name_fr'] for c in d['communes']]
        if cnorm not in {norm_fr(m) for m in members}:
            report['seat_not_commune'].append((wcode, d['name_fr'], src))
            d['seat_note'] = 'مقعد الدائرة غير مطابق لاسم بلدية بالقسم — كما في نص JO'
    return {'source': SRC_NAME[src], 'dairas': dairas, 'problems': probs}

for wcode in sorted(ref_communes):
    if wcode in D26:
        layer[wcode] = build_from_jo(wcode, D26[wcode], 'dairas_2026.json')
    elif wcode in D21:
        layer[wcode] = build_from_jo(wcode, D21[wcode], 'dairas_2021.json')
    else:
        dairas = []
        probs = []
        # بلديات المستودع لهذه الولاية
        wd = defaultdict(list)
        for (w, d), lst in repo_comm_by_wd.items():
            if w == wcode:
                wd[d] = lst
        idx = name_index(wcode)
        used = set()
        for d_fr in wd:
            ar, seat = repo_daira_info.get((wcode, d_fr), ('', ''))
            codes = []
            for name_fr, _ar in wd[d_fr]:
                hit = [c for c in idx.get(norm_fr(name_fr), []) if c not in used]
                if not hit:
                    sk = skel(name_fr)
                    cands = [code for code, fr, _ar in ref_communes[wcode]
                             if skel(fr) == sk and code not in used]
                    hit = cands[:1] if len(cands) == 1 else []
                if hit:
                    codes.append(hit[0]); used.add(hit[0])
                else:
                    probs.append(f"بلدية مستودع بلا رمز مرجعي: {name_fr}")
            fb_src, fb_nm = ar_for(d_fr, seat)
            dairas.append({'name_fr': d_fr, 'name_ar': ar or fb_nm,
                           'ar_source': 'repo2026' if ar else fb_src, 'seat_fr': seat, 'communes': codes})
        layer[wcode] = {'source': SRC_NAME['repo'], 'dairas': dairas, 'problems': probs}

# مقارنة JO مقابل المستودع لولايات الـJO (أعداد الدوائر)
for wcode in sorted(set(list(D26) + list(D21))):
    if wcode in layer:
        n_jo = len(layer[wcode]['dairas'])
        n_repo = len(repo_comm_by_wd.get_group_keys(wcode)) if hasattr(repo_comm_by_wd, 'get_group_keys') else \
            len({d for (w, d) in repo_comm_by_wd if w == wcode})
        if n_jo != n_repo:
            report['jo_vs_repo'].append({'wilaya': wcode, 'jo': n_jo, 'repo': n_repo,
                'jo_dairas': [d['name_fr'] for d in layer[wcode]['dairas']],
                'repo_dairas': sorted({d for (w, d) in repo_comm_by_wd if w == wcode})})

# بلديات بلا إسناد/مكررة
all_codes = list(REF['state'].keys())
assigned = [c for w in layer.values() for d in w['dairas'] for c in d['communes']]
dup = [c for c in set(assigned) if assigned.count(c) > 1]
missing = [c for c in all_codes if c not in assigned]
extra = [c for c in set(assigned) if c not in set(all_codes)]

total_d = sum(len(w['dairas']) for w in layer.values())
meta = {'total_communes': len(assigned), 'unique_assigned': len(set(assigned)),
        'duplicates': dup, 'missing_assignment': missing, 'phantom_codes': extra,
        'total_dairas': total_d,
        'per_source': {SRC_NAME[k]: sum(len(w['dairas']) for w in layer.values() if w['source'] == SRC_NAME[k])
                       for k in SRC_NAME}}
report['meta'] = meta
out = {'meta': {'built_from': 'dairas_2026 + dairas_2021 + algerie-decoupage', 'sources': SRC_NAME,
                'total_dairas': total_d}, 'wilayas': layer}
json.dump(out, open(ROOT + 'extraction/dairas_layer.json', 'w'), ensure_ascii=False, indent=1)
json.dump(report, open(ROOT + 'validation/dairas_diff.json', 'w'), ensure_ascii=False, indent=1)

print(f"دوائر= {total_d} | إسنادات= {len(assigned)} فريدة={len(set(assigned))} مكررة={len(dup)} ناقصة={len(missing)} شبحية={len(extra)}")
print('مقاعد ليست بلديات:', report['seat_not_commune'])
print('JO≠repo:', [(d['wilaya'], d['jo'], d['repo']) for d in report['jo_vs_repo']])
print('بلا اسم عربي:', report['ar_missing'])
print('بلا رمز:', [p for w in layer.values() for p in w['problems']][:10])
for wcode in sorted(layer):
    w = layer[wcode]
    print(f"  {wcode}: دوائر={len(w['dairas']):2} بلديات={sum(len(d['communes']) for d in w['dairas']):3} [{w['source'][:22]}]")
