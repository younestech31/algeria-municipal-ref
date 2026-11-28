#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
تفريغ الملاحق العربية بالتطابق الموضعي مع الفرنسي (v3).
- تيار عالمي متسلسل: يمين الصفحة ثم يسارها لكل صفحة، بمؤشر ولاية واحد (قبل أول ترويسة: تجاهل).
- عمودا المقاعد والبلديات مستقلان؛ يُجمعان لكل ولاية بالترتيب ثم يُوزَّعان موضعياً على أعداد الفرنسي.
- الأرقام الهندية المعكوسة (٨٠→08)؛ تجزئة 'ولاية'/'المقار' تُدمج؛ NOISE على النص المضغوط.
المخرجات: extraction/dairas_2026_ar.json + extraction/dairas_2021_ar.json
"""
import json, re, unicodedata
from collections import defaultdict

ROOT = '/home/user/algeria-municipal-ref/'
AR_DIG = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
N = lambda s: unicodedata.normalize('NFKC', s)

def clean_word(w):
    w = N(w)
    lead = bool(re.match(r'^[-–—ـ]', w))
    w = re.sub(r'^[-–—ـ]+', '', w)
    w = re.sub(r'[-–—ـ]+$', '', w)
    w = re.sub(r'[\u200e\u200f\u202a-\u202e\ufeff\u0640]', '', w)
    w = re.sub(r'[\u064B-\u065F\u0670]', '', w)
    w = w.strip()
    if w and all(c in '٠١٢٣٤٥٦٧٨٩' for c in w):
        w = w.translate(AR_DIG)[::-1]          # هندية → غربية + معكوسة (ترتيب بصري RTL)
    return w, lead

def collapse(t):
    """دمج شظايا الكلمات المجزأة: و لا ية → ولاية"""
    t = re.sub(r'\bو\s*ل\s*ا\s*ي\s*ة\b', 'ولاية', t)
    return re.sub(r'\s+', ' ', t).strip()

NOISE = re.compile(r'المقار|قائمةالبلدي|رئيسدائرة|الجريدةالرسمية|الجريدةالرسميّ|العدد|^صفر|سنة|يوليو|مايو|غشت|شوال|رمضان|صفر|الموافق|المرسوم|المادة|التنفيذ|الوزير|الجمهورية|الجزائري|مؤرخ|المعدل|المتمم|الديمقراطية|دائرة\.?ل؟$|المقار|الملاحق|^الملحق|بسم|هـ$|العام|رقم|المؤرخ|المادت|الدستور|القانون|التنظيم|الإقليمي|متعلق|البلدية|بالجماعة|والمتعلق|سمي|الرتبة|المرفق|أعلاه|وفق|المرسوم|حلي|والجماعات|الداخلي|وزير|الموافق|والنقل|سيفي|غريسيفي|جمع|المع|دل|ام|ادى|لكن|التى|التي.*المقار')
NOISE = re.compile('|'.join(['^المقار$', 'قائمةالبلدي', 'رئيسدائرة', 'الجريدةالرسمية', 'العدد', 'الموافق',
                             'المرسوم', 'المادة', 'التنفيذ', 'الوزير', 'الجمهورية', 'الجزائري', 'مؤرخ',
                             'المعدل', 'المتمم', 'الديمقراطية', 'الملحق', 'الدستور', 'القانون', 'التنظيم',
                             'الإقليمي', 'متعلق', 'بالبلدية', 'سنة', 'هـ', 'رئيسدائرة', 'دائرة،؟$',
                             '^من$', 'والنقل', 'شعار', 'الرتبة', 'المرفق', 'أعلاه', 'وفق', 'سمي',
                             'ينشطها', 'صفرعام', 'شوالعام', 'رمضانعام', 'البلديات', 'دائرةمعني', 'الجريدة',
                             'التيينش', 'مايو', 'مايوسنة', 'غشت', 'يوليو', 'بسم', 'الاتحادية']))

def is_note(text):
    if 'بدون' in text:
        return True
    if re.match(r'^[\)\(]', text) and len(text.split()) <= 3:
        return True
    if re.sub(r'[()\s]', '', text) == 'تيسمسيلت' or re.match(r'^\(?برج\s*بوعريريج', text):
        return True
    return False

def process(dump_path, fr_path, out_path, meta):
    FR = json.load(open(ROOT + fr_path))['wilayas']
    W = json.load(open(ROOT + dump_path))
    current, started = None, False
    acc, order = {}, []
    # ---------- إصلاحات صريحة موثقة (انقسامات أسطر/تسربات معروفة) ----------
    REPAIRS = {
        'dairas_2026_ar.json': {
            # 64: مقعد حمادية انقسم سطرين ('ح مادية' + 'مادية') — إعادة تركيب موثقة
            '64': {'seats': ['قصر الشلالة', 'حمادية'],
                   'communes': ['قصر الشلالة', 'زمالة الأمير عبد القادر', 'سرقين', 'حمادية', 'بوقرة', 'الرشايقة']},
        },
        'dairas_2021_ar.json': {
            # 11: مقعد 'سيلت أبالسة' انقسم سطرين (كما في نص JO حرفياً)
            '11': {'seat_merge': (2, 3, 'سيلت أبالسة')},
            # 33: مقعد 'برج عمر ادريس' انقسم سطرين
            '33': {'seat_merge': (1, 2, 'برج عمر ادريس')},
            # 47: مقعد 'ضاية بن ضحوة' انقسم سطرين
            '47': {'seat_merge': (6, 7, 'ضاية بن ضحوة')},
            # 50: مقعد 'برج باجي مختار' انقسم سطرين
            '50': {'seat_merge': (0, 1, 'برج باجي مختار')},
        },
    }
    # تنقية رمزية (شظايا كلمات مقطوعة بالتباعد الطباعي) — أزواج صريحة فقط، لا قواعد عامة
    TOKEN_FIX = [('تم اس ين', 'تماسين'), ('سي لا ت', 'سيلت'), ('متلي لي', 'متليلي')]
    # إعادة تركيب شظايا pdfminer إلى الكلمة المطبوعة. الهدف = الإملاء الكنوني من
    # reference_state_v2 (سلسلة JO 79/2021 عربي + 1998) حيث وُجد، لأن دمج الشظايا
    # بالسلسلة غير حاسم عند وجود ألف داخلية ('ا|لا|حمر' = الاحمر أو اللاحمر).
    # فروق مؤكدة بين النسختين العربيتين للمرسوم نفسه (موثقة لا مصححة):
    #   Lahmar: A2021038 تقسم 'ا|لا|حمر' والكنون 'الاحمر' | Ouled Saïd: 'السعيد' مقابل كنون 'سعيد'
    #   Tin Zaouatine: 'زواتين' مقابل كنون 'زاوتين' | El Hadjira: 'الحاجيرة' مقابل كنون 'الحجيرة'
    #   Megarine: 'المقارين' إملاء JO (خطأ طباعي موثق) والكنون يوافق 'المقارين'
    JOIN_TABLE = {
        # --- 2026ar (DE 26-253) ---
        'وادي الما ء': 'وادي الماء', 'زانة البيضا ء': 'زانة البيضاء',
        'عين الزرقا ء': 'عين الزرقاء', 'الما ء الأبيض': 'الماء الأبيض',
        'سوق الثلاثا ء': 'سوق الثلاثاء', 'جبيلة الرصفا ء': 'جبيلة الرصفاء',
        'عين الشهدا ء': 'عين الشهداء', 'ا لمج بارة': 'المجبارة',
        'عين الخضرا ء': 'عين الخضراء', 'البيضا ء': 'البيضاء',
        'سيدي امحم د': 'سيدي امحمد', 'محم د بوضياف': 'محمد بوضياف',
        # --- 2021ar (DE 21-198) ---
        'أو لا د أحمد تيمي': 'أولاد أحمد تيمي', 'ا لح اجب': 'الحاجب',
        'ا لح وش': 'الحوش', 'ع ين الناقة': 'عين الناقة',
        'أور لا ل': 'أورلال', 'ا لم زيرعة': 'المزيرعة',
        'ع ين زعطوط': 'عين زعطوط',          # بلا كنون — إعادة تركيب لغوية
        'ا لا حمر': 'الاحمر',               # كنون؛ الشظايا تسمح أيضاً 'اللاحمر'
        'ع ين البيضاء': 'عين البيضاء', 'دوار ا لم اء': 'دوار الماء',
        'ا لم قرن': 'المقرن', 'ا لم نصورة': 'المنصورة',
        'أو لا د السعيد': 'أولاد سعيد',     # كنون؛ الشظايا تسمح أيضاً 'أولاد السعيد'
        'ا لم طارفة': 'المطارفة', 'طا لمين': 'طالمين',
        'أو لا د عيسى': 'أولاد عيسى', 'أو لا د ج لا ل': 'أولاد جلال',
        'رأس ا لم يعاد': 'رأس الميعاد',
        'اق لي': 'أقلي',                    # كنون بهمزة — الشظايا عارية من الهمزة
        'أو لا د خضير': 'أولاد خضير',
        'ت ين زوات ين': 'تين زاوتين',       # كنون؛ الشظايا تسمح أيضاً 'تين زواتين'
        'ا لم نقر': 'المنقر', 'ا لم قارين': 'المقارين',   # إملاء JO 2021 (موثق)
        'ا لح جيرة': 'الحجيرة',             # كنون؛ الشظايا تسمح أيضاً 'الحاجيرة'
        'برج ا لح واس': 'برج الحواس',       # بلا كنون — إعادة تركيب لغوية
        'ا لم غير': 'المغير', 'ا لم نيعة': 'المنيعة',
        # --- شظايا كشفها التدقيق المتقاطع مع الكنون (الدفعة الثانية) ---
        'الم حرة': 'المحرة', 'سي الم حجوب': 'سي المحجوب',
        'سا لي': 'سالي', 'تيمق تن': 'تيمقتن', 'أقب لي': 'أقبلي',
        'ملي لي': 'أمليلي',                 # كنون؛ الهمزة الأولى ساقطة في الاستخلاص
        'كوين ين': 'كوينين', 'حساني عبد الكر يم': 'حساني عبد الكريم',
        'لشانة': 'ليشانة',                  # كنون؛ الياء الأولى ساقطة
        'لواء': 'ليوة',                     # كنون؛ انزلاق ترتيب بصري للحروف
        'مخادمة': 'أمخادمة',                # كنون؛ ألف 'أمخادمة' سقطت استخلاصاً
    }
    def fix_name(s):
        s = re.sub(r'\s+', ' ', s).strip()
        s = JOIN_TABLE.get(s, s)
        for a, b in TOKEN_FIX:
            s = s.replace(a, b)
        return s
    for pno in sorted(W['pages'], key=int):
        pg = W['pages'][pno]
        # أسطر الصفحة (y±2) ثم تقسيم مجموعتين بحد 300
        lines = defaultdict(list)
        for x0, y0, x1, y1, w in pg['words']:
            cw, lead = clean_word(w)
            y = round(y0)
            ly = next((k for k in lines if abs(k - y) <= 2), None)
            lines[ly if ly is not None else y].append((x0, cw, lead))
        for side in ('R', 'L'):
            for y in sorted(lines):
                ws = lines[y]
                if side == 'R':
                    ws = [(x0, w, lead) for x0, w, lead in ws if x0 >= 300]
                    if not ws: continue
                else:
                    ws = [(x0, w, lead) for x0, w, lead in ws if x0 < 300]
                    if not ws: continue
                ws = sorted(ws, key=lambda t: -t[0])          # RTL
                text = ' '.join(w for x0, w, lead in ws if w)
                if not text.strip():
                    continue
                text = collapse(text)
                comp2 = text.replace(' ', '')
                if re.search(r'مرسومتنفيذيرقم|مرسومتنفيذي', comp2):
                    current, started = None, False      # بداية المرسوم التالي — توقف الجمع
                    continue
                m = re.match(r'^(\d{1,2})\s*[-–—ـ]?\s*ولاية\s+(.+)$', text)
                code = None
                if m and 1 <= int(m.group(1)) <= 99:
                    code = m.group(1).zfill(2)
                else:
                    digs = re.findall(r'\d+', text)
                    joined = ''.join(digs)
                    if 'ولاية' in text and digs and len(joined) == 2:
                        a, b = joined, joined[::-1]
                        if a in FR: code = a
                        elif b in FR: code = b
                if code:
                    name = re.sub(r'^.*?ولاية\s*', '', text).strip()
                    current, started = code, True
                    if code not in acc:
                        acc[code] = {'name_ar': fix_name(name), 'seats': [], 'communes': []}
                        order.append(code)
                    continue
                comp = text.replace(' ', '')
                if not started or NOISE.search(comp) or is_note(text):
                    import os
                    if os.environ.get('DAIRAS_DEBUG'):
                        print(f"   [drop p{pno}{side} y{y}] '{text[:60]}' started={started}")
                    continue
                # عتبة الشرطة لهذا الجانب في هذه الصفحة (وسيط شرطات الجانب)
                dash_xs = [x0 for x0, w, lead in ws if lead]
                if dash_xs:
                    dx = sorted(dash_xs)[len(dash_xs)//2]
                else:
                    dx = 205 if side == 'L' else 466
                has_dash = any(lead for x0, w, lead in ws) or any(w in ('–', '-', '—') for x0, w, lead in ws)
                gap = [w for x0, w, lead in ws if w and dx - 5 <= x0 <= dx + 8 and not lead]
                seat_words = [w for x0, w, lead in ws if w and x0 > dx + 8]
                comm_words = [w for x0, w, lead in ws if w and (lead or x0 < dx - 5)]
                if gap:
                    if has_dash:
                        comm_words = gap + comm_words
                    else:
                        seat_words = seat_words + gap
                sw = ' '.join(w for w in seat_words).strip()
                cw = ' '.join(w for w in comm_words).strip()
                if current is None:
                    continue
                import os
                if os.environ.get('DAIRAS_DEBUG'):
                    print(f"   [keep p{pno}{side} y{y}] S='{sw[:40]}' C='{cw[:40]}' @{current}")
                sw = fix_name(sw)
                cw = fix_name(cw)
                if sw and not cw:
                    acc[current]['seats'].append(sw)
                elif cw and not sw:
                    acc[current]['communes'].append(cw)
                elif sw and cw:
                    acc[current]['seats'].append(sw)
                    acc[current]['communes'].append(cw)
    key = out_path.split('/')[-1]
    for code, rep in REPAIRS.get(key, {}).items():
        if code not in acc:
            continue
        a = acc[code]
        if 'seat_merge' in rep:
            i, j, merged = rep['seat_merge']
            a['seats'] = a['seats'][:i] + [merged] + a['seats'][j+1:]
        if 'seats' in rep:
            a['seats'] = rep['seats']
        if 'communes' in rep:
            a['communes'] = rep['communes']

    print(f"== {meta['decree']}")
    out = {'meta': meta, 'wilayas': {}}
    problems = []
    for code in order:
        fr = FR.get(code)
        ar = acc[code]
        if not fr:
            problems.append({'code': code, 'note': 'بلا فرنسي', 'seats': ar['seats'], 'communes': ar['communes']})
            continue
        fr_seats = [d['seat'] for d in fr['dairas']]
        fr_coms = [c for d in fr['dairas'] for c in d['communes']]
        ns, nc = len(ar['seats']), len(ar['communes'])
        ok_s = '✓' if ns == len(fr_seats) else f"✗(ع{ns}≠ف{len(fr_seats)})"
        ok_c = '✓' if nc == len(fr_coms) else f"✗(ع{nc}≠ف{len(fr_coms)})"
        print(f"  {code} {ar['name_ar'][:18]:18} مقاعد {ns}/{len(fr_seats)} {ok_s} بلديات {nc}/{len(fr_coms)} {ok_c}")
        if ns != len(fr_seats) or nc != len(fr_coms):
            problems.append({'code': code, 'seats_ar': ar['seats'], 'communes_ar': ar['communes'],
                             'seats_fr': fr_seats, 'communes_fr': fr_coms})
            continue
        dairas, i = [], 0
        for d, seat_ar in zip(fr['dairas'], ar['seats']):
            n = len(d['communes'])
            dairas.append({'seat_fr': d['seat'], 'seat_ar': seat_ar,
                           'communes_fr': d['communes'], 'communes_ar': ar['communes'][i:i+n]})
            i += n
        out['wilayas'][code] = {'name_ar': ar['name_ar'], 'dairas': dairas}
    if problems:
        print('  مشاكل:', [p['code'] for p in problems])
        json.dump(problems, open(ROOT + out_path.replace('.json', '_problems.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(out, open(ROOT + out_path, 'w'), ensure_ascii=False, indent=1)
    print(' ->', out_path)

process('extraction/dairas_raw/annexe_2026ar_words.json',
        'extraction/dairas_2026.json', 'extraction/dairas_2026_ar.json',
        {'decree': 'DE 26-253 (ملحق عربي)', 'jo': 'JO n° 52/2026 نسخة عربية (A2026052)'})
process('extraction/dairas_raw/annexe_2021ar_words.json',
        'extraction/dairas_2021.json', 'extraction/dairas_2021_ar.json',
        {'decree': 'DE 21-198 (ملحق عربي)', 'jo': 'JO n° 38/2021 نسخة عربية (A2021038)'})
