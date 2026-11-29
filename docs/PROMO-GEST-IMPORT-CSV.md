# PROMO-GEST operational-reference CSV adapter

This repository contains a deterministic adapter for the existing PROMO-GEST
P1-02 operator preflight. It writes the three UTF-8 CSV inputs expected by that
preflight:

- `communes.csv`: 1,541 rows and seven columns, sourced from the four checked-in
  `output/push_chunk_0..3.json` payloads and reconciled exactly against the
  seven-column projection of `output/reference_national_v3.csv`.
- `wilayas.csv`: 69 rows and six columns. The checked-in legacy
  `output/push_wilayas.json` header names only five columns although each
  data row contains six values; the adapter repairs the header to include
  `wilaya_ar_source` and preserves that sixth value.
- `aliases.csv`: 151 rows and six columns, with each reference FR/AR name
  checked against the historical name on the matching commune code.

Run from the repository root:

```sh
python tools/export_promogest_import.py --output /path/to/new-empty-output
```

The destination must not exist. The command never replaces prior output. Its
result is a set of structural CSV exports, not a signed source package, legal
approval, Google Sheets read-back, PostgreSQL import or activation receipt.
It preserves all blank seat markers as unknown and retains the declared 550
daira count separately from the 549 observed bilingual daira-name pairs.
It does not synthesize the empty Silet Abalessa daira row or infer unresolved
seats.

The source composition remains mixed: 142 daira records derive from JO 52/2026,
68 from JO 38/2021, and 340 from the secondary/community algerie-decoupage
layer. Do not describe all 550 as official-journal source records or as
independently legally reviewed.
