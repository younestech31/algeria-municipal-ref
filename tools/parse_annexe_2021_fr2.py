#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""استخراج ملحق AIM 2021 الفرنسي من الطبقة النصية لF2021079 (ص13-19).
الجداول تسبق رؤوسها في التدفق؛ الإسناد برموز الجداول (LTR سليم).
ثم تقاطع كامل مع annexe_2021_fr.json (النسخة البصرية) قبل الاستبدال."""
import pymupdf, json, re
from collections import Counter, defaultdict

def main():
    d = pymupdf.open('data/raw/2021/F2021079.pdf')
    tables, headers = [], []
    cur = None; col = None
    pending = None
    for pno in range(12, 19):
        for raw in d[pno].get_text().splitlines():
            t = raw.strip()
            if not t: continue
            if t.startswith('JOURNAL OFFICIEL') or re.match(r'^\d+ Rabie', t) or t.startswith('octobre 2021'):
                continue
            if re.match(r'^\d{1,2}$', t): continue
            m = re.match(r"^WILAYA\s+(?:D’|DE\s+|D’)?\s*(.+?)(?:\s+\(suite\))?\s*$", t)
            if m and 'SANS CHANGEMENT' not in t:
                pending = {'name': m.group(1).strip(), 'page': pno + 1, 'cont': '(suite)' in t}
                continue
            if pending is not None and re.match(r'^N° DE CODE\s*:', t):
                pending['code'] = re.sub(r'^N° DE CODE\s*:\s*', '', t).strip()
                continue
            if pending is not None and re.match(r'^NOMBRE DE COMMUNES\s*:', t):
                pending['declared'] = int(re.sub(r'^NOMBRE DE COMMUNES\s*:\s*', '', t).strip())
                headers.append(pending); pending = None
                continue
            if t == 'COMMUNES':
                if pending is not None:
                    headers.append(pending); pending = None
                cur = {'names': [], 'codes': [], 'seats': [], 'page': pno + 1}
                tables.append(cur); col = 'hdr'; continue
            if col == 'hdr':
                if t == 'SIEGES': col = 'n'   # آخر علامة ثم البيانات: أسماء → رموز → مقرات
                continue
            if 'SANS CHANGEMENT' in t: continue
            if cur is None or col is None: continue
            if col == 'n':
                if re.match(r'^\d{4}$', t):
                    cur['codes'].append(t); col = 'c'
                else: cur['names'].append(t)
            elif col == 'c':
                if re.match(r'^\d{4}$', t): cur['codes'].append(t)
                else: col = 's'; cur['seats'].append(t)
            elif col == 's': cur['seats'].append(t)
    if pending is not None: headers.append(pending)
    print(f"tables={len(tables)} headers={len(headers)}")
    # إسناد بالرموز (LTR: أول خانتين)
    for tb in tables:
        votes = Counter(c[:2] for c in tb['codes'])
        tb['wilaya'] = votes.most_common(1)[0][0] if votes else None
    by_w = defaultdict(list)
    for tb in tables: by_w[tb['wilaya']].append(tb)
    hmap = {}
    for h in headers:
        if h.get('code'): hmap[h['code']] = h
    sections = []
    for W in sorted(by_w):
        tbs = sorted(by_w[W], key=lambda t: t['page'])
        names, codes, seats = [], [], []
        for t in tbs: names += t['names']; codes += t['codes']; seats += t['seats']
        hdr = hmap.get(W)
        if hdr is None:
            print(f"!! جدول W{W} بلا رأس — صفوف={len(codes)} codes[:4]={codes[:4]}")
            continue
        sections.append({'type': 'wilaya', 'wilaya_code': W,
                         'wilaya_name': hdr['name'] if hdr else '',
                         'declared': hdr.get('declared'), 'commune_count': len(codes),
                         'communes': [{'code': codes[i], 'name': names[i],
                                       'seat': seats[i] if i < len(seats) else '',
                                       'page': tbs[0]['page']} for i in range(len(codes))],
                         'pages': [t['page'] for t in tbs]})
        ok = hdr and hdr.get('declared') == len(codes)
        print(f" W{W} {hdr['name'] if hdr else '?':<22} rows={len(codes)} declared={hdr.get('declared') if hdr else '?'} {'OK' if ok else '<<!'}")
    # ===== التقاطع مع النسخة البصرية =====
    old = json.load(open('extraction/annexe_2021_fr.json'))
    old_sec = {s['wilaya_code']: s for s in old['sections'] if s.get('type') == 'wilaya'}
    diffs = []
    for W, osec in old_sec.items():
        nsec = next((s for s in sections if s['wilaya_code'] == W), None)
        if not nsec:
            diffs.append((W, 'مفقود في النسخة النصية')); continue
        oc = {c['code']: c['name'] for c in osec['communes']}
        nc = {c['code']: c['name'] for c in nsec['communes']}
        if oc != nc:
            only_o = set(oc) - set(nc); only_n = set(nc) - set(oc)
            name_diff = [(k, oc[k], nc[k]) for k in set(oc) & set(nc) if oc[k] != nc[k]]
            diffs.append((W, f"codes only-old={sorted(only_o)} only-new={sorted(only_n)} names={name_diff[:6]}"))
    new_w = [s['wilaya_code'] for s in sections if s['wilaya_code'] not in old_sec]
    print("\n== التقاطع مع البصرية:", diffs if diffs else "تطابق تام 1:1", "| أقسام جديدة:", new_w)
    tot = sum(len(s['communes']) for s in sections)
    print(f"الإجمالي النصي: {len(sections)} أقسام / {tot} صفاً")
    json.dump({'sections': sections, 'tables_debug': [{k: v for k, v in t.items()} for t in tables]},
              open('/tmp/a2021_fr_text.json', 'w'), ensure_ascii=False)
    return diffs, sections, tot

if __name__ == '__main__':
    main()
