#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""دمج الطبقة العربية على reference_state_v2 (يُشغّل بعد build_phase2 مباشرة).
الأولوية: الملحقات العربية الرسمية (2026→2021→1998، أحدث أولاً) ← riadh2002 (ثانوي).
الرموز الرسمية التي لم تعد برمزها النهائي تُنشر عبر تتبع origin (رمز 1985).
حالة خاصة: 4241 (تبادل الخليتين في الطبعة العربية — موثق)."""
import json

def main():
    doc = json.load(open('extraction/reference_state_v2.json'))
    st = doc['state']
    origin = {r['history'][0]['code']: c for c, r in st.items()}
    off = {}
    for f, namekey, seatkey, tag in (('extraction/annexe_2026_ar.json', 'name', 'seat', 'AIM 05/05/2026 (JO 58) عربي'),
                                     ('extraction/annexe_2021_ar.json', 'name_ar', 'seat_ar', 'AIM 12/09/2021 (JO 79) عربي'),
                                     ('extraction/annexe_1998_ar.json', 'name_ar', 'seat_ar', 'AIM 21/03/1998 (JO 23) عربي')):
        d = json.load(open(f))
        for s in d['sections']:
            if s.get('type') not in ('wilaya', None):
                continue
            for c in s.get('communes', []):
                nm = c.get(namekey) or c.get('name_ar') or ''
                sd = c.get(seatkey) or c.get('seat_ar') or c.get('seat', '') or ''
                off.setdefault(c['code'], (nm, sd, tag))
    # قراءات بصرية موثقة من A1985044 (أولوية فوق الثانوي)
    try:
        for s in json.load(open('extraction/a1985044_spotreads.json'))['sections']:
            for c in s['communes']:
                off.setdefault(c['code'], (c['name_ar'], c.get('seat_ar',''),
                                'A1985044 (JO 44 عربي) قراءة بصرية موثقة'))
    except FileNotFoundError:
        pass
    rd = {r['post_code'][0:2] + r['post_code'][3:5]: r
          for r in json.load(open('data/raw/external/riadh_communes.json'))}
    official_n = riadh_n = 0
    for code, rec in st.items():
        if code in off:
            nm, sd, tag = off[code]
            rec['name_ar'] = nm
            if sd: rec['seat_ar'] = sd
            rec['name_ar_src'] = tag
            official_n += 1
        elif code in rd:
            rec['name_ar'] = rd[code]['name_ar']
            rec['name_ar_src'] = 'riadh2002 (ثانوي)'
            riadh_n += 1
    for code, (nm, sd, tag) in off.items():
        if code in st:
            continue
        final = origin.get(code)
        if final and 'name_ar' not in st[final]:
            st[final]['name_ar'] = nm
            if sd: st[final]['seat_ar'] = sd
            st[final]['name_ar_src'] = tag + ' (برمز 1985 ' + code + ')'
            official_n += 1
    # 4241: فك تبادل الخليتين وفق خلاصة FR/ONS
    r = st['4241']
    r['name_ar'], r['seat_ar'] = r.get('seat_ar', 'بني ميلك'), r.get('name_ar', 'بومعين')
    r['name_ar_src'] = 'AIM 21/03/1998 (JO 23) عربي — بعد فك تبادل الخليتين وفق FR/ONS'
    r['name_ar_note'] = 'طبعة JO العربية طَبعت (الاسم=بومعين/المقر=بني ميلك) بينما FR وONS 2008 يؤكدان الاسم=Béni Milleuk والمقر=Bouyamine'
    missing = [c for c in st if 'name_ar' not in st[c]]
    doc['meta']['arabic_layer'] = {'official': official_n, 'riadh_secondary': riadh_n,
        'missing': len(missing), 'special_1600': 'كيان مدينة الجزائر — خارج جدول البلديات',
        'qa_1998ar': 'تحكيم بصري 4x كامل + تصحيح 0917/3513/3535'}
    json.dump(doc, open('extraction/reference_state_v2.json', 'w'), ensure_ascii=False, indent=1)
    print(f"رسمي={official_n} riadh={riadh_n} بلا عربي={len(missing)}")

if __name__ == '__main__':
    main()
