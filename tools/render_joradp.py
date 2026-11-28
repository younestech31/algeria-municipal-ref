#!/usr/bin/env python3
# قصاصة من مسح joradp الرسمي (سند: data/raw/1985/F1985044.pdf)
import sys, os
import pymupdf
PDF='data/raw/1985/F1985044.pdf'
pno=int(sys.argv[1]); py0=float(sys.argv[2]); py1=float(sys.argv[3])
x0=float(sys.argv[4]); x1=float(sys.argv[5]); label=sys.argv[6]
zoom=float(sys.argv[7]) if len(sys.argv)>7 else 4.0
doc=pymupdf.open(PDF); page=doc[pno-1]
W,H=page.rect.width, page.rect.height
clip=pymupdf.Rect(max(0,x0), max(0,H-py1), min(W,x1), min(H,H-py0))
pix=page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom), clip=clip)
os.makedirs('evidence/crops', exist_ok=True)
out=f'evidence/crops/{label}.png'; pix.save(out)
print(out, pix.width,'x',pix.height, f'(page {W:.0f}x{H:.0f}, clip={clip})')
