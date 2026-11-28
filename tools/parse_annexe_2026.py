#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
محلل ملحق قرار 5 ماي 2026 (JO n° 58 du 12 août 2026) — النسختان العربية والفرنسية
v2: Y_TOL=4.5 (صفوف Negrine/Ferkane)، أنماط مثبتة بـ^، نفايات الترويسة دقيقة،
    دمج علامات "بدون تغيير" المنقسمة في العربية.
"""
import json, re, unicodedata
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer, LTTextLine, LAParams

Y_TOL = 4.5
AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

def norm(t):
    t = unicodedata.normalize('NFKC', t)
    t = t.translate(AR_DIGITS)
    return re.sub(r'\s+', ' ', t).strip()

RE_CODE4  = re.compile(r"^\d{4}$")
RE_CODEW  = re.compile(r"^\d{1,2}$")
# صيغتان: "WILAYA : Laghouat" (2026) و "WILAYA D'ADRAR" (2021)
RE_WHEAD  = re.compile(r"^(?:WILAYA\s*[:：]\s*\S)|(?:^WILAYA\s+[DESD]['’]?\w)|(?:^الولاية\s*[:：])")
RE_WCODE  = re.compile(r"^(?:N\s*°\s*DE?\s*CODE\s*[:：])|(?:^رقم\s*(?:الرمز|الولاية)\s*[:：])", re.I)
RE_WCOUNT = re.compile(r"^(?:NOMBRE\s*DE\s*COMMUNES\s*[:：])|(?:^عدد\s*البلديات\s*[:：])", re.I)
RE_LISTW  = re.compile(r"(?:LISTE\s*DES\s*WILAYAS)|(?:قائمة\s*الولايات)")
RE_UNCH   = re.compile(r"(?:sans\s*changement)|(?:بدون\s*تغيير)", re.I)
RE_MARK   = re.compile(r"^(?:من ولاية|ولاية |ولايتي|الولايات|Les wilayas?|Wilaya |De la wilaya)")
HEADER_WORDS = re.compile(r"^(COMMUNES|NUMEROS\s*DE\s*CODE|SIEGES|WILAYAS|البلدية|المقر|رقم البلدية|رقم الولاية|قائمة الولايات|الولايات|تسميات الولايات|أرقام الرموز)$")
PAGE_JUNK = re.compile(r"(Safar)|(صفر)|(هـ)|(JOURNAL OFFICIEL)|(الجريدة الرسمية)|(العدد\s*\d+)|(août)|(أوت)|(غشت)|(ANNEXE)|(Rabie\s+El)|(Rabie\s+Ethani)|(Dhou\s+El)|(Moharram)|(Ramadhan)|(Djoumada)|(Chaâbane)|(Chaoual)|(El\s+Hidja)|(El\s+Kaâda)", re.I)
RE_HIJRI_YEAR = re.compile(r"^1[34]\d\d$")

def page_lines(page):
    lines = []
    for el in page:
        if isinstance(el, LTTextContainer):
            for ln in el:
                if isinstance(ln, LTTextLine):
                    t = norm(ln.get_text())
                    if t:
                        lines.append([ln.x0, ln.y0, ln.x1, t])
    return lines

def cluster_rows(lines):
    rows = []
    for x0, y0, x1, t in sorted(lines, key=lambda l: (-l[1], l[0])):
        for row in rows:
            if abs(row['y'] - y0) <= Y_TOL:
                row['cells'].append([x0, y0, x1, t]); break
        else:
            rows.append({'y': y0, 'cells': [[x0, y0, x1, t]]})
    rows.sort(key=lambda r: -r['y'])
    for r in rows:
        r['cells'].sort(key=lambda c: c[0])
    return rows

def is_header_row(cells):
    return len(cells) >= 2 and all(HEADER_WORDS.fullmatch(c[3]) for c in cells)

def parse(src, lang, out_path, meta, page_lo=8, page_hi=25):
    pages = []
    for page in extract_pages(src, laparams=LAParams(line_margin=0.25)):
        pages.append(cluster_rows(page_lines(page)))
    result = {"meta": meta, "lang": lang, "pages_total": len(pages),
              "wilayas_new": [], "sections": [], "warnings": []}
    mode = None; cur = None; pending_name = None; list_band = None

    def flush():
        nonlocal cur
        if cur and cur.get("communes"):
            result["sections"].append(cur)
        elif cur:
            result["warnings"].append({"type": "empty_section", "wilaya": cur.get("wilaya_name")})
        cur = None

    for pno in range(page_lo, page_hi + 1):
        for row in pages[pno - 1]:
            cells = row['cells']; y = row['y']
            joined = " ".join(c[3] for c in cells)
            if is_header_row(cells):
                if any(c[3] in ("COMMUNES", "البلدية", "تسميات البلديات") for c in cells):
                    mode = 'communes'
                if any("الولايات" in c[3] or "WILAYAS" in c[3] for c in cells):
                    xs = [c[0] for c in cells] + [c[2] for c in cells]
                    list_band = (min(xs) - 30, max(xs) + 30)
                continue
            if RE_LISTW.search(joined):
                mode = 'wilaya_list'; continue
            # في وضع قائمة الولايات: صفّ الخلايا بنطاق عمود القائمة أولاً (الصفحات المختلطة)
            if mode == 'wilaya_list' and list_band:
                cells = [c for c in cells if list_band[0] <= c[0] <= list_band[1]]
                if not cells:
                    continue
                joined = " ".join(c[3] for c in cells)
            if RE_HIJRI_YEAR.fullmatch(joined):
                continue
            if (y > 760 or y < 50) or (PAGE_JUNK.search(joined) and not RE_UNCH.search(joined)):
                continue
            # علامة "بدون تغيير" (قد يكون اسمها في صف سابق منفصل — العربية)
            if RE_UNCH.search(joined):
                flush()
                txt = re.sub(r"\.{3,}", " ... ", joined).strip()
                if pending_name:
                    txt = re.sub(r"\.{3,}", " ... ", pending_name + " : " + joined).strip()
                    pending_name = None
                result["sections"].append({"type": "unchanged", "page": pno, "text": txt})
                continue
            if RE_WHEAD.search(joined):
                flush(); pending_name = None
                name_part = re.split(r"[:：]|(?<=Y)\s+[DESD]['’]", joined, maxsplit=1)
                # WILAYA : X | WILAYA D'X | الولاية : X
                m2 = re.match(r"^WILAYA\s*[:：]\s*(.+)$", joined, re.I)
                if m2: wn = m2.group(1).strip()
                else:
                    m3 = re.match(r"^WILAYA\s+(?:D['’]|DE|DU)\s*(.+)$", joined, re.I)
                    wn = m3.group(1).strip() if m3 else re.sub(RE_WHEAD, '', joined).strip()
                cur = {"type": "wilaya", "page": pno,
                       "wilaya_name": wn,
                       "wilaya_code": None, "commune_count": None, "communes": []}
                continue
            if cur is not None and cur.get("wilaya_code") is None and RE_WCODE.search(joined):
                cur["wilaya_code"] = re.sub(RE_WCODE, '', joined).strip()
                continue
            if cur is not None and cur.get("commune_count") is None and RE_WCOUNT.search(joined):
                m = re.search(r"(\d+)", re.sub(RE_WCOUNT, '', joined))
                cur["commune_count"] = int(m.group(1)) if m else None
                continue
            if mode == 'wilaya_list':
                code_cells = [c for c in cells if RE_CODEW.fullmatch(c[3])]
                name_cells = [c for c in cells if not RE_CODEW.fullmatch(c[3])]
                if len(code_cells) == 1 and name_cells:
                    result["wilayas_new"].append({"code": int(code_cells[0][3]),
                        "name": " ".join(n[3] for n in name_cells).strip(), "page": pno})
                    continue
            code_cells = [c for c in cells if RE_CODE4.fullmatch(c[3])]
            if len(code_cells) == 1 and cur is not None:
                pending_name = None
                text_cells = [c for c in cells if not RE_CODE4.fullmatch(c[3])]
                left  = " ".join(c[3] for c in text_cells if c[0] < 300).strip() or None
                right = " ".join(c[3] for c in text_cells if c[0] >= 300).strip() or None
                name, seat = (left, right) if lang == 'fr' else (right, left)
                cur["communes"].append({"code": code_cells[0][3], "name": name, "seat": seat,
                                        "page": pno, "y": y})
                continue
            # صف نصي بلا رمز: إما اسم علامة دون تغيير منفصل، أو جزء تسمية ملتفة
            if mode == 'communes' and len(cells) <= 2:
                if RE_MARK.search(joined) and not RE_CODE4.search(joined):
                    flush()
                    pending_name = joined
                    continue
                result["warnings"].append({"type": "orphan", "page": pno, "y": y, "text": joined})
    flush()
    # دمج أقسام "(suite)" المتتالية لولاية واحدة
    merged = []
    for s in result["sections"]:
        if s["type"] == "wilaya" and re.search(r"\(suite\)", s.get("wilaya_name") or "", re.I):
            nm = re.sub(r"\s*\(suite\)\s*", "", s.get("wilaya_name") or "", flags=re.I).strip()
            target = None
            for t in reversed(merged):
                if t["type"] == "wilaya" and re.sub(r"\s*\(suite\)\s*", "", t.get("wilaya_name") or "", flags=re.I).strip().lower() == nm.lower():
                    target = t; break
            if target is not None:
                target["communes"].extend(s["communes"])
                if target.get("commune_count") is None: target["commune_count"] = s.get("commune_count")
                continue
        merged.append(s)
    result["sections"] = merged
    # ربط الأجزاء اليتيمة بالصفوف القريبة (تسميات ملتفة)
    for s in result["sections"]:
        if s["type"] != "wilaya": continue
        for w in list(result["warnings"]):
            if w["type"] != "orphan": continue
            for c in s["communes"]:
                if abs(c["y"] - w["y"]) <= 24 and c["page"] == w["page"] and (c["name"] is None or c["seat"] is None):
                    cell_side = None
                    # اتجاه العمود من موقع اليتيمة غير متوفر بعد التنسيق — نربط بالفراغ الموجود
                    if c["name"] is None: c["name"] = w["text"]; cell_side = "name"
                    elif c["seat"] is None: c["seat"] = w["text"]; cell_side = "seat"
                    result["warnings"].remove(w)
                    result["warnings"].append({"type": "attached", "page": w["page"], "to_code": c["code"], "as": cell_side, "text": w["text"]})
                    break
    for s in result["sections"]:
        for c in s.get("communes", []):
            c.pop("y", None)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    n_c = sum(len(s.get("communes", [])) for s in result["sections"] if s["type"] == "wilaya")
    n_u = sum(1 for s in result["sections"] if s["type"] == "unchanged")
    n_w = sum(s.get("commune_count") or 0 for s in result["sections"] if s["type"] == "wilaya")
    print(f"{src}: wilayas_new={len(result['wilayas_new'])} sections={len(result['sections'])} "
          f"communes={n_c} declared_sum={n_w} unchanged={n_u} warnings={len(result['warnings'])}")
    return result

if __name__ == '__main__':
    fr_meta = {
        "document": "Arrêté interministériel du 17 Dhou El Kaâda 1447 correspondant au 5 mai 2026 modifiant et complétant l'arrêté interministériel du 22 juin 1985 fixant le répertoire des collectivités territoriales, institué par les dispositions de l'article 1er du décret n° 85-20 du 2 février 1985",
        "jo": "Journal officiel n° 58 du 12 août 2026, pages 8-25",
        "pdf": "https://www.joradp.dz/FTP/jo-francais/2026/F2026058.pdf",
        "signataires": "Saïd SAYOUD (Intérieur, collectivités locales, transports); Abdelkrim BOUZRED (Finances)"
    }
    ar_meta = {
        "document": "القرار الوزاري المشترك المؤرخ في 17 ذي القعدة عام 1447 الموافق 5 مايو سنة 2026 المعدل والمتمم للقرار الوزاري المشترك المؤرخ في 22 جوان 1985 المحدد لمؤشر الجماعات الإقليمية المنشأ بمقتضى المادة الأولى من المرسوم رقم 85-20 المؤرخ في 2 فبراير 1985",
        "jo": "الجريدة الرسمية عدد 58 المؤرخة في 12 غشت 2026، الصفحات 9-25",
        "pdf": "https://www.joradp.dz/FTP/jo-arabe/2026/A2026058.pdf"
    }
    parse('data/raw/2026/F2026058.pdf', 'fr', 'extraction/annexe_2026_fr.json', fr_meta)
    parse('data/raw/2026/A2026058.pdf', 'ar', 'extraction/annexe_2026_ar.json', ar_meta)
    ar2021_meta = {
        "document": "Arrêté interministériel du 5 Safar 1443 correspondant au 12 septembre 2021 modifiant et complétant l'arrêté interministériel du 22 juin 1985 fixant le répertoire des collectivités territoriales, institué par les dispositions de l'article 1er du décret n° 85-20 du 2 février 1985",
        "jo": "Journal officiel n° 79 du 17 octobre 2021, pages 12-24",
        "pdf": "https://www.joradp.dz/FTP/jo-francais/2021/F2021079.pdf"
    }
    parse('data/raw/2021/F2021079.pdf', 'fr', 'extraction/annexe_2021_fr.json', ar2021_meta, page_lo=12, page_hi=24)
