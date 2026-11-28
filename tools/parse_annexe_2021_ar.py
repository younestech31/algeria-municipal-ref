#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""استخراج ملحق AIM 2021 العربي من A2021079 (ص14-22) — معمارية قوية:
1) تنظيف NFKC، 2) فصل «الجداول» بعلامات الأعمدة، 3) إسناد كل جدول لولاية
بأغلبية رموزها (مع فحص الانعكاس RTL)، 4) الرؤوس تعطي (اسم الولاية عربياً، العدد المعلن)،
5) المواءمة النهائية مع annexe_2021_fr.json (الرموز المُدققة) بالترتيب.
"""
import pymupdf, json, re, unicodedata
from collections import Counter, defaultdict

AR = '٠١٢٣٤٥٦٧٨٩'
def N(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'[\u064B-\u0652\u0670\u0640]', '', s)
    s = re.sub(r'[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', s)
    return s

def to_ascii(s):
    return ''.join(str(AR.index(ch)) if ch in AR else ch for ch in s if ch in AR or ch.isdigit())

NOISE = re.compile(r'^(الجريدة|الملحق|\d+م\d+|7١ أكتوبر|0$|2$)$')

def main():
    d = pymupdf.open('data/raw/2021/A2021079.pdf')
    lines = []
    for pno in range(13, 22):
        for raw in d[pno].get_text().splitlines():
            t = N(raw).strip()
            if not t or NOISE.match(t) or t.startswith('العدد') \
               or re.match(r'^[0-9٠-٩]{1,2}\s*أكتوبر', t) \
               or t.startswith('الملحق') or t.startswith('الجريدة') or t.startswith('الجمهوري'):
                continue
            lines.append((pno + 1, t))
    # 1) الرؤوس + الجداول
    headers = []      # {wilaya_code, name, declared, cont}
    tables = []       # {names, codes, seats, page}
    cur_table = None
    col = None
    pending_header = None
    for pno, t in lines:
        m_cont = re.match(r'^الولاية\s*:\s*(.+?)\s*\)\s*تابع\s*\(\s*$', t)
        m_head = re.match(r'^الولاية\s*:\s*(.+)$', t)
        if m_cont:
            if pending_header is not None:
                headers.append(pending_header)
            pending_header = {'cont': True, 'name': m_cont.group(1).strip()}
            continue
        if m_head and 'بدون تغيير' not in t:
            if pending_header is not None:
                headers.append(pending_header)
            pending_header = {'cont': False, 'name': m_head.group(1).strip()}
            continue
        if re.match(r'^رقم الولاية\s*:', t) and pending_header is not None:
            pending_header['code'] = to_ascii(re.sub(r'^رقم الولاية\s*:\s*', '', t).strip())
            continue
        if re.match(r'^عدد البلديات\s*:', t) and pending_header is not None:
            pending_header['declared'] = to_ascii(re.sub(r'^عدد البلديات\s*:\s*', '', t).strip())
            continue
        if t == 'البلدية':
            if pending_header is not None:
                headers.append(pending_header); pending_header = None
            if cur_table is not None and not cur_table['names'] and cur_table['codes'] and cur_table['seats']:
                col = 'n'; continue   # ترتيب معكوس (c,s,n): اكمال نفس الجدول
            cur_table = {'names': [], 'codes': [], 'seats': [], 'page': pno}
            tables.append(cur_table); col = 'n'; continue
        if t == 'رقم البلدية':
            if cur_table is not None and cur_table['names'] and cur_table['codes']:
                cur_table = {'names': [], 'codes': [], 'seats': [], 'page': pno}
                tables.append(cur_table)
            col = 'c'; continue
        if t == 'المقر' or t == 'المقر':
            col = 's'; continue
        if 'بدون تغيير' in t:
            continue
        if cur_table is None:
            continue
        if col == 'n': cur_table['names'].append(t)
        elif col == 'c':
            digits = to_ascii(t)
            if digits: cur_table['codes'].append(digits)
        elif col == 's': cur_table['seats'].append(t)
    if pending_header is not None:
        headers.append(pending_header)
    print(f"headers={len(headers)} tables={len(tables)}")
    # 2) إسناد الجداول: الزوج الثابت عبر الرموز = رمز الولاية (بصيغة معكوسة RTL)
    for tb in tables:
        c4 = [c for c in tb['codes'] if len(c) == 4]
        first = Counter(c[:2] for c in c4)
        last = Counter(c[2:] for c in c4)
        const = None
        for pos, cnt in (('f', first), ('l', last)):
            items = cnt.most_common()
            if items and len(c4) >= 2:
                p, n = items[0]
                second = items[1][1] if len(items) > 1 else 0
                if n >= max(2, int(0.7 * len(c4))) and second < n:
                    const = p
        tb['wilaya'] = const[::-1] if const else None   # الانعكاس: RTL
        tb['vote'] = (first.most_common(1), last.most_common(1))
    # 3) دمج الجداول المتتالية لنفس الولاية + تطابق مع الرؤوس
    by_w = defaultdict(list)
    for tb in tables:
        by_w[tb['wilaya']].append(tb)
    fr0 = json.load(open('extraction/annexe_2021_fr.json'))
    fr_codes0 = {s['wilaya_code'] for s in fr0['sections'] if s.get('type') == 'wilaya'}
    hmap = {}
    for h in headers:
        if not h.get('cont') and h.get('code'):
            cands = {h['code'], h['code'][::-1]}
            for cd in cands:
                if cd in fr_codes0:
                    hmap.setdefault(cd, h)
                else:
                    hmap.setdefault(h['code'], h)
    print("\n== الجداول حسب الولاية (مع التصويت):")
    for W in sorted(by_w, key=lambda x: (x is None, x)):
        tot = sum(len(t['names']) for t in by_w[W])
        hdr = hmap.get(W)
        dec = hdr['declared'] if hdr else '?'
        v = by_w[W][0]['vote']
        print(f" W{W} {hdr['name'] if hdr else '?':<18} rows={tot} declared={dec} votes={v} tables={len(by_w[W])}")
    # 4) التجميع النهائي: مواءمة مع الفرنسي المدقق
    fr = json.load(open('extraction/annexe_2021_fr.json'))
    fr_sec = {s['wilaya_code']: s for s in fr['sections'] if s.get('type') == 'wilaya'}
    out = {'meta': {'source': 'A2021079.pdf (JO n°79 عربي، 17/10/2021) ص14-22 — نص قابل للاستخراج',
                    'note': 'الرموز من annexe_2021_fr.json (المُدققة)؛ الأسماء العربية بالترتيب المتطابق',
                    'pairs': []}, 'sections': []}
    problems = []
    for W in sorted(by_w, key=lambda x: (x is None, x)):
        if W is None:
            continue
        tbs = sorted(by_w[W], key=lambda t: (t['page'],))
        names, seats = [], []
        for t in tbs:
            names += t['names']; seats += t['seats']
        frs = fr_sec.get(W)
        if not frs:
            problems.append((W, 'لا قسم فرنسي مقابل')); continue
        codes = [c['code'] for c in frs['communes']]
        if len(names) != len(codes):
            problems.append((W, f"عدد الأسماء {len(names)} ≠ الفرنسي {len(codes)} | names={names} | seats={seats}")); continue
        # تحقق رموز: كل رمز 4-خانات في الجداول يعرف رمز الولاية
        def code_ok(c, W):
            for cc in (c, c[::-1]):
                if cc[:2] == W or cc[2:] == W: return True
            return False
        bad_codes = [c for t in tbs for c in t['codes'] if len(c) == 4 and not code_ok(c, W)]
        hdr = hmap.get(W)
        sec = {'wilaya_code': W, 'wilaya_name_ar': hdr['name'] if hdr else '',
               'declared': len(codes), 'communes': [
                   {'code': codes[i], 'name_ar': names[i], 'seat_ar': seats[i] if i < len(seats) else ''}
                   for i in range(len(codes))]}
        out['sections'].append(sec)
        out['meta']['pairs'].append({'wilaya': W, 'rows': len(codes), 'tables': len(tbs), 'bad_codes': len(bad_codes)})
        if bad_codes:
            problems.append((W, f"رموز ناقصة المصدر: {bad_codes[:5]}"))
    print("== المشاكل:", problems if problems else "لا شيء — كل الأقسام موائمة")
    json.dump(out, open('extraction/annexe_2021_ar.json', 'w'), ensure_ascii=False, indent=1)
    tot = sum(len(s['communes']) for s in out['sections'])
    print(f"annexe_2021_ar.json: {len(out['sections'])} أقسام / {tot} صفاً")

if __name__ == '__main__':
    main()
