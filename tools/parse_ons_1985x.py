#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""استخراج جداول Tab.52.x من ONS «Armature urbaine RGPH 2008» (رسمي، تدقيق متقاطع).
النمط: سطر = <رمز جغرافي 3-4 أرقام> <اسم البلدية> — الرمز: رقم الولاية + رقم البلدية.
الناتج: extraction/crossref_ons_fr.json {code4: {name, wilaya, seq}}
"""
import re, json
from pdfminer.high_level import extract_text
PDF = 'data/raw/ons_armature_urbaine_2008.pdf'
# نطاق الصفحات: نغطي 140..190 (جداول 52.1..52.48)
ROW = re.compile(r"^(?:\*|-)?\s*(\d{3,4})\s{1,}([A-ZÀ-Þ'’\-\. ]{4,})$")
SKIP = re.compile(r"(TOTAL|AGGLOM|WILAYA|POP\b|CLASSIFI|CODE|GÉO|TAB\.|N°)", re.I)
def main():
    out = {}
    conflicts = []
    for p in range(140, 192):
        try:
            t = extract_text(PDF, page_numbers=[p-1])
        except Exception:
            continue
        for raw in t.split('\n'):
            l = ' '.join(raw.split()).strip()
            m = ROW.match(l)
            if not m: continue
            code, name = m.group(1), m.group(2).strip(" .-")
            if SKIP.search(name): continue
            if len(code) == 3:
                W, seq = code[:1], code[1:]
            else:
                W, seq = code[:2], code[2:]
            if not (1 <= int(seq) <= 67): continue
            if not (1 <= int(W) <= 48): continue
            code4 = f"{int(W):02d}{int(seq):02d}"
            nm = re.sub(r"\s+", " ", name.title())
            nm = re.sub(r"’", "'", nm)
            if code4 in out and out[code4]['name'] != nm:
                conflicts.append({'code': code4, 'a': out[code4]['name'], 'b': nm, 'page': p+1})
            else:
                out[code4] = {'name': nm, 'wilaya': f"{int(W):02d}", 'seq': int(seq), 'ons_page': p+1}
    json.dump({'meta': {'source': 'ONS Armature urbaine RGPH 2008 (web.archive.org de www.ons.dz/IMG/pdf/armature_urbaine_2008.pdf)',
                        'nature': 'مصدر إحصائي رسمي — تدقيق متقاطع فقط، ليس مصدراً قانونياً'},
               'communes': dict(sorted(out.items())), 'internal_conflicts': conflicts},
              open('extraction/crossref_ons_fr.json', 'w'), ensure_ascii=False, indent=1)
    print(f"ONS communes: {len(out)} | conflicts: {len(conflicts)}")
    # مقارنة مع مستخرجنا
    ours = json.load(open('extraction/annexe_1985_fr.json'))
    mine = {c['code']: c for s in ours['sections'] for c in s['communes']}
    missing = sorted(set(mine) - set(out))
    extra = sorted(set(out) - set(mine))
    print(f"في مستخرجنا وليست في ONS: {len(missing)} {missing[:15]}")
    print(f"في ONS وليست في مستخرجنا: {len(extra)} {extra[:15]}")
    diffs = []
    for c in sorted(set(mine) & set(out)):
        a, b = mine[c]['name'], out[c]['name']
        if a.upper() != b.upper():
            diffs.append({'code': c, 'ours': a, 'ons': b})
    print(f"اختلافات الاسم: {len(diffs)}")
    for d in diffs[:40]: print("  ", d)
if __name__ == '__main__':
    main()
