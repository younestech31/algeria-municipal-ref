#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مقارنة منهجية فرنسي↔عربي لكل رمز في reference_state_v2.
المنهج: هيكل السواكن (consonant skeleton) عربي↔لاتيني يتجاهل اختلافات حروف العلة
الإملائية ويكشف اختلاف الكيان (انزياح صفوف/تسمية مختلفة).
التصنيف: match_exact / variant (نفس الكيان، تهجئة مختلفة) / MISMATCH (كيان مختلف — خطأ بيانات).
"""
import json, re, unicodedata, difflib

AR2LAT = {'ا':'','أ':'','إ':'','آ':'','ء':'','ؤ':'','ئ':'','و':'','ي':'','ى':'','ة':'',
 'ب':'B','ت':'T','ث':'TH','ج':'J','ح':'H','خ':'KH','د':'D','ذ':'D','ر':'R','ز':'Z',
 'س':'S','ش':'CH','ص':'S','ض':'D','ط':'T','ظ':'D','ع':'','غ':'GH','ف':'F','ق':'Q',
 'ك':'K','ل':'L','م':'M','ن':'N','ه':'H','ڨ':'Q','ڭ':'G','ڤ':'F','پ':'B','چ':'CH','گ':'G',
 '\u06be':'H','\u06a9':'K','\u06af':'G','\u06cc':'','\u06d2':''}
def ar_skel(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'[\u064B-\u0652\u0670\u0640\u200e\u200f]', '', s)
    s = re.sub(r'(^|\s)ال(?=[\u0600-\u06FF])', r'\1', s)   # ال التعريف لكل كلمة
    s = s.replace('آيث', 'بني').replace('إيث', 'بني')          # آيث = Beni بالقبائلية
    s = re.sub(r'\bبلدية\s+', '', s)
    out = []
    for ch in s:
        if ch == ' ': out.append(' ')
        elif ch in AR2LAT: out.append(AR2LAT[ch])
    return re.sub(r'\s+', ' ', ''.join(out)).strip()

def lat_skel(s):
    s = unicodedata.normalize('NFD', s or '')
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    s = s.upper()
    s = re.sub(r"[^A-Z ]", '', s)
    s = re.sub(r'\bEL\b|\bAL\b|\bDE\b|\bDU\b|\bED\b|\bES\b|\bLES\b|\bBLD\b|COMMUNE', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def merge(s):
    for a, b in (('KH','H'),('GH','G'),('TH','T'),('CH','S'),('DH','D'),('Q','G'),('K','G'),('C','G')):
        s = s.replace(a, b)
    return s
VOW = re.compile(r'[AEIOUYW]')
def score(ar, lat):
    a, l = ar_skel(ar).replace(' ',''), lat_skel(lat).replace(' ','')
    a, l = VOW.sub('', a), VOW.sub('', l)   # الجانبان سواكن فقط (و/ي/ا ↔ A/E/I/O/U/Y/W)
    if not a or not l: return 0.0
    r1 = difflib.SequenceMatcher(None, a, l).ratio()
    r2 = difflib.SequenceMatcher(None, merge(a), merge(l)).ratio()
    return max(r1, r2)

# أزواج اصطلاحية/شواذ JO موثقة — تعتبر variant لا MISMATCH
CONV = {'1601': 'Alger-centre ↔ الجزائر الوسطى', '1607': 'Casbah ↔ القصبة',
        '1609': 'بشر مراد رايس — خطأ طباعة JO العربي (الصواب بئر)', '1634': 'بنّ التونة — شذوذ طبعة JO العربي موثق',
        '0910': 'المقرون — شذوذ طبعة JO العربي موثق (الصواب العفرون)', '4215': 'التّاطور — شذوذ طبعة JO العربي موثق',
        '4241': 'تبادل الخليتين في الطبعة العربية — موثق', '2653': 'Deux Bassins ↔ الحوضان (ترجمة رسمية)',
        '3518': 'تمزريفيت — قراءة الطبعة العربية (Timezrit بالأمازيغية)', '3525': 'تورة — شذوذ طبعة JO (Taourga)',
        '3611': 'Lac des Oiseaux ↔ بحيرة الطيور (ترجمة رسمية)',
        '1823': 'تيمير وادي عجول ↔ Kiri/Keémir Oued Adjoul (صيغ أمازيغية متعددة لنفس الكيان — A1985044 ص24)'}

def main():
    doc = json.load(open('extraction/reference_state_v2.json'))
    st = doc['state']
    rows = []
    for code, r in st.items():
        fr = r['name']
        ar = r.get('name_ar', '')
        alt = r.get('name_alt_ons2008', '')
        s1 = score(ar, fr)
        s2 = score(ar, alt) if alt else 0.0
        s = max(s1, s2)
        if not ar:
            cat = 'no_ar'; used = ''
        elif s >= 0.75: cat, used = 'match', ('fr' if s1 >= s2 else 'ons')
        elif s >= 0.45: cat, used = 'variant', ('fr' if s1 >= s2 else 'ons')
        elif code in CONV: cat, used = 'variant', 'conv'
        else: cat, used = 'MISMATCH', ('fr' if s1 >= s2 else 'ons')
        rows.append({'code': code, 'fr': fr, 'ar': ar, 'alt': alt, 'score': round(s, 3),
                     'cat': cat, 'vs': used, 'src': r.get('name_ar_src', '')})
    mism = [x for x in rows if x['cat'] == 'MISMATCH']
    from collections import Counter
    print(Counter(x['cat'] for x in rows))
    print(f"\n== MISMATCH ({len(mism)}) — كلها تحتاج تحكيم:")
    for x in sorted(mism, key=lambda t: t['code']):
        print(f"  {x['code']} FR={x['fr']!r} AR={x['ar']!r} [{x['src'].split(' — ')[0][:28]}] score={x['score']}")
    json.dump({'rows': rows}, open('validation/diff_fr_ar.json', 'w'), ensure_ascii=False, indent=1)
    print("\nsaved validation/diff_fr_ar.json")

if __name__ == '__main__':
    main()
