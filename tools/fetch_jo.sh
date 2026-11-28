#!/bin/bash
# جلب أعداد الجريدة الرسمية الجزائرية من joradp.dz (خادم أمانة الحكومة)
# الاستعمال: ./fetch_jo.sh <A|F> <year> <num_padded_3> ...
# مثال: ./fetch_jo.sh A 2026 025  ->  data/raw/2026/A2026025.pdf
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LANGCODE="$1"; shift
YEAR="$1"; shift
for NUM in "$@"; do
  PAD=$(printf "%03d" "$((10#$NUM))")
  DIR="$ROOT/data/raw/$YEAR"
  mkdir -p "$DIR"
  OUT="$DIR/${LANGCODE}${YEAR}${PAD}.pdf"
  if [ -s "$OUT" ]; then echo "SKIP  $OUT ($(stat -c%s "$OUT") bytes)"; continue; fi
  URL="https://www.joradp.dz/FTP/${LANGCODE==F && echo jo-francais || echo jo-arabe}/$YEAR/${LANGCODE}${YEAR}${PAD}.pdf"
  URL="https://www.joradp.dz/FTP/jo-francais/$YEAR/F${YEAR}${PAD}.pdf"
  [ "$LANGCODE" = "A" ] && URL="https://www.joradp.dz/FTP/jo-arabe/$YEAR/A${YEAR}${PAD}.pdf"
  curl -sS --http1.1 --tlsv1.2 -A "$UA" -H "Accept: application/pdf,*/*" --max-time 120 -o "$OUT" "$URL"
  SZ=$(stat -c%s "$OUT" 2>/dev/null || echo 0)
  if [ "$SZ" -lt 20000 ]; then echo "FAIL  $OUT size=$SZ"; rm -f "$OUT"; else echo "OK    $OUT size=$SZ"; fi
done
