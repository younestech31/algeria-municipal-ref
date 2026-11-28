#!/usr/bin/env python3
# تفريغ خام لنافذة (صفحة، عمود، y0، y1) من مسح 1985 — بلا أي فلترة (للاسترجاع اليدوي الموثق)
import sys, re
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer, LTTextLine, LAParams
PDF='data/raw/1985/gazettes44.pdf'
BAND_X=250
pno=int(sys.argv[1]); y0=float(sys.argv[2]); y1=float(sys.argv[3])
band=int(sys.argv[4]) if len(sys.argv)>4 else None
out=[]
for page in extract_pages(PDF, page_numbers=[pno-1], laparams=LAParams(line_margin=0.3)):
    for el in page:
        if not isinstance(el, LTTextContainer): continue
        for ln in el:
            if not isinstance(ln, LTTextLine): continue
            y=ln.y0; x=ln.x0
            if not (y0<=y<=y1): continue
            if band is not None and ((x<BAND_X)!=(band==0)): continue
            t=ln.get_text().rstrip()
            if not t.strip(): continue
            out.append((y,x,t))
for y,x,t in sorted(out, key=lambda e:(-e[0],e[1])):
    t=re.sub(r'\s+',' ',t)[:70]
    print(f"y{y:7.1f} x{x:6.1f} | {t}")
