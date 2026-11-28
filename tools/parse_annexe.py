#!/usr/bin/env python3
# محلل واعٍ بالإحداثيات لملحق قرار 5 ماي 2026 (JO 58/2026)
# يُخرج JSON منظم: أقسام الولايات + صفوف البلديات (رمز، تسمية، مقر)
import sys, json, re
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer, LTTextLine, LAParams

def page_lines(page):
    lines = []
    for el in page:
        if isinstance(el, LTTextContainer):
            for ln in el:
                if isinstance(ln, LTTextLine):
                    t = ln.get_text().strip()
                    if t:
                        lines.append((round(ln.x0,1), round(ln.y0,1), round(ln.x1,1), t))
    return sorted(lines, key=lambda l: (-l[1], l[0]))

def main(src, out_json, start_page=None):
    pages = []
    for i, page in enumerate(extract_pages(src, laparams=LAParams(line_margin=0.25)), 1):
        lines = page_lines(page)
        pages.append(lines)
    n = len(pages)
    # تحديد صفحات الملحق: تحوي "ANNEXE" أو "WILAYA :" أو "COMMUNES"
    annex_pages = []
    for i, lines in enumerate(pages, 1):
        blob = " ".join(l[3] for l in lines)
        if re.search(r"ANNEXE|WILAYA ?[:：]|Nombre de communes|sans changement|LISTE DES WILAYAS|SIEGES", blob, re.I):
            annex_pages.append(i)
    data = {"source": src, "total_pages": n, "annex_pages": annex_pages}
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"{src}: pages={n} annex_pages={annex_pages}")
    # تفريغ أول صفحة ملحق للمعاينة الهيكلية
    if annex_pages:
        p = annex_pages[0]
        for x0, y0, x1, t in pages[p-1][:40]:
            print(f"   p{p} x0={x0:<7} y0={y0:<7} | {t[:70]}")

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
