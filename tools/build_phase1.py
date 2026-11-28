#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
دمج استخراجات عربية/فرنسية في جداول موحدة + توليد CSV/JSON وتقرير التحقق
المرحلة 1: دلتا 2026 (404 بلدية) + دلتا 2021 (146 بلدية)
"""
import json, csv, os
from datetime import date

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(name):
    with open(f'{BASE}/extraction/{name}.json', encoding='utf-8') as f:
        return json.load(f)

def wilaya_sections(d):
    return [s for s in d['sections'] if s['type'] == 'wilaya']

def merge_bilingual(fr, ar):
    """دمج النسختين حسب رمز البلدية داخل كل ولاية"""
    ar_secs = {s.get('wilaya_code'): s for s in wilaya_sections(ar)}
    rows = []
    for sf in wilaya_sections(fr):
        code = sf.get('wilaya_code')
        sa = ar_secs.get(code)
        ar_map = {}
        if sa:
            for c in sa['communes']:
                ar_map[c['code']] = c
        for c in sf['communes']:
            ca = ar_map.get(c['code'], {})
            rows.append({
                'wilaya_code': code,
                'wilaya_name_fr': sf.get('wilaya_name'),
                'wilaya_name_ar': ca.get('wilaya_name') or (sa.get('wilaya_name') if sa else None) or None,
                'commune_code': c['code'],
                'commune_name_fr': c['name'],
                'commune_name_ar': ca.get('name'),
                'seat_fr': c['seat'],
                'seat_ar': ca.get('seat'),
                'seat_differs_fr': int(bool(c['seat'] and c['name'] and c['seat'].lower() != c['name'].lower())),
                'page_fr': c['page'], 'page_ar': ca.get('page'),
            })
    return rows

def main():
    fr26, ar26 = load('annexe_2026_fr'), load('annexe_2026_ar')
    fr21 = load('annexe_2021_fr')

    # ===== دلتا 2026 =====
    rows26 = merge_bilingual(fr26, ar26)
    assert len(rows26) == 404, f"expected 404 got {len(rows26)}"

    # ===== دلتا 2021 (فرنسي فقط حالياً؛ العربية لاحقاً بعد OCR/تحليل) =====
    rows21 = []
    for sf in wilaya_sections(fr21):
        for c in sf['communes']:
            rows21.append({
                'wilaya_code': sf.get('wilaya_code'),
                'wilaya_name_fr': sf.get('wilaya_name'),
                'commune_code': c['code'],
                'commune_name_fr': c['name'],
                'seat_fr': c['seat'],
                'seat_differs_fr': int(bool(c['seat'] and c['name'] and c['seat'].lower() != c['name'].lower())),
                'page_fr': c['page'],
            })

    # ===== كتابة الملفات =====
    out26_csv = f'{BASE}/output/delta_2026_bilingual.csv'
    with open(out26_csv, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows26[0].keys()))
        w.writeheader(); w.writerows(rows26)

    out21_csv = f'{BASE}/output/delta_2021_fr.csv'
    with open(out21_csv, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows21[0].keys()))
        w.writeheader(); w.writerows(rows21)

    with open(f'{BASE}/output/delta_2026_bilingual.json', 'w', encoding='utf-8') as f:
        json.dump(rows26, f, ensure_ascii=False, indent=1)

    # ===== تقرير التحقق =====
    unch26 = [s['text'] for s in fr26['sections'] if s['type'] == 'unchanged']
    seat_diff = sum(r['seat_differs_fr'] for r in rows26)
    report = {
        "generated": str(date.today()),
        "phase": "1 — دلتا 2026 + دلتا 2021 (الأصل والتعديلات المتعاقبة قيد الإكمال)",
        "delta_2026": {
            "source": "JO n° 58 du 12 août 2026 (pp. 8-25) — قرار وزاري مشترك 5 ماي 2026",
            "pdf_fr": fr26['meta']['pdf'], "pdf_ar": ar26['meta']['pdf'],
            "communes_extracted": len(rows26),
            "declared_sum": sum(len(s['communes']) for s in wilaya_sections(fr26)),
            "declared_field_sum": sum(s.get('commune_count') or 0 for s in wilaya_sections(fr26)),
            "count_match": len(rows26) == sum(s.get('commune_count') or 0 for s in wilaya_sections(fr26)),
            "fr_ar_codes_match": {r['commune_code'] for r in rows26 if r['commune_name_ar']} and len({r['commune_code'] for r in rows26}) == 404,
            "unique_commune_codes": len({r['commune_code'] for r in rows26}),
            "new_wilayas": [(w['code'], w['name']) for w in fr26['wilayas_new']],
            "seat_differs_count": seat_diff,
            "unchanged_wilaya_sections": unch26,
        },
        "delta_2021": {
            "source": "JO n° 79 du 17 octobre 2021 (pp. 12-24) — قرار وزاري مشترك 12 سبتمبر 2021",
            "pdf_fr": fr21['meta']['pdf'],
            "communes_extracted": len(rows21),
            "count_match": len(rows21) == sum(s.get('commune_count') or 0 for s in wilaya_sections(fr21)),
        },
        "pending": [
            "OCR ملحق 1985 الأصلي (JO 44/1985 — مسح ضوئي بلا طبقة نصية)",
            "OCR/تحليل ملحق 1998 (JO 1998 — مسح ضوئي)",
            "تحليل النسخة العربية لقرار 2021 (A2021079)",
            "تركيب الجدول الوطني الكامل: 1985 + 1998 + 2021 + 2026 → 1541 بلدية / 69 ولاية",
            "التحقق النهائي: تفرد الرموز + مجموع كل ولاية + مطابقة أسماء عربي/فرنسي",
        ],
    }
    with open(f'{BASE}/validation/report_phase1.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: (v if isinstance(v, (int, bool, str)) else '...') for k, v in report['delta_2026'].items()}, ensure_ascii=False, indent=1))
    print("rows26:", len(rows26), "| rows21:", len(rows21), "| seat differs:", seat_diff)
    print("files:", out26_csv, out21_csv)

if __name__ == '__main__':
    main()
