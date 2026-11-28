#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تجميع الجدول المرجعي الوطني v3 — 1985 → 1998 → 2021 → 2026.

المنهج (مُثبت بالأدلة):
 1. الولايات المعاد نشرها: يُحتفظ بالرموز المدرجة (مع تحديث الاسم من الأحدث)،
    والفارق الرمزي (code-diff) = المنقولات — أدق من مطابقة الأسماء.
 2. الولايات غير المدرجة: كل جماعاتها مرشحة للنقل (مجمع عالمي).
 3. مطابقة أسماء الأقسام الجديدة: exact (على اسم 1985 + اسم ONS 2008 كألياس) →
    fuzzy داخل مجموعة المصدر القانوني (≥0.70، هوامش آمنة) → إقصاء (1↔1 متبقي) → مراجعة.
 4. البقايا تبقى في ولايتها الأصلية.
التحقق الحاكم: 1541 ثابتة عبر الطبقات؛ مجموع المنقولات = مجموع أقسام الولايات الجديدة.
"""
import json, re, unicodedata, difflib
from collections import defaultdict

def norm(s):
    s = unicodedata.normalize('NFD', s or '')
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    s = s.upper().replace("'", "").replace("-", " ").replace("’", "")
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

SRC_FILTER = {
 'AIM 12/09/2021 (JO 79)': {'49': {'01'}, '50': {'01'}, '51': {'07'}, '52': {'08'},
                            '53': {'11'}, '54': {'11'}, '55': {'30'}, '56': {'11', '33'},
                            '57': {'39'}, '58': {'47'}},
 'AIM 05/05/2026 (JO 58)': {'59': {'03'}, '60': {'05'}, '61': {'07'}, '62': {'12'},
                            '63': {'13'}, '64': {'14'}, '65': {'17'}, '66': {'17'},
                            '67': {'26'}, '68': {'28'}, '69': {'32'}},
}

def apply_layer(state, doc, stage_label, ons):
    sections = [s for s in doc['sections'] if s.get('type') == 'wilaya']
    new_w = {f"{w['code']:02d}": w['name'] for w in doc.get('wilayas_new', [])}
    mothers = {s['wilaya_code']: s for s in sections if s['wilaya_code'] not in new_w}
    newsecs = {s['wilaya_code']: s for s in sections if s['wilaya_code'] in new_w}
    filt = SRC_FILTER[stage_label]
    # aliases: code -> مجموعة المفاتيح المطبّعة (اسم 1985 الحالي + اسم ONS)
    aliases = {}
    for code, rec in state.items():
        keys = {norm(rec['name'])}
        o = ons.get(code)
        if o and o.get('name'):
            keys.add(norm(o['name']))
        aliases[code] = {k for k in keys if k}
    # 1) الأمهات: الاحتفاظ بالرموز المدرجة + الفارق الرمزي إلى المجمع
    pool, out = {}, {}
    for W, s in mothers.items():
        listed = {c['code'] for c in s['communes']}
        rows = {c['code']: c for c in s['communes']}
        for code, rec in state.items():
            if rec['wilaya'] != W:
                continue
            if code in listed:
                entry = dict(rec)
                nm_new = rows[code].get('name')
                if nm_new and nm_new != entry['name']:
                    entry['name'] = nm_new
                    entry['history'] = rec['history'] + [{'stage': stage_label, 'code': code, 'wilaya': W,
                        'note': f"تحديث الاسم من الملحق الأحدث: '{rec['name']}' → '{nm_new}'"}]
                else:
                    entry['history'] = rec['history'] + [{'stage': stage_label, 'code': code, 'wilaya': W, 'note': 'بدون تغيير'}]
                out[code] = entry
                # تحديث ألياس بعد التحديث
                aliases[code] = {norm(entry['name'])} | (aliases[code] & set())
            else:
                pool[code] = dict(rec)
    for code, rec in state.items():
        if rec['wilaya'] not in mothers:
            pool[code] = dict(rec)
    print(f"  [{stage_label}] mothers={len(mothers)} new={len(newsecs)} pool={len(pool)} (منقولات الأمهات={len(pool)-sum(1 for c,r in pool.items() if r['wilaya'] not in mothers)})")
    # 2) الأقسام الجديدة تستهلك من المجمع
    def pool_keys(code):
        return aliases.get(code, set())
    consumed = set()
    review = []
    for NW in sorted(newsecs.keys()):
        wname = new_w.get(NW, '')
        rows = newsecs[NW]['communes']
        legal = filt.get(NW, set())
        unmatched = []
        for c in rows:
            nm = norm(c['name'])
            # مرشحون: ضمن المجموعة القانونية إن وُجدت، وإلا كل المجمع
            cands = [pc for pc, pr in pool.items() if pc not in consumed
                     and (not legal or pr['wilaya'] in legal)]
            exact = [pc for pc in cands if nm in pool_keys(pc)]
            src, how = None, None
            if len(exact) == 1:
                src, how = exact[0], 'exact'
            elif len(exact) > 1:
                # تعارض exact: إن كان مرشحاً واحداً داخل مجموعة قانونية فرعية (ولاية المصدر نفسها)
                srcw = {pool[pc]['wilaya'] for pc in exact}
                if len(srcw) == 1:
                    src, how = exact[0], f'exact-multi (كل المرشحين من ولاية {srcw.pop()})'
            if src is None:
                scored = []
                for pc in cands:
                    best = max((difflib.SequenceMatcher(None, nm, k).ratio() for k in pool_keys(pc)), default=0)
                    scored.append((best, pc))
                scored.sort(key=lambda t: -t[0])
                if scored and scored[0][0] >= 0.70:
                    margin = scored[0][0] - (scored[1][0] if len(scored) > 1 else 0)
                    second = scored[1][0] if len(scored) > 1 else 0
                    if margin >= 0.05 or second < 0.55:
                        src, how = scored[0][1], f'fuzzy {scored[0][0]:.3f}'
            if src is None:
                unmatched.append(c)
                continue
            consumed.add(src)
            src_rec = pool[src]
            entry = dict(src_rec)
            notes = f"نقل إلى الولاية الجديدة {NW} ({wname}) برمز جديد"
            if c.get('name') and c['name'] != entry['name']:
                notes += f" — الاسم '{entry['name']}' → '{c['name']}'"
                entry['name'] = c['name']
            entry['wilaya'] = NW
            entry['history'] = src_rec['history'] + [{'stage': stage_label, 'code': c['code'], 'wilaya': NW,
                'note': notes, 'match': how}]
            out[c['code']] = entry
        # 3) الإقصاء: صف واحد متبقٍ ↔ مرشح قانوني وحيد متبقٍ
        left_rows = unmatched
        left_cands = [pc for pc, pr in pool.items() if pc not in consumed
                      and (not legal or pr['wilaya'] in legal)]
        if len(left_rows) == 1 and len(left_cands) == 1:
            c, pc = left_rows[0], left_cands[0]
            consumed.add(pc)
            src_rec = pool[pc]
            entry = dict(src_rec)
            notes = f"نقل إلى الولاية الجديدة {NW} ({wname}) برمز جديد — مطابقة بالإقصاء (تناظر 1↔1 ضمن مجموعة المصدر القانوني)"
            if c.get('name') and c['name'] != entry['name']:
                notes += f" — الاسم '{entry['name']}' → '{c['name']}' (إعادة تسمية موثقة)"
                entry['name'] = c['name']
            entry['wilaya'] = NW
            entry['history'] = src_rec['history'] + [{'stage': stage_label, 'code': c['code'], 'wilaya': NW,
                'note': notes, 'match': 'elimination'}]
            out[c['code']] = entry
            unmatched = []
        for c in unmatched:
            review.append({'stage': stage_label, 'new_code': c['code'], 'name': c['name'], 'wilaya': NW})
            out[c['code']] = {'name': c['name'], 'seat': '', 'wilaya': NW,
                'history': [{'stage': stage_label, 'code': c['code'], 'wilaya': NW,
                             'note': '!! بلا مطابقة في الطبقة السابقة — مراجعة'}]}
    # 4) بقايا المجمع تبقى
    for code, rec in pool.items():
        if code in consumed:
            continue
        entry = dict(rec)
        entry['history'] = rec['history'] + [{'stage': stage_label, 'code': code, 'wilaya': rec['wilaya'],
                                              'note': 'بقيت ضمن الولاية (غير معاد نشرها في هذا الملحق)'}]
        out[code] = entry
    return out, review

def main():
    d85 = json.load(open('extraction/annexe_1985_fr.json'))
    c98 = json.load(open('extraction/changes_1998.json'))
    d98 = json.load(open('extraction/annexe_1998_fr.json'))
    d21 = json.load(open('extraction/annexe_2021_fr.json'))
    d26 = json.load(open('extraction/annexe_2026_fr.json'))
    ons_raw = json.load(open('extraction/crossref_ons_fr.json'))
    ons = ons_raw['communes']
    conflict_codes = {c['code'] for c in ons_raw.get('internal_conflicts', [])}

    # ===== الطبقة 0: 1985 =====
    state = {}
    for s in d85['sections']:
        W = s['wilaya_code']
        for c in s['communes']:
            state[c['code']] = {'name': c['name'], 'seat': c.get('seat', ''), 'wilaya': W,
                'history': [{'stage': 'AIM 22/06/1985 (JO 44)', 'code': c['code'], 'wilaya': W, 'note': 'إنشاء ضمن الملحق الأصلي'}]}
    print(f"[1985] {len(state)}")

    # ===== الطبقة 1: 1998 =====
    affected = {'09', '16', '35', '42'}
    changes_by_old = {c['code_1985']: c for c in c98['changes']}
    new_state = {}
    for code, rec in state.items():
        W = rec['wilaya']
        if W not in affected:
            new_state[code] = rec
            continue
        ch = changes_by_old.get(code)
        if ch is None:
            r2 = dict(rec)
            r2['history'] = rec['history'] + [{'stage': 'AIM 21/03/1998 (JO 23)', 'code': code, 'wilaya': W, 'note': 'بدون تغيير رمز'}]
            new_state[code] = r2
        elif ch['action'] == 'kept':
            r2 = dict(rec)
            r2['history'] = rec['history'] + [{'stage': 'AIM 21/03/1998 (JO 23)', 'code': code, 'wilaya': W, 'note': 'محفوظة ضمن إعادة نشر الولاية'}]
            new_state[code] = r2
        elif ch['action'] in ('recode_GGA', 'transferred_GGA'):
            nc = ch['code_1998']
            if nc in new_state:
                print(f"!! تصادم GGA {nc}")
            r2 = dict(rec); r2['wilaya'] = '16'
            n98 = next((c['name'] for s in d98['sections'] if s.get('wilaya_code') == '16'
                        for c in s['communes'] if c['code'] == nc), None)
            note = 'إعادة ترميز ضمن GGA' if ch['action'] == 'recode_GGA' else f'نقل من ولاية {W} إلى GGA'
            if n98 and n98 != rec['name']:
                note += f" — إعادة تسمية: '{rec['name']}' → '{n98}'"
                r2['name'] = n98
            r2['history'] = rec['history'] + [{'stage': 'AIM 21/03/1998 (JO 23)', 'code': nc, 'wilaya': '16',
                                              'note': note, 'match': ch.get('match', '')}]
            new_state[nc] = r2
        else:
            print(f"!! UNRESOLVED 1998: {code}")
            new_state[code] = rec
    print(f"[1998] {len(new_state)}")
    state = new_state

    # ===== الطبقتان 2021 / 2026 =====
    state, rev21 = apply_layer(state, d21, 'AIM 12/09/2021 (JO 79)', ons)
    print(f"[2021] {len(state)} | مراجعات: {len(rev21)}")
    for r in rev21: print("  REV21:", json.dumps(r, ensure_ascii=False))
    state, rev26 = apply_layer(state, d26, 'AIM 05/05/2026 (JO 58)', ons)
    print(f"[2026] {len(state)} | مراجعات: {len(rev26)}")
    for r in rev26: print("  REV26:", json.dumps(r, ensure_ascii=False))

    wilayas = defaultdict(list)
    for code, rec in state.items():
        wilayas[rec['wilaya']].append(code)
    print(f"\n== النتيجة: {len(state)} بلدية في {len(wilayas)} ولاية (الهدف 1541/69)")
    print("التفصيل:", {k: len(v) for k, v in sorted(wilayas.items())})

    # إثراء: name_alt من ONS (للرموز التي لم يعُد نشر اسمها رسمياً بعدها)
    for code, rec in state.items():
        o = ons.get(code)
        if o and o.get('name') and code not in conflict_codes:
            if norm(o['name']) != norm(rec['name']):
                rec['name_alt_ons2008'] = o['name']

    json.dump({'meta': {'stages': ['AIM 22/06/1985 JO44', 'AIM 21/03/1998 JO23', 'AIM 12/09/2021 JO79', 'AIM 05/05/2026 JO58'],
                        'totals': {'communes': len(state), 'wilayas': len(wilayas)},
                        'review_2021': rev21, 'review_2026': rev26},
               'state': dict(sorted(state.items()))},
              open('extraction/reference_state_v2.json', 'w'), ensure_ascii=False, indent=1)
    print("saved extraction/reference_state_v2.json")

if __name__ == '__main__':
    main()
