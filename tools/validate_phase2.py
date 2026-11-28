#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""التحقق الشامل من reference_state_v2 — كل المقاييس يجب أن تكون خضراء."""
import json, re
from collections import defaultdict

def main():
    doc = json.load(open('extraction/reference_state_v2.json'))
    st, meta = doc['state'], doc['meta']
    d85 = json.load(open('extraction/annexe_1985_fr.json'))
    d21 = json.load(open('extraction/annexe_2021_fr.json'))
    d26 = json.load(open('extraction/annexe_2026_fr.json'))
    c98 = json.load(open('extraction/changes_1998.json'))
    ok, fails = [], []

    def chk(name, cond, detail=''):
        (ok if cond else fails).append((name, detail))

    # 1) الأحجام والتفرد
    chk('size=1541', len(st) == 1541, f"n={len(st)}")
    chk('codes unique', len(set(st)) == len(st))
    # 2) 69 ولاية برموز 01-69
    ws = {r['wilaya'] for r in st.values()}
    chk('wilayas=69', len(ws) == 69, f"n={len(ws)}")
    chk('wilaya codes 01..69', ws == {f"{i:02d}" for i in range(1, 70)})
    # 3) سلاسل التاريخ: تبدأ 1985 وتنتهي 2026 وتتسق داخلياً
    bad_chain = []
    for code, r in st.items():
        h = r['history']
        if not h or h[0]['stage'] != 'AIM 22/06/1985 (JO 44)': bad_chain.append((code, 'start'))
        if h[-1]['stage'] != 'AIM 05/05/2026 (JO 58)': bad_chain.append((code, 'end'))
        if h[-1]['code'] != code or h[-1]['wilaya'] != r['wilaya']: bad_chain.append((code, 'tail-consistency'))
    chk('history chains complete', not bad_chain, str(bad_chain[:8]))
    # 4) لا أسماء فارغة
    chk('names non-empty', all(r['name'].strip() for r in st.values()))
    # 5) تتبع 1985→النهائي: كل رمز 1985 له مصير واحد
    src85 = {c['code']: r['wilaya'] for s in d85['sections'] for c in s['communes']}
    chk('1985 size=1541', len(src85) == 1541)
    # خريطة المصير: من كل رمز 1985 إلى الرمز النهائي عبر السلاسل
    origin = {}
    for code, r in st.items():
        o = r['history'][0]['code']
        if o in origin: fails.append(('1985 origin duplicated', f"{o} → {origin[o]} & {code}"))
        origin[o] = code
    chk('1985→final bijection', set(origin) == set(src85) and len(origin) == 1541)
    # 6) أعداد الولايات مقابل الملحقات الرسمية (الأحدث حكم عند التكرار)
    cnt = defaultdict(int)
    for r in st.values(): cnt[r['wilaya']] += 1
    latest = {}
    for s in d21['sections'] + d26['sections']:
        if s.get('type') == 'wilaya':
            latest[s['wilaya_code']] = len(s['communes'])   # 2026 يمسح 2021
    mism = [(W, cnt.get(W), n) for W, n in sorted(latest.items()) if cnt.get(W) != n]
    chk('per-wilaya counts vs annexes', not mism, str(mism))
    # 7) الولايات التي لم تُساس: عددها = عددها 1985
    touched = {'09','16','35','42'} | {f"{i:02d}" for i in range(49,59)} | \
              {'03','05','07','12','13','14','17','26','28','32'} | {f"{i:02d}" for i in range(59,70)}
    src_cnt = defaultdict(int)
    for W in src85.values(): src_cnt[W] += 1
    mism2 = [(W, src_cnt[W], cnt[W]) for W in sorted(set(src_cnt) - touched) if cnt[W] != src_cnt[W]]
    chk('untouched wilayas invariant', not mism2, str(mism2))
    # 8) GGA: 57 بلدية في 16، منها 24 منقولة بسلاسل تحمل ولاياتها القديمة
    w16 = [c for c, r in st.items() if r['wilaya'] == '16']
    chk('GGA=57', len(w16) == 57, f"n={len(w16)}")
    ch98 = {c['code_1985']: c for c in c98['changes']}
    tr_ok = 0
    for old, ch in ch98.items():
        if ch['action'] == 'transferred_GGA':
            r = st.get(ch['code_1998'])
            if r and r['wilaya'] == '16' and r['history'][0]['code'] == old: tr_ok += 1
    chk('transferred-1998=24 traced', tr_ok == 24, f"n={tr_ok}")
    # 9) سلاسل 2021/2026 للولايات الجديدة
    S21, S26 = 'AIM 12/09/2021 (JO 79)', 'AIM 05/05/2026 (JO 58)'
    sec21 = {s['wilaya_code']: s for s in d21['sections'] if s.get('type') == 'wilaya'}
    sec26 = {s['wilaya_code']: s for s in d26['sections'] if s.get('type') == 'wilaya'}
    bad = []
    for W in ('49','50','51','52','53','54','55','56','57','58'):
        for c in sec21[W]['communes']:
            r = st.get(c['code'])
            stages = [h['stage'] for h in (r['history'] if r else [])]
            if not r or r['wilaya'] != W or S21 not in stages:
                bad.append(c['code'])
    for W in ('59','60','61','62','63','64','65','66','67','68','69'):
        for c in sec26[W]['communes']:
            r = st.get(c['code'])
            if not r or r['wilaya'] != W or r['history'][-1]['stage'] != S26:
                bad.append(c['code'])
    chk('new-wilaya rows (2021+2026)', not bad, str(bad[:10]))
    # 10) مراجعات صفرية
    chk('review_2021=0', len(meta.get('review_2021', [])) == 0)
    chk('review_2026=0', len(meta.get('review_2026', [])) == 0)

    report = {'doc': 'extraction/reference_state_v2.json',
              'metrics': {n: {'ok': True, 'detail': d} for n, d in ok},
              'failures': [{'metric': n, 'detail': d} for n, d in fails],
              'totals': {'communes': len(st), 'wilayas': len(ws),
                         'per_wilaya': {k: cnt[k] for k in sorted(cnt)}}}
    json.dump(report, open('validation/report_phase2.json', 'w'), ensure_ascii=False, indent=1)
    print(f"OK: {len(ok)}  | FAIL: {len(fails)}")
    for n, d in fails: print("  FAIL:", n, d[:200])
    print(json.dumps(report['totals'], ensure_ascii=False)[:400])

if __name__ == '__main__':
    main()
