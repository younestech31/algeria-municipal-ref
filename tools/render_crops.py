#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قصاصات صور من مسح 1985 للقراءة البصرية الموثقة (سند: data/raw/1985/gazettes44.pdf)
الاستعمال: render_crops.py pno y0 y1 x0 x1 label [zoom]
إحداثيات pdfminer (y لأعلى) — تحول إلى إحداثيات fitz (y لأسفل).
"""
import sys, os
import pymupdf
PDF='data/raw/1985/gazettes44.pdf'
pno=int(sys.argv[1]); py0=float(sys.argv[2]); py1=float(sys.argv[3])
x0=float(sys.argv[4]); x1=float(sys.argv[5]); label=sys.argv[6]
zoom=float(sys.argv[7]) if len(sys.argv)>7 else 4.0
doc=pymupdf.open(PDF)
page=doc[pno-1]
W,H=page.rect.width, page.rect.height
clip=pymupdf.Rect(max(0,x0), max(0,H-py1), min(W,x1), min(H,H-py0))
pix=page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom), clip=clip)
os.makedirs('evidence/crops', exist_ok=True)
out=f'evidence/crops/{label}.png'
pix.save(out)
print(out, pix.width, 'x', pix.height, f'(page {W}x{H}, clip={clip})')
