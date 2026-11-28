#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بناء جدول ألياس بلديات reference_state_v2 غير المسندة (الناقصة-152).
الدليل: الهوية العربية — الاسم العربي الكنوني في ref يطابق اسم المستودع العربي
(algerie-decoupage، أسماؤه اللاتينية مصححة، المقابل المرجعي لشوائب OCR-1985).
المخرجات: validation/alias_152.json  (resolved + unresolved + wilaya_dump للمتبقي)
ملاحظة منهجية: الألياس جسر مطابقة وتوثيق؛ لا يُغيَّر اسم ref التاريخي.
"""
import json, csv, re, unicodedata
from collections import defaultdict

ROOT = '/home/user/algeria-municipal-ref/'
REF = json.load(open(ROOT + 'extraction/reference_state_v2.json'))['state']
R = json.load(open(ROOT + 'validation/dairas_diff.json'))
L = json.load(open(ROOT + 'extraction/dairas_layer.json'))
REPO = list(csv.DictReader(open(ROOT + 'data/raw/external/algerie-decoupage/data/communes_actuelle/communes_actuelle.csv')))

def norm_fr(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'[^A-Z]', '', re.sub(r'[’\'`]', '', s.upper()))

def sk_ar(s):
    """تسوية عربية للتطابق: NFKC (presentation forms) + حذف تشكيل/تطويل + همزات/ياء/تاء + مسافات + اا مكررة"""
    s = unicodedata.normalize('NFKC', s or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace('\u0640', '')                       # تطويل
    for a, b in [('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ى', 'ي'), ('ه', 'ة'),
                 ('\u06BE', 'ه'), ('\u06A9', 'ك'), ('ڤ', 'ق'), ('ڭ', 'ق'), ('گ', 'ق')]:
        s = s.replace(a, b)
    s = re.sub(r'اا+', 'ا', s)                        # شوائب OCR (عين االشياخ)
    s = re.sub(r'[\s\-]', '', s)
    return s

# شغل المستودع بالولاية
repo_by_w = defaultdict(list)
for r in REPO:
    repo_by_w[r['CdWilaya_2026']].append((r['LbCommune'].strip(), r['LbCommune_AR'].strip()))

# الأسماء المستهلكة: رموز مسندة + أسماء ref الأخرى بنفس الولاية (تسويتها)
assigned = {c for wl in L['wilayas'].values() for d in wl['dairas'] for c in d['communes']}
used_ar = defaultdict(set)     # w -> {sk_ar(name_ar) للرموز المسندة}
for code, c in REF.items():
    if code in assigned:
        used_ar[c['wilaya']].add(sk_ar(c.get('name_ar', '')))

missing = sorted(R['meta']['missing_assignment'])

# ---------- إقران يدوي موثق للبقية (دليل: تقارب فرنسي/عربي + الوحيد غير المسند في ولايته) ----------
# (الرمز → (اسم المستودع الحالي، الدليل))
MANUAL = {
    # W02 — شوائب OCR-1985 في ref
    '0216': ('Oued Ghoussine',      'ref "J Oued Goussine"/واد ڨوسين ≡ وادي قوسين (شوائب OCR-1985)'),
    '0225': ('Sidi Abderrahmane',   'ref FR "Souk El Bagar" فاسد؛ AR سيدي عبد الرحمان ≡ عبد الرحمن'),
    # W04
    '0404': ('Behir Chergui',       'ref "Behir Cherguli"/الشرڨي ≡ الشرقي (ڤ→ق)'),
    '0426': ('El Rahia',            'ref "Rahia"/الراحية ≡ الرحية (ألف OCR زائدة)'),
    # W06 — 0608: خطأ طباعي بالمستودع نفسه "سوق لإثنين" (تُوثَّق لا تُعتمد)
    '0608': ('Souk El Ténine',      'ref AR (presentation forms) سوق الاثنين ≡ سوق لإثنين (خطأ طباعي repo موثق)'),
    '0618': ('Fenaïa Ilmaten',      'ref "Ifelain Ilmathen"/افناين الماثن ≡ فناية الماثن (إملاء 1985)'),
    # W09
    '0922': ('Oued Djer',           'ref "Qued Djer"/وادي الجر ≡ Oued Djer/وادي جر'),
    '0924': ('Bouarfa',             'ref "Bouarta"/بومرفة ≡ Bouarfa/بوعرفة'),
    # W15
    '1519': ('Iloula Oumalou',      'ref "Noula Oumalou"/إيلولة أمالو ≡ إيلولة أومالو (واو OCR ساقطة)'),
    '1521': ("Larbaa N'Aït Irathen", 'ref "Larba Nath Irathen"/نايت إيراثن ≡ ناث إيراثن (صيغ ناث/نايت)'),
    '1529': ('Mâatkas',             'ref "Maatka"/المعاتقة ≡ معاتقة (ال زائدة في ref)'),
    '1530': ('Aït Boumahdi',        'ref "Ait Boumehdl"/آيت بومھدى ≡ أيت بومهدي (ھ/ه)'),
    # W16 — إقران بالوحيد المتبقي في الولاية (57=57، مطابقة 56/56 سابقة)؛ Hammamet لها رمز مستقل 1624
    '1604': ('Belouizdad',          'ref "Hamma-Annassers"/حامة العناصر ≡ Belouizdad/محمد بلوزداد (الوحيد المتبقي)'),
    '1606': ('Bologhine',           'ref "Bologhine Ibnou Ziri"/إبن زيري ≡ بولوغين بن زيري'),
    # W18
    '1821': ('Ouled Yahia Khedrouche', 'ref "Khadrouch"/اولاد يحيى ≡ أولاد يحيى خدروش'),
    '1823': ('Kheïri Oued Adjoul',  'ref "Keémir Oued Adjoul"/تيمير واد عجول ≡ خيري واد عجول'),
    # W19
    '1913': ('Aïn Lagradj',         'ref "Ain Légraj"/عين لڨراج ≡ عين لقراج'),
    '1931': ('Bazer Sakra',         'ref "Bazer Sakhra"/بازر الصخرة ≡ بازر سكرة'),
    '1937': ('El Ouricia',          'ref "El Ouricta"/الأورسية ≡ أوريسيا'),
    '1956': ('Guelta Zerga',        'ref "Guelta Zerka"/القلتة الزرقاء ≡ قلتة زرقاء'),
    # W20
    '2005': ('Moulay Larbi',        'ref "Moulay Larbl"/موالي العربي ≡ مولاي العربي'),
    '2014': ('Ouled Brahim',        'ref "Ouled Bratiim"/اولاد ابراھيم ≡ أولاد إبراهيم'),
    # W21 — ref FR "Mohamed" بتر من الاسم المركب
    '2103': ('El Hadaik',           'ref "fl Hadaik"/الحدايق ≡ الحدائق (ي/ئ OCR)'),
    '2105': ('Djendel Saadi Mohamed', 'ref "Mohamed" بترٌ من الاسم المركب؛ AR جندل ≡ جندل سعدي محمد'),
    # W22
    '2209': ('Badredine El Mokrani', 'ref "Mokrani"/بدر الدين المقراني ≡ Badredine El Mokrani (repo يطبع بضرابين — خطأ طباعي موثق)'),
    '2247': ('Chettouane Belaila',  'ref "Chetouane Belafla"/شطوان بلايلة ≡ شيطوان البلايلة'),
    # W24
    '2419': ('Hammam Debagh',       'ref "Maskhoutine"/حمام مسخوطين ≡ Hammam Debagh (الوحيد المتبقي؛ فرق تسمية موثق)'),
    '2434': ('Djebala Khemissi',    'ref "Djebaliah Khemissi"/جبالة لخميسي ≡ جبالة الخميسي'),
    # W25
    '2503': ('Ibn Badis',           'ref "El Haria"/إبن باديس ≡ Ibn Badis (الاسم السابق El Haria)'),
    '2511': ('Messaoud Boudjriou',  'ref "Ain Kerma" فاسد؛ AR مسعود بوجريو ≡ Messaoud Boudjriou'),
    # W27
    '2713': ('Abdelmalek Ramdane',  'ref "Ramdane"/عبد المالك رمضان ≡ Abdelmalek Ramdane'),
    # W29 — 2909: رُفض مرشّح skel الخاطئ Mohammadia لاختلاف العربية؛ الهوية العربية تحسم Zelmata
    '2909': ('Zelmata',             'ref "M’Hamid"/زلماطة ≡ Zelmata (repo يطبع زلامطة — تبادل موضع الهمزة)'),
    '2925': ('Aïn Fras',            'ref "Aln Frass"/عين فراس ≡ Aïn Fras/عين أفرص'),
    '2944': ('Ras El Aïn Amirouche', 'ref "Ras Ain Amtrouche | 2944"/رأس العين عميروش ≡ رأس عين عميروش (ال اختلافية)'),
    '2945': ('Nesmoth',             'ref "Nesmot"/نسموط ≡ Nesmoth/نسمط'),
    # W34
    '3404': ('Mansourah',           'ref "Mansoura"/منصورة ≡ المنصورة'),
    '3431': ('Bir Kasdali',         'ref "Bir Kasdalf"/بئر قصد علي ≡ بئر قاصد علي'),
    # W35
    '3531': ('Souk El Had',         'ref "Souk Ei Had"/سوق الأحد ≡ سوق الحد'),
    # W36
    '3614': ('Chihani',             'ref "Chihant"/شهانى ≡ Chihani/شحاني'),
    # W42
    '4217': ('Aïn Tagourait',       'ref "Ain Tagouralt"/عين تقورايت ≡ عين تاقورايت'),
    # W43
    '4306': ('Teleghma',            'ref "Télerghma"/تلاغمة ≡ التلاغمة'),
    '4309': ('Benyahia Abderrahmane', 'ref "Benyahia"/بن يحيى عبد الرحمان ≡ بن يحي عبد الرحمن'),
    '4312': ('Ouled Khellouf',      'ref "Ouled Khalout"/أولاد خلوف ≡ أولاد اخلوف (repo بلا ألف ال)'),
    '4326': ('M\'Chira',            'ref "El Mechira"/المشيرة ≡ M\'Chira/مشيرة'),
    # W44
    '4414': ('Aïn Lachiakh',        'ref "Aïn Chiakh"/عين االشياخ ≡ عين الاشياخ (ترتيب الألف وهمياً)'),
    '4415': ('Oued Djemaa',         'ref "Oued Diemaa"/وادى جمعة ≡ واد الجمعة'),
    '4418': ('El Hassania',         'ref "Fl Hassania"/الحسنية ≡ الحسانية'),
    # W46
    '4626': ('Sidi Ouriache',       'ref "Tadmaya"/سيدي وريلش ≡ Sidi Ouriache/سيدي ورياش (الوحيد المتبقي)'),
    # W48
    '4830': ('Beni Zentis',         'ref "Bént Zentis"/بني زنتيس ≡ بني زنطيس'),
    '4834': ('Had Echkalla',        'ref "Hat Echkala"/حد الشقالة ≡ حد الشكالة'),
    '4838': ('Ouled Sidi Mihoub',   'ref "Ouled Sidi Mthoub"/اولاد سيدي ميهوب ≡ أولاد سيدي الميهوب'),
}

seen_repo = defaultdict(set)   # w -> {repo_fr المستعملة} — منع الازدواج
repo_norm_by_w = {w: {norm_fr(f): f for f, a in lst} for w, lst in repo_by_w.items()}
repo_ar_by_w = {w: {norm_fr(f): a for f, a in lst} for w, lst in repo_by_w.items()}
# --- idempotency: الجدول القائم يُحمل حرفياً (الخط الأنابيب دائري: الطبقة تستهلك الجدول والبانِي يستهلك قائمة الطبقة) ---
import os
prev_path = ROOT + 'validation/alias_152.json'
carried = []
covered = set()
if os.path.exists(prev_path):
    carried = json.load(open(prev_path)).get('resolved', [])
    covered = {r['code'] for r in carried}
missing = sorted(set(missing) | covered)
for r in carried:
    seen_repo[r['wilaya']].add(r['alias_fr'])
resolved, errors = carried[:], []
n_manual = n_auto = 0
for code in missing:
    if code in covered:
        continue          # محمول حرفياً من تشغيلة سابقة
    c = REF[code]; w = c['wilaya']
    ra = c.get('name_ar', '')
    if code in MANUAL:
        target, ev = MANUAL[code]
        actual = repo_norm_by_w.get(w, {}).get(norm_fr(target))
        if not actual or actual in seen_repo[w]:
            errors.append({'code': code, 'wilaya': w, 'note': f"يدوي: '{target}' غير موجود أو مستعمل في W{w}"})
            continue
        seen_repo[w].add(actual)
        resolved.append({'code': code, 'wilaya': w, 'ref_fr': c['name'], 'ref_ar': ra,
                         'alias_fr': actual, 'repo_ar': repo_ar_by_w[w][norm_fr(actual)],
                         'evidence': 'يدوي: ' + ev})
        n_manual += 1
        continue
    key = sk_ar(ra)
    cands = [(f, a) for f, a in repo_by_w.get(w, [])
             if sk_ar(a) == key and key and f not in seen_repo[w]
             and sk_ar(a) not in used_ar[w]]
    if len(cands) == 1:
        f, a = cands[0]
        seen_repo[w].add(f)
        resolved.append({'code': code, 'wilaya': w, 'ref_fr': c['name'], 'ref_ar': ra,
                         'alias_fr': f, 'repo_ar': a, 'evidence': 'AR-identity (sk_ar)'})
        n_auto += 1
    else:
        errors.append({'code': code, 'wilaya': w, 'ref_fr': c['name'], 'ref_ar': ra,
                       'cands': cands})

out = {'meta': {'missing': len(missing), 'resolved': len(resolved),
                'auto_ar_identity': n_auto, 'manual': n_manual,
                'method': 'AR-identity (sk_ar: NFKC+تطويل+تشكيل+همزات+اا) + إقران يدوي موثق بالوحيد المتبقي داخل الولاية'},
       'resolved': resolved, 'errors': errors,
       'wilaya_dump': {w: sorted(repo_by_w[w]) for w in {u['wilaya'] for u in errors}}}
json.dump(out, open(ROOT + 'validation/alias_152.json', 'w'), ensure_ascii=False, indent=1)
print(f"الناقصة= {len(missing)} | محسومة= {len(resolved)} (هوية عربية {n_auto} + يدوي موثق {n_manual}) | أخطاء= {len(errors)}")
for e in errors:
    print('  خطأ:', e)
if errors:
    raise SystemExit('أخطاء لم تُحل — راجع validation/alias_152.json')
