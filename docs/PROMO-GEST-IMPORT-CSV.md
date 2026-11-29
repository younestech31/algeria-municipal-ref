# PROMO-GEST P1-02 — candidate CSV adapter (production blocked)

This repository contains a deterministic **candidate-only** adapter for the
existing PROMO-GEST P1-02 7/6/6-column structural preflight. It is not an
operational import package.

## Why candidate-only

The current [2026.1 source advisory](../release-status.json) records an open
critical issue, `DAIRA-2026.1-001`, and blocks production use of the daira field.
The review concerns the 539 non-null JO-sourced daira assignments in that
release's extraction pipeline. The completed agent-level audit now documents
283 visual conflicts pending independent review and 256 candidate matches, with
no remaining `candidate_differs_from_published` or `unresolved_identity` entries
in this 539-assignment scope. These replace the earlier partial snapshot of
15 conflicts / 266 candidate differences / 252 matches / six unresolved identities;
they do not represent independent approval or legal-continuity acceptance.
The separate 125 unaccepted historical identity proposals and two code-unbound
names are outside this 539-field acceptance scope. The frozen release and source
outputs have not been silently rewritten by the review tooling.

A [portable blank review kit](DAIRA_REVIEW_EXPORT.md) can now be prepared for an
independent reviewer; preparing it does not mean it was delivered or reviewed.

The separate operational v3 export also contains 1,002 daira assignments from
a secondary/community source. They must not be presented as Official-Journal
facts or blanket legal validation. The 550 declared daira records / 549 observed
bilingual pairs remain distinct.

## Candidate structure

When explicitly requested, the adapter derives:

- `communes.csv`: 1,541 rows / seven columns. Four `push_chunk_*.json`
  payloads must match the canonical 16-column source export's seven-column
  projection exactly, row-for-row.
- `wilayas.csv`: 69 rows / six columns. The legacy JSON has a five-cell
  header but six values per data row; the adapter restores the
  `wilaya_ar_source` header and preserves all six values.
- `aliases.csv`: 151 rows / six columns. Reference FR/AR labels must match
  the historical labels at the exact commune code.

Run from the repository root:

```sh
python tools/export_promogest_import.py --candidate-only --output /path/to/new-candidate
```

The destination must not exist. The directory contains those three CSVs plus
`SOURCE-STATUS.json`, which records `CANDIDATE_ONLY_BLOCKED` and binds the
output to the currently open daira advisory. It intentionally lacks the
PROMO-GEST immutable package's `COMPLETE` marker and must not be passed to
the operator importer, staged in PostgreSQL, activated or served. The command
does not fetch Google Sheets or recover the missing historical 45-envelope
capture journal.

Blank seat markers remain unknown; no seat or missing daira is inferred.
There are no database, legal-approval, Google Sheets write or activation
operations in this tool.

Before any operational import, independently review the affected source
assignments and publish a reviewed successor with updated source evidence and
status advisory. Then reconcile that exact successor with the receiving
PROMO-GEST package-provenance contract and rerun the existing PG18 importer
tests against actual source bytes.
