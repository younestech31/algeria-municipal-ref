#!/usr/bin/env python3
# استخراج نص ملفات الجريدة الرسمية مع ترقيم الصفحات (pdfminer.six)
import sys, os
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams

def main(src):
    out = src.replace('.pdf', '.txt')
    if os.path.exists(out) and os.path.getsize(out) > 0:
        print(f"SKIP {out}")
        return
    lap = LAParams(line_margin=0.3, char_margin=2.5, word_margin=0.1, boxes_flow=None)
    txt = extract_text(src, laparams=lap)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(txt)
    print(f"OK {out} chars={len(txt)}")

if __name__ == '__main__':
    for a in sys.argv[1:]:
        main(a)
