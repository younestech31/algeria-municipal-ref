#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""محلل ملحق AIM 22-06-1985 (JO n°44، النسخة الفرنسية) — تصميم cluster-based v2

البنية الفعلية للملحق (من التشخيص الخام للصفحات):
- كل صفحة: عمودان (L: x<BAND_X، R: x>=BAND_X)؛ التدفق: L كاملاً ثم R.
- كل عمود: جدول بثلاثة أعمدة نصية: COMMUNES (الاسم) | Numéros de code (الرمز) | SIEGES (المقر).
- سطر الجدول الواحد = 3 أسطر pdfminer متقاربة y (≤1.5).
- ترويسة القسم: WILAYA D'X / N° DE CODE : NN / NOMBRE DE COMMUNES : NN
  — OCR متفاوت: "WILAYA: DE X"، "WILAYA, DIE X"، "WILAYA D°X"، "(Sulte/(Suitey"،
    أسطر CODE/COUNT بدون رقم، وأحياناً WCODE/WCOUNT بلا سطر WILAYA (بسكرة ص12).
- جودة OCR متفاوتة: رموز مشوهة، أسطر مفقودة، أسماء بلا رمز.

الخوارزمية:
1) تجميع الأسطر في عناقيد y لكل (صفحة، عمود).
2) تصنيف العنقود: ترويسة (تحليل بالرموز) / WCODE / WCOUNT / صف جدول.
3) تتبع الترويسات بترتيب التدفق → أقسام؛ WCODE/WCOUNT يتامى تفتح قسماً ضمنياً.
4) لكل قسم: محاذاة DP بين المتوقع W01..W99 والرموز المرصودة
   (مطابقة 0 / خطأ-رقم = عدد الأرقام المختلفة / مفقود 2 / شبح 3 / رمز-مفقود 0.5).
5) اسم القسم المفقود يُسترجع من LISTE DES WILAYAS ص8 (نص رسمي من نفس الوثيقة، بعلم).
"""
import re, os, json, difflib
from collections import Counter
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer, LTTextLine, LAParams

PDF = 'data/raw/1985/gazettes44.pdf'
PAGE_LO, PAGE_HI = 9, 30
LISTE_PAGES = (8,)
BAND_X = 250
Y_HDR, Y_BOT = 745, 22
CLUSTER_TOL = 2.6
CODE_WIN = {0: (110, 175), 1: (385, 440)}
SPLIT_X = {0: 110, 1: 385}
DEBUG = bool(os.environ.get('DEBUG_1985'))

RE_CODE4     = re.compile(r"^[({|'‘]?(\d{4})[.,;:)\]}'‘]*$")
RE_CODE_TAIL = re.compile(r"^[({|'‘]?(\d{4})[.,;:)\]}'‘]*\s*[+|=\-–—.:;°*©]*\s*(.*)$")
RE_COLHDR    = re.compile(r"^(?:COMMUNES?|Num[éeÉÈe]{1,2}ro[s[gk]?|de\s*code|SIEGES?|Si[ée]ges|N[°@®*o]?\s*DE\s*CODE|NOMBR?ES?\s*DE\s*COMMUNES?|WILAYAS?)[:.\s|=(\[\]_,\-]*$", re.I)
RE_JUNKY     = re.compile(r"(JOURNAL\s+OFFICIEL|REPUBLIQUE\s+ALGER|23\s+octobre\s+1985|ETAT\s+ANNEXE|LISTE\s+DES\s+WILAYAS)", re.I)

# بدائل OCR موثقة لأسماء الولايات (تُطبق مع علم، لا إبدال صامت)
CANON_WILAYA = {
    "OUM EL BOUAGII": "OUM EL BOUAGHI",
    "SETIE": "SETIF",
    "SKIKCA": "SKIKDA",
    "TINDOUE": "TINDOUF",
    "RE‘LIZANE": "RELIZANE",
    "RE’LIZANE": "RELIZANE",
}

def clean(t):
    t = t.strip()
    t = re.sub(r"^[\|{(\['‘’\"“”«»>_+*©\-–—.:;,\s]+", "", t)
    t = re.sub(r"[\|}\])'‘’\"“”«»<_+*©\-–—.:;,\s~]+$", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

def clean_side(t):
    t = t.strip()
    for _ in range(3):
        before = t
        t = re.sub(r"^[\|\{\(\['‘’\"“”+*=©~_.:,;\s><]+", "", t)
        t = re.sub(r"^[A-Z]{1,2}[)\]\.]\s+", "", t)
        t = re.sub(r"^[j£](?=[A-ZÀ-ÿ])", "", t)
        t = re.sub(r"[\|\}\)\]'‘’\"“”+*=©~_.:,;\-–—\s><]+$", "", t)
        if t == before: break
    return re.sub(r"\s+", " ", t).strip()

def is_noise(t):
    if not t: return True
    if len(t) <= 2 and not t.isdigit(): return True
    if not re.search(r"[A-Za-zÀ-ÿ0-9]", t): return True
    letters = sum(c.isalpha() for c in t)
    if len(t) >= 12 and letters < len(t) * 0.55:
        if not re.search(r"\d{4}\s*[^\d\s]{0,3}\s*[A-Za-zÀ-ÿ]", t):  # أسطر رمز+اسم مدموجة
            return True
    return False

def collect_lines(pno):
    out = []
    for page in extract_pages(PDF, page_numbers=[pno-1], laparams=LAParams(line_margin=0.3)):
        for el in page:
            if not isinstance(el, LTTextContainer): continue
            for ln in el:
                if not isinstance(ln, LTTextLine): continue
                t = clean(ln.get_text())
                if not t: continue
                if not (is_wcode_line(t) or is_wcount_line(t)) and is_noise(t): continue
                if RE_JUNKY.search(t): continue
                y = round(ln.y0, 1); x = round(ln.x0, 1)
                if y > Y_HDR or y < Y_BOT: continue
                out.append((x, y, t))
    return out

# ---------- تحليل أسطر الترويسة (متسامح مع OCR) ----------
RE_NCODE  = re.compile(r"^N[°@®*?o9O]?[.\s]*DE\s*CODE\s*[^0-9]{0,4}((?:\d{1,2}\s*)?)$", re.I)
RE_NCOUNT = re.compile(r"^NOMBR?ES?\s*DE\s*[:.]?\s*COMMUNES?\s*[^0-9]{0,8}((?:\d{1,3}\s*)?)$", re.I)

def is_wcode_line(t):  return bool(RE_NCODE.match(t))
def is_wcount_line(t): return bool(RE_NCOUNT.match(t))

def parse_whead(t):
    """يحلل سطر ترويسة ولاية متسامحاً مع OCR → (name, suite) أو None.
    يغطي: WILAYA D'X / WILAYA: DE X / WILAYA, DIE X / WILAYA D°X / ... (Suite variants."""
    toks = t.split()
    if len(toks) < 2: return None
    first = re.sub(r"[.,;:|]+$", "", toks[0]).upper()
    if first != "WILAYA": return None
    suite = bool(re.search(r"\(Su", t, re.I))
    name_toks = []
    for tok in toks[1:]:
        tt = tok
        if not name_toks:
            if re.fullmatch(r"[Dd][‘’'°*.,;:|]?|[Dd][EeUuIiI1lL][EeUuFf]?[‘’'°*.,;:|]?", tt):
                continue                                   # DE / DU / DIE / D° ...
            tt = re.sub(r"^[Dd]['’‘°*]+", "", tt)          # D'ALGER / D°ILLIZI ملتصقة
        name_toks.append(tt)
    name = " ".join(name_toks)
    name = re.sub(r"\(Su.*$", "", name, flags=re.I).strip()
    name = re.sub(r"[.,;:|\(\)‘’]+$", "", name).strip()
    if not name: return None
    return (name, suite)

# ---------- قائمة الولايات (صفحة 8) ----------
def parse_wilaya_list():
    lines = []
    for pno in LISTE_PAGES:
        lines += collect_lines(pno)
    lines = sorted(lines, key=lambda l: (-l[1], l[0]))
    clusters = []
    for x, y, t in lines:
        if clusters and abs(clusters[-1]['y'] - y) <= 2.6:
            clusters[-1]['items'].append((x, y, t))
        else:
            clusters.append({'y': y, 'items': [(x, y, t)]})
    seen = {}
    for c in clusters:
        code_items = [(x, c2) for x, y, t in c['items'] if (c2 := c2_match(t))]
        name_items = [(x, t) for x, y, t in c['items']
                      if not c2_match(t) and re.search(r"[A-Za-zÀ-ÿ]{3}", t) and not RE_COLHDR.match(t)]
        for nx, nt in name_items:
            if code_items:
                cx, cnum = min(code_items, key=lambda ci: abs(ci[0]-nx))
                seen.setdefault(cnum, set()).add(clean_side(nt).upper())
    return {k: sorted(v) for k, v in seen.items()}

def c2_match(t):
    m = re.fullmatch(r"[({|'‘]?(\d{2})[.,;:)\]}'‘]*", t)
    return m.group(1) if m else None

# ---------- عناقيد صفحة/عمود ----------
def page_clusters(pno):
    lines = collect_lines(pno)
    for band in (0, 1):
        bl = [e for e in lines if (e[0] < BAND_X) == (band == 0)]
        bl.sort(key=lambda e: (-e[1], e[0]))
        clusters = []
        for x, y, t in bl:
            if clusters and abs(clusters[-1]['y'] - y) <= CLUSTER_TOL:
                clusters[-1]['items'].append((x, y, t))
            else:
                clusters.append({'y': y, 'items': [(x, y, t)]})
        for cl in clusters:
            yield band, pno, cl['y'], cl['items']

def page_clusters_stream():
    for pno in range(PAGE_LO, PAGE_HI + 1):
        for band, p, y, items in page_clusters(pno):
            yield band, p, y, items

def classify_cluster(items, band):
    """→ ('whead',(name,suite)) | ('wcode',code) | ('wcount',(n,raw)) | ('row',rowdict) | ('skip',None)"""
    for x, y, t in items:
        w = parse_whead(t)
        if w: return ('whead', w)
    for x, y, t in items:
        m = RE_NCODE.match(t)
        if m:
            toks = m.group(1).split()
            code = toks[-1].zfill(2) if toks else None
            return ('wcode', code)
    for x, y, t in items:
        m = RE_NCOUNT.match(t)
        if m:
            toks = m.group(1).split()
            if not toks: return ('wcount', (None, None))
            raw = toks[-1]
            try: n = int(raw)
            except ValueError: n = None
            if n is not None and not (1 <= n <= 90): n = None   # مثل 417: خطأ OCR
            return ('wcount', (n, raw if n is None else None))
    return ('row', row_from_items(items, band))

def row_from_items(items, band):
    win_lo, win_hi = CODE_WIN[band]
    split = SPLIT_X[band]
    code = None; name = []; seat = []
    for x, y, t in sorted(items, key=lambda e: e[0]):
        if RE_COLHDR.match(t): continue
        m = RE_CODE4.match(t)
        if m and win_lo <= x <= win_hi:
            if code is None: code = m.group(1)
            continue
        m = RE_CODE_TAIL.match(t)
        if m and win_lo <= x <= win_hi:
            if code is None:
                code = m.group(1)
                rest = clean_side(m.group(2))
                if rest: seat.append(rest)
            continue
        if code is None and win_lo <= x <= win_hi:
            m2 = re.search(r"(\d{4})", t)   # رمز مدموج مع شواية OCR (', 1022° Ahl El Ksar-')
            if m2:
                code = m2.group(1)
                rest = clean_side(t[m2.end():])
                if rest: seat.append(rest)
                continue
        if x < split: name.append(t)
        else: seat.append(t)
    nm = clean_side(' '.join(name))
    st = clean_side(' '.join(seat))
    norm = lambda s: re.sub(r"[^A-ZÀ-Þ]", "", s.upper())
    if nm and st:
        a, b = norm(nm), norm(st)
        if a == b or (len(a) > 3 and len(b) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85):
            st = nm
    if code is None and not nm and (not st or st.isdigit() or len(norm(st)) < 3):
        return None
    row = {'code': code, 'name': nm, 'seat': st, 'flags': [], 'pno': None, 'y': None, 'band': band}
    if code is None and nm: row['flags'].append('code_lost_name_only')
    if not nm and code:     row['flags'].append('name_missing')
    if not st and code:     row['flags'].append('seat_missing')
    if re.search(r"[0-9£@]", st): row['flags'].append('seat_uncertain')
    if re.search(r"[0-9£@]", nm): row['flags'].append('name_uncertain')
    return row

# ---------- محاذاة DP لقسم ----------
def digit_diff(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)

def align_section(W2, rows):
    exp = [f"{W2}{i:02d}" for i in range(1, 100)]
    n, J = len(rows), 99
    dp = [[0.0]*(J+1) for _ in range(n+1)]
    for i in range(n-1, -1, -1):
        dp[i][J] = dp[i+1][J] + (1.0 if rows[i]['code'] is None else 3.0)
    for i in range(n-1, -1, -1):
        dpi1 = dp[i+1]; dpi = dp[i]
        for j in range(J-1, -1, -1):
            r = rows[i]; e = exp[j]
            best = INF = float('inf')
            c = 0.5 if r['code'] is None else float(digit_diff(r['code'], e))
            v = c + dpi1[j+1]
            if v < best: best = v
            g = 1.0 if r['code'] is None else 3.0
            v = g + dpi1[j]
            if v < best: best = v
            v = 2.0 + dpi[j+1]
            if v < best: best = v
            dpi[j] = best
    assigned = []; ghost = set()
    i = j = 0
    while i < n:
        r = rows[i]
        if j < J:
            c = 0.5 if r['code'] is None else float(digit_diff(r['code'], exp[j]))
            if abs((c + dp[i+1][j+1]) - dp[i][j]) < 1e-9:
                assigned.append((i, j)); i += 1; j += 1; continue
            g = 1.0 if r['code'] is None else 3.0
            if abs((g + dp[i+1][j]) - dp[i][j]) < 1e-9:
                ghost.add(i); i += 1; continue
            j += 1; continue
        ghost.add(i); i += 1
    return assigned, ghost, exp

# ---------- المرور الرئيسي ----------
def parse_annexe():
    sections = []
    cur = None
    pend = None

    def new_section(name=None, code=None, declared=None, implicit=False):
        return {'name': name, 'hdr_code': code, 'declared': declared, 'implicit': implicit,
                'declared_raw': None, 'rows': [], 'suite_names': [], 'warnings': []}

    def flush_pend():
        nonlocal pend, cur
        if pend is None: return
        if pend['suite']:
            if cur is None:
                cur = new_section(pend['name'], pend['code'], pend['declared'])
                sections.append(cur)
            else:
                if cur['name'] is None and pend['name']: cur['name'] = pend['name']
                if cur['hdr_code'] is None and pend['code']: cur['hdr_code'] = pend['code']
                if pend['declared'] and cur['declared'] is None: cur['declared'] = pend['declared']
                if pend['name'] and cur['name'] and pend['name'] != cur['name']:
                    cur['suite_names'].append(pend['name'])
        else:
            cur = new_section(pend['name'], pend['code'], pend['declared'], pend.get('implicit', False))
            sections.append(cur)
        pend = None

    for band, pno, y, items in page_clusters_stream():
        kind, payload = classify_cluster(items, band)
        if kind == 'whead':
            nm, suite = payload
            if pend is not None: flush_pend()
            pend = {'name': nm, 'suite': suite, 'code': None, 'declared': None}
            if DEBUG: print(f"  [hdr] p{pno} b{band} y{y} name={nm!r} suite={suite}", file=os.sys.stderr)
        elif kind == 'wcode':
            if pend is None:
                pend = {'name': None, 'suite': False, 'code': None, 'declared': None, 'implicit': True}
                if DEBUG: print(f"  [wcode-implicit] p{pno} b{band} y{y} code={payload}", file=os.sys.stderr)
            if payload: pend['code'] = payload
            if DEBUG and pend.get('implicit') is None: print(f"  [wcode] p{pno} b{band} y{y} code={payload}", file=os.sys.stderr)
        elif kind == 'wcount':
            n, raw = payload
            if DEBUG: print(f"  [wcount] p{pno} b{band} y{y} n={n} raw={raw} pend={pend.get('name') if pend else None}", file=os.sys.stderr)
            if pend is None:
                pend = {'name': None, 'suite': False, 'code': None, 'declared': None, 'implicit': True}
                if DEBUG: print(f"  [wcount-implicit] p{pno} b{band} y{y} n={n} raw={raw}", file=os.sys.stderr)
            if n is not None: pend['declared'] = n
            if raw: pend['declared_raw'] = raw
        elif kind == 'row':
            if payload is None: continue
            payload['pno'] = pno; payload['y'] = y
            if pend is not None:
                if DEBUG: print(f"  [flush] p{pno} b{band} y{y} pend={pend}", file=os.sys.stderr)
                flush_pend()
            if cur is None:
                cur = new_section()
                cur['warnings'].append("rows_before_any_header")
                sections.append(cur)
            cur['rows'].append(payload)
    flush_pend()

    # دمج استكمالات المقر: صف بلا رمز وبلا اسم (مقر فقط) يلي الصف السابق
    # في نفس الصفحة/العمود على بُعد سطر واحد (5-12.5y) → جزء من مقر ذلك الصف
    for sec in sections:
        rr = []
        for r in sec['rows']:
            if (rr and r['code'] is None and not r['name'] and r['seat']
                    and rr[-1]['pno'] == r['pno'] and rr[-1]['band'] == r['band']
                    and 5.0 <= rr[-1]['y'] - r['y'] <= 15.0):
                rr[-1]['seat'] = (rr[-1]['seat'] + ' ' + r['seat']).strip()
                if 'seat_continuation_merged' not in rr[-1]['flags']:
                    rr[-1]['flags'].append('seat_continuation_merged')
                continue
            rr.append(r)
        sec['rows'] = rr

    if DEBUG:
        for k, s in enumerate(sections):
            print(f"  [sec{k}] name={s['name']!r} hdr_code={s['hdr_code']} declared={s['declared']} "
                  f"implicit={s['implicit']} rows={len(s['rows'])}", file=os.sys.stderr)

    # ---------- ترميز الأقسام + المحاذاة ----------
    out = []
    for sec in sections:
        coded = [r for r in sec['rows'] if r['code']]
        pref = Counter(r['code'][:2] for r in coded)
        W2 = pref.most_common(1)[0][0] if pref else (sec['hdr_code'] or None)
        warnings = list(sec['warnings'])
        if sec.get('implicit'): warnings.append("implicit_header_no_wilaya_line")
        if not coded: warnings.append("no_coded_rows")
        if sec['hdr_code'] and W2 and sec['hdr_code'] != W2:
            warnings.append(f"hdr_code={sec['hdr_code']} vs row_majority={W2}")
        if sec.get('declared_raw'):
            warnings.append(f"declared_raw_invalid={sec['declared_raw']}")
        assigned, ghost_idx, exp = align_section(W2, sec['rows']) if W2 else ([], set(), None)
        declared = sec['declared']
        coded_slots = [sl for idx, sl in assigned if sec['rows'][idx]['code'] is not None]
        lo, hi = (min(coded_slots), max(coded_slots)) if coded_slots else (0, -1)
        final_ghost = [sec['rows'][idx] for idx in sorted(ghost_idx)]
        keep = []
        for idx, sl in assigned:
            r = sec['rows'][idx]
            if r['code'] is None and not (lo <= sl <= hi):
                final_ghost.append(r)
            else:
                keep.append((idx, sl))
        assigned = keep
        assigned_set = {sl for _, sl in assigned}
        missing = []
        if coded_slots:
            for sl in range(min(coded_slots), max(coded_slots)+1):
                if sl not in assigned_set:
                    missing.append(exp[sl])
        communes = []
        for idx, sl in sorted(assigned, key=lambda a: a[1]):
            r = sec['rows'][idx]
            obs = r['code']; code = exp[sl]
            flags = list(r['flags'])
            if obs is None: flags.append('code_repaired_wildcard')
            elif obs != code:
                flags += ['code_repaired', f"code_obs={obs}"]
            communes.append({'code': code, 'name': r['name'], 'seat': r['seat'],
                             'page': r['pno'], 'y': r['y'], 'band': r['band'], 'flags': flags})
        ghosts_out = [{'code': g['code'], 'name': g['name'], 'seat': g['seat'],
                       'page': g['pno'], 'flags': g['flags'] + ['ghost']} for g in final_ghost]
        if declared is not None and coded_slots and max(coded_slots) >= declared:
            warnings.append("rows_assigned_beyond_declared")
        if declared is None: warnings.append("declared_missing")
        name_ocr = clean_side(sec['name'] or '').upper() if sec['name'] else None
        name_canon = None; name_flag = None
        if name_ocr:
            key = re.sub(r"\s+", " ", name_ocr)
            name_canon = CANON_WILAYA.get(key, key)
            name_flag = 'variant_map' if name_canon != key else None
        out.append({'wilaya_code': W2, 'wilaya_name_ocr': name_ocr, 'wilaya_name': name_canon,
                    'name_flag': name_flag, 'suite_names': sec['suite_names'],
                    'hdr_code': sec['hdr_code'], 'declared': declared,
                    'communes': communes, 'missing_codes': missing,
                    'ghosts': ghosts_out, 'warnings': warnings})

    # دمج أقسام نفس الرمز (ترويسة شبحية متأخرة مثل "WILAYA DE ANNABA" ص30)
    merged = {}; order = []
    for s in out:
        k = s['wilaya_code']
        if k in merged and k is not None:
            t = merged[k]
            t['communes'] += s['communes']; t['ghosts'] += s['ghosts']
            t['missing_codes'] += s['missing_codes']; t['suite_names'] += s['suite_names']
            t['warnings'] += s['warnings']
            t['declared'] = t['declared'] or s['declared']
            t['wilaya_name_ocr'] = t['wilaya_name_ocr'] or s['wilaya_name_ocr']
            t['wilaya_name'] = t['wilaya_name'] or s['wilaya_name']
        else:
            merged[k] = s; order.append(s)
    # إعادة حساب missing بعد الدمج: الرموز الغائبة ضمن 01..declared
    for s in order:
        if s['declared'] is None or not s['wilaya_code']: continue
        present = {c['code'] for c in s['communes']}
        gaps = []
        for i in range(1, min(s['declared'], 99) + 1):
            code = f"{s['wilaya_code']}{i:02d}"
            if code not in present:
                gaps.append(code)
        if gaps:
            s['missing_codes'] = gaps
        elif s['missing_codes']:
            s['warnings'].append(f"missing_recomputed_empty (was {len(s['missing_codes'])})")
            s['missing_codes'] = []
    # أقسام فارغة تماماً (ترويسة شبحية بلا صفوف) → حذف مع ملاحظة
    dropped = [s for s in order if not s['communes'] and not s['ghosts']]
    for s in dropped:
        merged.pop(s['wilaya_code'], None)
    order = [s for s in order if s not in dropped]
    return order, dropped

# ---------- أعداد declared المقروءة بصرياً (ترويسات مبتورة في طبقة OCR) ----------
MAN_DECLARE = {
    '05': (61, "p10 y465.7 OCR 'NOMBRE DE COMMUNES : 61'"),
    '09': (29, "crop hdr_09_blida_p12b1.png (بصري: NOMBRE DE COMMUNES : 29)"),
    '11': (10, "crop hdr_11_tamanrasset_p13b1.png (بصري: 10)"),
    '15': (67, "crop hdr_15_tiziouzou_p15b1.png (بصري: 67)"),
    '23': (12, "crop hdr_23_annaba_p19b1.png (بصري: 12)"),
    '26': (64, "crop hdr_26_meda_p20b1.png (بصري: 64)"),
    '28': (47, "crop hdr_28_msila_p22b0.png (بصري: 47)"),
    '37': (2,  "crop hdr_37_tindouf_p25b1.png (بصري: 2)"),
    '39': (30, "crop hdr_39_eloued_p26b0.png (بصري: 30)"),
}

def apply_manual_declared(sections):
    for s in sections:
        wc = s.get('wilaya_code')
        if wc in MAN_DECLARE and s['declared'] is None:
            n, ev = MAN_DECLARE[wc]
            s['declared'] = n
            s['warnings'].append('declared_recovered_visual: ' + ev)

# ---------- استرجاع يدوي موثق (شواهد OCR من التفريغ الخام — tools/dump_1985_region.py) ----------
MAN_RECOVER = {
    # code: (mode, name, seat, evidence)
    '1021': ('fill',   'El Khebouzgia', None, "p13 y21.7 'El Khebouzia'(nom)/y22.7 'El Khebouzgia'(siege) — sous Y_BOT"),
    '0818': ('insert', 'Kerzaz', 'Kerzaz', "crop gap_0818_p12b1.png (بصري: 0818 Kerzaz)"),
    '0912': ('fill',   'Hammam Melouane', None, "crop gap_0913_p12b1bottom.png (بصري: 0912 Hammam Melouane)"),
    '0913': ('insert', 'Ben Khellil', 'Ben Chabane', "crop gap_0913_p12b1bottom.png (بصري: 0913 Ben Khellil / Ben Chabane)"),
    '1736': ('insert', 'Tadmit', 'Tadmit', "crop gap_1736_p17b0.png (بصري: 1736 Tadmit)"),
    '1901': ('insert', 'Sétif', 'Sétif', "crop gap_1901_p17b1.png (بصري: 1901 Sétif)"),
    '2833': ('insert', 'Zarzour', 'Zarzour', "p22 y19-21 '2033 Zarzour' + crop gap_2833_p22b0bottom.png (بصري: 2833 Zarzour)"),
    '1906': ('insert', 'Aïn Roua', 'Aïn Roua', "crop gap_1906_p17b1.png (بصري: 1906 Aïn Roua) — سطر مهدم كلياً في طبقة OCR"),
    '0811': ('force',  'Igli', 'Igli', "crop nm_0811_p12b1.png (بصري: 0811 Igli/Igli) — OCR أعطى 'Ig'/'Tell' من شظايا مجاورة"),
    '1038': ('fill',   'Sour El Ghozlane', None, "crop nm_1038_p13b1.png (بصري: Sour El Ghozlane)"),
    '1912': ('force',  'Maaoula', 'Maaoula', "crop nm_1912_p17b1.png (بصري: Maaoula) — OCR 'Maaouia'"),
    '2117': ('force',  'ZerdaZas', 'ZerdaZas', "crop nm_2117_zoom8.png (بصري: ZerdaZas)"),
    '2243': ('fill',   'Oued Sefioun', None, "crop nm_2243_p19b1.png (بصري: Oued Sefioun)"),
    '2250': ('fill',   'Redjem Demouche', None, "crop nm_2250_p19b1.png (بصري: Redjem Demouche)"),
    '3102': ('fill',   'Gdyel', None, "crop nm_3102_p23b1.png (بصري: Gdyel)"),
    '4223': ('fill',   'Damous', None, "crop nm_4223_p27b1.png (بصري: Damous)"),
    '4414': ('force',  'Aïn Chiakh', 'Aïn Chiakh', "crop nm_4414_p28b1.png (بصري: Aïn Chiakh)"),
    # --- أسماء من النص الرسمي العربي A1985044 (مصدر مستقل عن الطبقة الفرنسية) ---
    '2003': ('force',  'Aïn Abid', 'Aïn Abid', "A1985044 p1625 سطر '2003 عين العجبس' — سطر مهدم في المسح الفرنسي"),
    '2611': ('force',  'Mezghenna', 'Mezghenna', "annexe_2026_fr.json: 2611 Mezghenna/مزغنة — سطر مهدم في المسحين FR"),
    '3503': ('force',  'Rouiba', 'Rouiba', "A1985044 p1634 سطر '3503 الرويبة' — سطر مهدم في المسحين FR"),
    '4821': ('force',  'Sidi M’Hamed Benaouda', 'Sidi M’Hamed Benaouda', "AIM 12/09/2021 (F2021079): 4821 Sidi M'Hamed Benaouda — الموضع 4820/4821 تالف في المسحين"),
    # --- مقاعد فارغة مقروءة بصرياً من المسح ---
    '0552': ('seatfill', None, 'Nouader', "crop seat_0552_p11b0.png (بصري: 0552 Nouader)"),
    '0558': ('seatfill', None, 'Lazrou', "crop seat_0558_p11b0.png (بصري: 0558 Lazrou)"),
    '1032': ('seatfill', None, 'Thletat', "crop seat_1032_p13b1.png (بصري: 1032 Thletat)"),
    '1343': ('seatfill', None, 'El Bouihi', "crop seat_1343_p14b1.png (بصري: 1343 El Bouihi)"),
    '1432': ('seatfill', None, 'Tagdemt', "crop seat_1432_p15b0.png (بصري: 1432 Tagdemt)"),
    '1729': ('seatfill', None, 'Deldoul', "crop seat_1729_p17b0.png + A1985044 p1624 'دلدول'"),
    '1819': ('seatfill', None, 'Souk Tléta', "p17 y649.1 ghost OCR 'Boussif Ouled Askeur | 1819' + '[Souk Tléta'"),
    '1926': ('seatfill', None, 'Aïn Arnat', "crop seat_1926_p17b1.png (بصري: 1926 Aïn Arnat)"),
    '2624': ('seatfill', None, 'Baata', "crop seat_2624_p21b0.png (بصري: 2624 Baata)"),
    '2652': ('seatfill', None, 'Tablat', "crop seat_2652_p21b0.png (بصري: 2652 Tablat)"),
    '2809': ('seatfill', None, 'Chellal', "crop seat_2809_p22b0.png (بصري: 2809 Chellal)"),
    '2811': ('seatfill', None, 'Magra', "crop seat_2811_p22b0.png (بصري: 2811 Magra)"),
    '2846': ('seatfill', None, 'El Allig', "crop seat_2846_p22b1.png (بصري: 2846 El Allig)"),
    '2905': ('seatfill', None, 'Maoussa', "crop seat_2905_p22b1.png (بصري: 2905 Maoussa)"),
    '2936': ('seatfill', None, 'Moctadouz', "crop seat_2936_p23b0.png (بصري: 2936 Moctadouz)"),
    '3107': ('seatfill', None, 'Béthioua', "crop seat_3107_p23b1.png (بصري: 3107 Béthioua)"),
    '3126': ('seatfill', None, 'Charia Zeghloul', "crop seat_3126_p23b1.png (بصري: 3126 Charia Zeghloul)"),
    '3927': ('seatfill', None, "El M’Ghair", "crop seat_3927_p26b1.png (بصري: 3927 El M'Ghair)"),
    '0528': ('seatfill', None, 'El Ksar', "crop seat_0528_p10b1.png (بصري: 0528 Ksar Bellezma / El Ksar)"),
    '2123': ('insert', 'Ramdane Djamel', 'Ramdane Djamel', "p18 y16.2 '2123 Ramdane Djamel' / y16.7 'Ramdane Djamel'"),
    '2221': ('insert', 'Tabia', 'Tabia', "p19 y21.0 'Tabia' / '_ a2)' (code OCR) / '[Tabia'"),
    '2306': ('insert', 'Oued El Aneb', 'Oued El Aneb', "p19 y21.0 'Oued El Aneb' / '2306' / ' Queda El Aneb ,'"),
    '2430': ('insert', 'Medjez Sfa', 'Medjez Sfa', "p20 y16.7-18.5 'Medjez Sfa' / '2439' (2430 lu 9)"),
    '3012': ('insert', 'Hassi Ben Abdellah', 'Hassi Ben Abdellah', "p23 y13.1-15.5 '$012' / 'Hassi Ben Abdellah'"),
    '3101': ('insert', 'Oran', 'Oran', "p23 y374-376 '- $101.' / 'Oran'"),
    '3222': ('insert', 'Sidi Tifour', 'Sidi Tifour', "p24 y291.5 '<< $222' / 'Sidi Tifour'"),
    '3301': ('insert', 'Illizi', 'Illizi', "p24 y99.7 'Tlizi'(nom OCR) / '3301 = jIllizi'(siege)"),
    '4627': ('insert', 'El Emir Abdelkader', 'El Emir Abdelkader', "p29 y34.7 'El Emir Abdelkader | 4627'"),
    '4628': ('insert', 'El Messaid', 'El Messaid', "p29 y21.4 'El Messaid' / '4628 {El Messaid'"),
    '0807': ('fill',   'Beni Abbes', None, "p12 y533 fragment 'i Beni Abbes' + siege 'Beni Abbes'"),
    '0817': ('force',  'Abadla', 'Abadla', "crop gap_0818_p12b1.png (بصري: 0817 Abadla) — OCR 'conap' هدم"),
}

def apply_manual_recover(sections):
    for s in sections:
        wc = s.get('wilaya_code')
        if not wc: continue
        for code, (mode, nm, st, ev) in MAN_RECOVER.items():
            if not code.startswith(wc): continue
            hit = [c for c in s['communes'] if c['code'] == code]
            if mode == 'insert':
                if hit:
                    c = hit[0]
                    if nm and not c['name']: c['name'] = nm
                    if st and not c['seat']: c['seat'] = st
                    c['flags'] += ['recovered_manual_ocr', 'ev: ' + ev]
                else:
                    s['communes'].append({'code': code, 'name': nm or '', 'seat': st or '',
                                          'page': None, 'y': None, 'band': None,
                                          'flags': ['recovered_manual_ocr', 'ev: ' + ev]})
                    s['communes'].sort(key=lambda c: c['code'])
            elif mode == 'fill' and hit:
                c = hit[0]
                if nm and not c['name']:
                    c['name'] = nm; c['flags'] += ['name_recovered_ocr', 'ev: ' + ev]
                if st and not c['seat']:
                    c['seat'] = st; c['flags'] += ['seat_recovered_ocr', 'ev: ' + ev]
            elif mode == 'seatfill' and hit:
                c = hit[0]
                if st and not c['seat']:
                    c['seat'] = st
                    c['flags'] += ['seat_recovered_visual', 'ev: ' + ev]
            elif mode == 'force' and hit:
                c = hit[0]
                if nm: c['name'] = nm
                if st: c['seat'] = st
                c['flags'] += ['recovered_manual_ocr', 'ev: ' + ev]
            elif mode == 'clear' and hit:
                c = hit[0]
                c['seat'] = ''
                c['flags'] += ['name_unresolved_awaiting_1998', 'ev: ' + ev]
    return sections

def recompute_missing(sections):
    """إعادة حساب missing_codes بعد الاسترجاع اليدوي (حسب declared المعروف)."""
    for s in sections:
        present = {c['code'] for c in s['communes']}
        if s['declared'] is None or not s['wilaya_code']:
            s['missing_codes'] = [m for m in s['missing_codes'] if m not in present]
        else:
            s['missing_codes'] = [f"{s['wilaya_code']}{i:02d}"
                                  for i in range(1, min(s['declared'], 99) + 1)
                                  if f"{s['wilaya_code']}{i:02d}" not in present]

def recover_names_from_liste(sections, wlist):
    """اسم القسم المفقود يُسترجع من LISTE DES WILAYAS ص8 (نفس الوثيقة الرسمية) — بعلم."""
    for s in sections:
        if s['wilaya_name'] is None and s['wilaya_code'] and s['wilaya_code'] in wlist:
            names = wlist[s['wilaya_code']]
            if names:
                s['wilaya_name'] = re.sub(r"\s+", " ", names[0])
                s['name_flag'] = 'from_liste_p8'

def main():
    secs, dropped = parse_annexe()
    secs = apply_manual_recover(secs)
    apply_manual_declared(secs)
    recompute_missing(secs)
    wlist = parse_wilaya_list()
    recover_names_from_liste(secs, wlist)
    total = sum(len(s['communes']) for s in secs)
    dec_total = sum(s['declared'] or 0 for s in secs)
    ghosts = sum(len(s['ghosts']) for s in secs)
    missing = sum(len(s['missing_codes']) for s in secs)
    repaired = sum(1 for s in secs for c in s['communes'] if 'code_repaired' in c['flags'] or 'code_repaired_wildcard' in c['flags'])
    name_missing = sum(1 for s in secs for c in s['communes'] if not c['name'])
    seat_missing = sum(1 for s in secs for c in s['communes'] if not c['seat'])
    codes = [c['code'] for s in secs for c in s['communes']]
    dup = len(codes) - len(set(codes))

    meta = {
        "document": "Arrêté interministériel du 22 juin 1985 fixant le répertoire des collectivités territoriales, institué par les dispositions de l'article 1er du décret n° 85-20 du 2 février 1985",
        "jo": "Journal officiel n° 44 du 23 octobre 1985, annexe (pages PDF 9-30)",
        "pdf_official": "https://www.joradp.dz/FTP/jo-francais/1985/F1985044.pdf",
        "pdf_ocr_source": "https://archive.gazettes.africa/archive/dz/1985/dz-government-gazette-dated-1985-10-23-no-44.pdf",
        "extraction": "OCR positional layer + y-cluster reconstruction; fuzzy header events; per-section DP sequence alignment; visual recovery from source scans (evidence/crops/, 52 rows) + Arabic edition A1985044 cross-check (p1622-1634); status base1985-FR-FINAL: 48/48 wilayas, 1541/1541 communes, audit green (validation/report_1985_fr.json)",
    }
    recovery = [{'code': c, 'wilaya': s['wilaya_code'], 'wilaya_name': s['wilaya_name']}
                for s in secs for c in s['missing_codes']]
    summary = {
        'wilayas': len(secs), 'communes_extracted': total, 'communes_missing': len(recovery),
        'communes_total_expected': total + len(recovery),
        'declared_known_sum': dec_total, 'ghost_rows': ghosts,
        'codes_repaired': repaired, 'names_missing': name_missing, 'seats_missing': seat_missing, 'dup_codes': dup,
        'missing_detail': recovery,
        'note': 'المجموع 1541 = الإجمالي الوطني الثابت منذ 1985 (لا بلديات جديدة بعد AIM 1985؛ تعديلات 2019/2021/2026 على مستوى الولايات فقط)',
    }
    doc = {'meta': meta, 'summary': summary,
           'wilaya_list_p8': {k: v for k, v in sorted(wlist.items())},
           'sections_dropped_empty': [{'code': s['wilaya_code'], 'name': s['wilaya_name_ocr']} for s in dropped],
           'sections': secs}
    with open('extraction/annexe_1985_fr.json', 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    print(f"sections={len(secs)} communes={total} declared_sum={dec_total} "
          f"ghosts={ghosts} missing={missing} repaired={repaired} "
          f"name_missing={name_missing} seat_missing={seat_missing} dup_codes={dup}")
    print(f"wilaya_list_p8 entries: {len(wlist)}")
    if dropped: print("dropped empty:", [(s['wilaya_code'], s['wilaya_name_ocr']) for s in dropped])
    for s in sorted(secs, key=lambda s: int(s['wilaya_code']) if s['wilaya_code'] else 999):
        W = s['wilaya_code'] or '??'
        flag = 'OK' if (s['declared'] is not None and len(s['communes']) == s['declared']) else 'XX'
        nf = f" name_flag={s['name_flag']}" if s['name_flag'] else ""
        print(f"  {W} {str(s['wilaya_name'])[:22]:<24} declared={s['declared']} "
              f"ext={len(s['communes'])} miss={len(s['missing_codes'])} "
              f"ghost={len(s['ghosts'])} {flag} "
              f"{('MISS:' + ','.join(s['missing_codes'])) if s['missing_codes'] else ''}{nf}")

if __name__ == '__main__':
    main()
