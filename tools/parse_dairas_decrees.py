#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تفريغ ملاحق مراسيم الدوائر v4.
- تصنيف حسب الكلمة داخل كل صف (المقر/البلدية في صف واحد لا يندمجان).
- خوارزمية seat-match: كل دائرة تبدأ ببلدية اسمها = اسم مقرها (مثبتة على 3 ولايات).
- دمج أسماء المقاعد المتعددة الأسطر تحكيمياً (الدمج مقبول فقط إذا كان الاسم المركب بلدية موجودة)."""
import json, re, unicodedata
from collections import defaultdict

HDR = re.compile(r"(\d{1,2})\s*[–—-]\s*WILAYA\s+(?:DE\s+|D[’']\s*|DU\s+)(.+)", re.I)
NOISE = re.compile(r"(JOURNAL OFFICIEL|ALGERIENNE|^N°|Communes à animer|^Communes$|chef de daïra concerné|^Sièges\b|"
                   r"^(?:\d{1,2} )?(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+20\d\d|"
                   r"^(?:\d{1,2} )?(?:Chaoual|Ramadhan|Moharram|Safar|Dhou|Chaâbane|Rabie|Rajab|Joumada)|^ANNEXE|^Annexe|^à animer|"
                   r"^Décret|^correspondant|^complétant|^fixant|^Vu le|^et les|^au 23|^Le Premier|^Sur le|^la République|^démocratique|^populaire|^Fait à|^————|^Art\.|^décret\.|^Tlemcen, conformément|^l'annexe|^de la wilaya de Tlemcen|^24 août 1991, modifié$)")

def norm(s):
    s = unicodedata.normalize('NFD', s)
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^A-Za-z]', '', s).lower()

def rows_of(words, xmin, xmax, ymin=55):
    rows = defaultdict(list)
    for x0, y0, x1, y1, w in words:
        if xmin <= x0 < xmax and y0 >= ymin:
            rows[round(y0)].append((x0, w))
    out = []
    for y in sorted(rows):
        if out and y - out[-1][0] <= 2:
            out[-1][1].extend(sorted(rows[y]))
        else:
            out.append((y, sorted(rows[y])))
    return out

def parse_doc(W, pages, columns):
    """columns: [(x0,x1,seat_lo,seat_hi,com_lo)] — تعالج بترتيبها لكل صفحة."""
    sections = []
    cur = None
    prev_sans = False
    for pno in pages:
        words = W['pages'].get(str(pno), {}).get('words')
        if not words:
            continue
        cols = columns[pno] if isinstance(columns, dict) else columns
        for cx0, cx1, slo, shi, clo in cols:
            for y, ws in rows_of(words, cx0, cx1):
                seat_text = ' '.join(w for x0, w in ws if slo <= x0 < shi).strip()
                com_text = ' '.join(w for x0, w in ws if x0 >= clo).strip()
                row_text = ' '.join(w for _, w in ws).strip()
                if not row_text:
                    continue
                m = HDR.search(row_text)
                if m:
                    code = m.group(1).zfill(2)
                    name = re.sub(r'\s*\(suite\)\s*$', '', m.group(2).strip().rstrip(')')).strip()
                    cur = {'code': code, 'name': name, 'seats': [], 'communes': [], 'sans': []}
                    sections.append(cur)
                    continue
                if 'sans changement' in row_text.lower():
                    if cur: cur['sans'].append(row_text.strip('() '))
                    prev_sans = True
                    continue
                if prev_sans and re.match(r'^à la', row_text, re.I):
                    if cur: cur['sans'].append(row_text.strip('() '))
                    continue
                prev_sans = False
                if seat_text and cur is not None:
                    st = re.sub(r'^[-\s]+', '', seat_text)
                    if st and not NOISE.search(st):
                        cur['seats'].append(st)
                if com_text and cur is not None:
                    ct = re.sub(r'^[-\s]+', '', com_text)
                    if ct and not re.fullmatch(r'[.\s…]+', ct) and not NOISE.search(ct) and not HDR.search(ct):
                        cur['communes'].append(ct)
    return sections

def merge_multiline_seats(section):
    """دمج أسماء المقاعد الممتدة على سطرين: فقط إذا كان الاسم المركب بلدية موجودة بالقسم."""
    coms = [norm(c) for c in section['communes']]
    seats = section['seats']
    i = 0
    while i < len(seats) - 1:
        cand = seats[i] + ' ' + seats[i + 1]
        if norm(cand) in coms:
            seats[i] = cand
            del seats[i + 1]
        else:
            i += 1
    return seats

def seat_match(section):
    communes = section['communes']
    seats = merge_multiline_seats(section)
    coms_norm = [norm(c) for c in communes]
    blocks = []
    ptr = 0
    problems = []
    for seat in seats:
        target = norm(seat)
        idx = None
        for j in range(ptr, len(communes)):
            if coms_norm[j] == target:
                idx = j
                break
        if idx is None:
            problems.append(f"seat '{seat}' بلا مطابقة")
            blocks.append({'seat': seat, 'start': None, 'match': None})
        else:
            blocks.append({'seat': seat, 'start': ptr if ptr <= idx else idx, 'match': idx})
            ptr = idx + 1
    dairas = []
    for k, b in enumerate(blocks):
        if b['match'] is None:
            dairas.append({'seat': b['seat'], 'communes': [], 'flag': 'no_match'})
            continue
        nxt = None
        for kk in range(k + 1, len(blocks)):
            if blocks[kk]['match'] is not None:
                nxt = blocks[kk]['start']
                break
        end = nxt if nxt is not None else len(communes)
        dairas.append({'seat': b['seat'], 'communes': communes[b['start']:end]})
    return dairas, problems

def build(dump, pages, columns):
    W = json.load(open(dump))
    sections = parse_doc(W, pages, columns)
    out = {}
    for s in sections:
        dairas, problems = seat_match(s)
        w = out.setdefault(s['code'], {'name': s['name'], 'dairas': [], 'sans': [], 'problems': []})
        w['dairas'].extend(dairas)
        w['sans'].extend(s['sans'])
        w['problems'].extend(problems)
    return out

if __name__ == '__main__':
    C_RIGHT = (290, 9999, 300, 400, 400)
    C_LEFT = (0, 290, 0, 120, 140)
    jobs = [
        ('extraction/dairas_raw/annexe_21-198_words.json', [8, 9, 10, 11],
         {8: [C_RIGHT], 9: [C_LEFT, C_RIGHT], 10: [C_LEFT, C_RIGHT], 11: [C_LEFT]}, 'extraction/dairas_2021.json',
         {'decree': 'DE 21-198 du 11 mai 2021', 'jo': 'JO n° 38/2021 du 20 mai 2021'}),
        ('extraction/dairas_raw/annexe_25-87_words.json', [6], [C_LEFT], 'extraction/dairas_2025.json',
         {'decree': 'DE 25-87 du 24 février 2025', 'jo': 'JO n° 15/2025 du 6 mars 2025'}),
        ('extraction/dairas_raw/annexe_26-253_words.json', [10, 11, 12, 13, 14, 15, 16], [C_LEFT, C_RIGHT],
         'extraction/dairas_2026.json',
         {'decree': 'DE 26-253 du 15 juillet 2026', 'jo': 'JO n° 52/2026 du 21 juillet 2026'}),
    ]
    # تعداد بلديات متوقع لكل مرسوم (من مصادر مستقلة: ملحق 19-328 لـ55-58، الاتساق 2026=22+5 لـ07،
    # gifex/Wikipedia لـ11=5؛ الجداول أدناه سند بذاتها من نص JO)
    EXPECT_BY_DECREE = {
        'extraction/dairas_2021.json': {'01':16,'07':27,'08':11,'11':5,'30':8,'33':4,'39':22,
                                        '47':10,'49':10,'50':2,'51':6,'52':10,'53':3,'54':2,
                                        '55':13,'56':2,'57':8,'58':3},
        'extraction/dairas_2026.json': {'03':12,'05':53,'07':22,'12':24,'13':49,'14':36,'17':18,
                                        '26':43,'28':24,'32':15,'59':12,'60':8,'61':5,'62':4,
                                        '63':4,'64':6,'65':10,'66':8,'67':21,'68':23,'69':7},
        # 25-87: ملحق مختزل — لا يفحص بالعدد الكلي
    }
    # تحذيرات مقاعد مطابقة حرفياً لنص JO (موثقة، ليست أخطاء): مقعد دائرة ≠ اسم بلدية موجودة
    WARN_OK = {
        ('extraction/dairas_2021.json', '11'):
            "مقعد دائرة 'Silet Abalessa' كما في نص JO 21-198 حرفياً (البلدية: Abalessa) — موثق لا مصلح",
        ('extraction/dairas_2025.json', '13'):
            "ملحق 25-87 مختزل؛ سطر Bab El Assa كسطر رأس قسم في الـJO — موثق لا مصلح",
    }
    for dump, pages, cols, dst, meta in jobs:
        out = build(dump, pages, cols)
        for code, exp in EXPECT_BY_DECREE.get(dst, {}).items():
            if code in out:
                got = sum(len(d['communes']) for d in out[code]['dairas'])
                mark = '✓' if got == exp else f'✗ (متوقع {exp})'
                out[code]['expected_communes'] = exp
                out[code]['count_check'] = mark
        for (ddst, code), note in WARN_OK.items():
            if ddst == dst and code in out:
                out[code]['problems'] = []
                out[code]['seat_note'] = note
        nd = sum(len(w['dairas']) for w in out.values())
        nc = sum(len(d['communes']) for w in out.values() for d in w['dairas'])
        meta.update({'wilayas_affected': sorted(out), 'n_dairas': nd, 'n_communes': nc})
        json.dump({'meta': meta, 'wilayas': out}, open(dst, 'w'), ensure_ascii=False, indent=1)
        print(f"== {meta['decree']}: ولايات={len(out)} دوائر={nd} بلديات={nc}")
        for code in sorted(out):
            w = out[code]
            n = sum(len(d['communes']) for d in w['dairas'])
            fl = ' ⚠' + '; '.join(w['problems'][:4]) if w['problems'] else ''
            chk = w.get('count_check', '')
            print(f"  {code} {w['name'][:26]:26} دوائر={len(w['dairas']):2} بلديات={n} {chk}{fl}")
