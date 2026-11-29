#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export deterministic PROMO-GEST 7/6/6-column CSV inputs from pinned payloads.

This is a format adapter, not a new source of truth. It verifies the commune
chunks against the canonical 16-column export, preserves the sixth Wilaya
source value (whose legacy JSON header omitted its label), and refuses drift.
It does not claim Google Sheets read-back or legal approval.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
import io
import json
import hashlib
import re
import shutil
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CANONICAL_HEADER = (
    "code", "wilaya_code", "wilaya_fr", "wilaya_ar", "wilaya_ar_source",
    "commune_fr", "commune_fr_2026", "commune_ar", "daira_fr", "daira_ar",
    "daira_source", "is_daira_seat", "first_legal_basis", "last_change_stage",
    "last_change_note", "alias_evidence",
)
COMMUNE_HEADER = (
    "code", "wilaya_code", "commune_fr", "commune_ar", "daira_fr", "daira_ar",
    "is_daira_seat",
)
WILAYA_HEADER = (
    "wilaya_code", "wilaya_fr", "wilaya_ar", "dairas", "communes",
    "wilaya_ar_source",
)
LEGACY_WILAYA_HEADER = WILAYA_HEADER[:-1]
SOURCE_STATUS_FILE = "SOURCE-STATUS.json"
ALIAS_HEADER = (
    "code", "ref_fr", "alias_fr_2026", "ref_ar", "repo_ar", "evidence",
)
EXPECTED_COMMUNES = 1541
EXPECTED_WILAYAS = 69
EXPECTED_ALIASES = 151
EXPECTED_DECLARED_DAIRAS = 550
ALLOWED_SEAT_MARKERS = {"", "نعم", "لا"}


class InvalidExport(ValueError):
    """Invalid source inputs; messages identify records, not cell contents."""


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames is None:
                raise InvalidExport(f"{path.name}: missing CSV header")
            return list(reader.fieldnames), list(reader)
    except (OSError, UnicodeError, csv.Error) as error:
        raise InvalidExport(f"{path.name}: cannot read a valid UTF-8 CSV") from error


def _read_json(path: Path):
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise InvalidExport(f"{path.name}: cannot read valid UTF-8 JSON") from error


def source_status(root: Path = ROOT) -> dict:
    """Bind this candidate export to the repository's open critical daira advisory."""
    advisory = _read_json(root / "release-status.json")
    manifest = _read_json(root / "releases/2026.1/manifest.json")
    reference = root / "releases/2026.1/reference.json"
    try:
        digest = hashlib.sha256(reference.read_bytes()).hexdigest()
    except OSError as error:
        raise InvalidExport("2026.1 frozen reference bytes are unavailable") from error

    if (advisory.get("version") != "2026.1"
            or manifest.get("version") != "2026.1"
            or digest != advisory.get("reference_sha256")
            or digest != manifest.get("reference_sha256")):
        raise InvalidExport("release-status advisory is not bound to the current immutable 2026.1 reference")
    critical = [
        issue for issue in advisory.get("issues", [])
        if issue.get("state") == "open" and issue.get("severity") == "critical"
    ]
    issue = next((item for item in critical if item.get("id") == "DAIRA-2026.1-001"), None)
    if (advisory.get("production_readiness") != "blocked"
            or "daira" not in advisory.get("affected_fields", [])
            or issue is None):
        raise InvalidExport("daira readiness status changed; a fresh independent source review is required")

    audit = _read_json(root / "analysis/daira-cell-audit/report.json")
    assignments = audit.get("assignments", [])
    if len(assignments) != 539:
        raise InvalidExport("daira audit scope differs from the pinned 539-assignment advisory")
    counts = Counter(item.get("status") for item in assignments)
    return {
        "schemaVersion": 1,
        "status": "CANDIDATE_ONLY_BLOCKED",
        "releaseVersion": "2026.1",
        "referenceSha256": digest,
        "productionReadiness": "blocked",
        "affectedFields": ["daira"],
        "criticalIssue": {
            "id": issue["id"],
            "state": issue["state"],
            "confirmedVisualConflicts": issue.get("confirmed_count"),
            "potentialAuditScope": issue.get("potential_scope"),
        },
        "cellAuditCounts": {
            "candidateDiffersFromPublished": counts["candidate_differs_from_published"],
            "candidateMatchesPublished": counts["candidate_matches_published"],
            "unresolvedIdentity": counts["unresolved_identity"],
            "visuallyDocumentedConflictIndependentReviewPending": counts[
                "visually_documented_conflict_independent_review_pending"
            ],
            "totalAssignmentsAudited": len(assignments),
        },
        "warning": "These CSVs are structural candidates only. Do not package, stage, activate, or serve the daira fields until an independently reviewed successor dataset closes DAIRA-2026.1-001.",
        "sourceReadback": "REPOSITORY_PAYLOADS_NOT_GOOGLE_SHEETS",
    }


def _cell(value: object, location: str, *, allow_blank: bool = False) -> str:
    if not isinstance(value, str):
        raise InvalidExport(f"{location}: expected a string cell")
    if value != value.strip():
        raise InvalidExport(f"{location}: surrounding whitespace is not permitted")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise InvalidExport(f"{location}: control character is not permitted")
    if not value and not allow_blank:
        raise InvalidExport(f"{location}: required cell is blank")
    return value


def _csv_bytes(header: tuple[str, ...], rows: list[list[str]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def build_exports(root: Path = ROOT) -> dict[str, bytes]:
    """Read pinned payloads and return CSV candidate bytes after checking the block advisory."""
    source_status(root)
    canonical_header, canonical = _read_csv(root / "output/reference_national_v3.csv")
    if tuple(canonical_header) != CANONICAL_HEADER:
        raise InvalidExport("reference_national_v3.csv: unexpected canonical header")

    expected_communes: list[list[str]] = []
    canonical_by_code: dict[str, dict[str, str]] = {}
    wilaya_counts: dict[str, int] = {}
    daira_pairs: dict[str, set[tuple[str, str]]] = {}
    fr_to_ar: dict[tuple[str, str], str] = {}
    ar_to_fr: dict[tuple[str, str], str] = {}

    for number, source in enumerate(canonical, start=2):
        for key in CANONICAL_HEADER:
            _cell(source[key], f"canonical row {number} / {key}",
                  allow_blank=(key in {"is_daira_seat", "last_change_note", "alias_evidence"}))
        code, parent = source["code"], source["wilaya_code"]
        if not re.fullmatch(r"[0-9]{4}", code):
            raise InvalidExport(f"canonical row {number}: invalid commune code")
        if not re.fullmatch(r"[0-9]{2}", parent) or code[:2] != parent:
            raise InvalidExport(f"canonical row {number}: parent code mismatch")
        if code in canonical_by_code:
            raise InvalidExport(f"canonical row {number}: duplicate commune code")
        if source["is_daira_seat"] not in ALLOWED_SEAT_MARKERS:
            raise InvalidExport(f"canonical row {number}: unsupported seat marker")

        french_key = (parent, source["daira_fr"])
        arabic_key = (parent, source["daira_ar"])
        if french_key in fr_to_ar and fr_to_ar[french_key] != source["daira_ar"]:
            raise InvalidExport(f"canonical row {number}: inconsistent French/Arabic daira pair")
        if arabic_key in ar_to_fr and ar_to_fr[arabic_key] != source["daira_fr"]:
            raise InvalidExport(f"canonical row {number}: inconsistent Arabic/French daira pair")
        fr_to_ar[french_key] = source["daira_ar"]
        ar_to_fr[arabic_key] = source["daira_fr"]
        wilaya_counts[parent] = wilaya_counts.get(parent, 0) + 1
        daira_pairs.setdefault(parent, set()).add((source["daira_fr"], source["daira_ar"]))
        canonical_by_code[code] = source
        expected_communes.append([
            code, parent, source["commune_fr"], source["commune_ar"],
            source["daira_fr"], source["daira_ar"], source["is_daira_seat"],
        ])

    if len(canonical) != EXPECTED_COMMUNES or len(canonical_by_code) != EXPECTED_COMMUNES:
        raise InvalidExport("canonical source: expected 1541 unique commune rows")
    expected_wilaya_codes = {f"{number:02d}" for number in range(1, 70)}
    if set(wilaya_counts) != expected_wilaya_codes:
        raise InvalidExport("canonical source: expected Wilaya system codes 01 through 69")

    # The chunks are the transport payload. Reconcile them byte-decoded and row-for-row
    # against the exact seven-column projection of the canonical 16-column CSV.
    chunks: list[list] = []
    for index in range(4):
        path = root / f"output/push_chunk_{index}.json"
        value = _read_json(path)
        if not isinstance(value, list):
            raise InvalidExport(f"{path.name}: expected an array")
        chunks.append(value)
    first = chunks[0]
    if not first or first[0] != list(COMMUNE_HEADER):
        raise InvalidExport("push_chunk_0.json: unexpected seven-column header")
    push_rows = first[1:] + [row for chunk in chunks[1:] for row in chunk]
    if push_rows != expected_communes:
        raise InvalidExport("commune push chunks differ from the canonical seven-column projection")
    if len(push_rows) != EXPECTED_COMMUNES:
        raise InvalidExport("commune push chunks: expected exactly 1541 data rows")

    wilaya_payload = _read_json(root / "output/push_wilayas.json")
    if not isinstance(wilaya_payload, list) or len(wilaya_payload) != EXPECTED_WILAYAS + 1:
        raise InvalidExport("push_wilayas.json: expected header plus 69 data rows")
    if wilaya_payload[0] != list(LEGACY_WILAYA_HEADER):
        raise InvalidExport("push_wilayas.json: unexpected legacy five-column header")
    wilaya_rows: list[list[str]] = []
    declared_dairas = 0
    for number, row in enumerate(wilaya_payload[1:], start=2):
        if not isinstance(row, list) or len(row) != 6:
            raise InvalidExport(f"push_wilayas.json row {number}: expected six values")
        code, fr, ar, dairas, communes, ar_source = row
        if (not isinstance(code, str) or not re.fullmatch(r"[0-9]{2}", code)
                or not isinstance(dairas, int) or isinstance(dairas, bool)
                or not isinstance(communes, int) or isinstance(communes, bool)):
            raise InvalidExport(f"push_wilayas.json row {number}: invalid codes/count types")
        for key, value in (("wilaya_fr", fr), ("wilaya_ar", ar), ("wilaya_ar_source", ar_source)):
            _cell(value, f"push_wilayas.json row {number} / {key}")
        if code not in expected_wilaya_codes or code in {item[0] for item in wilaya_rows}:
            raise InvalidExport(f"push_wilayas.json row {number}: unknown or duplicate Wilaya code")
        if communes != wilaya_counts.get(code):
            raise InvalidExport(f"push_wilayas.json row {number}: commune count differs from canonical children")
        canonical_wilaya = next(row for row in canonical if row["wilaya_code"] == code)
        if (fr, ar, ar_source) != (
            canonical_wilaya["wilaya_fr"], canonical_wilaya["wilaya_ar"],
            canonical_wilaya["wilaya_ar_source"],
        ):
            raise InvalidExport(f"push_wilayas.json row {number}: bilingual name/source differs from canonical export")
        observed = len(daira_pairs.get(code, set()))
        if observed > dairas:
            raise InvalidExport(f"push_wilayas.json row {number}: observed dairas exceed declared count")
        declared_dairas += dairas
        wilaya_rows.append([code, fr, ar, str(dairas), str(communes), ar_source])

    if {row[0] for row in wilaya_rows} != expected_wilaya_codes:
        raise InvalidExport("push_wilayas.json: missing Wilaya code")
    observed_dairas = sum(len(values) for values in daira_pairs.values())
    if declared_dairas != EXPECTED_DECLARED_DAIRAS or observed_dairas not in (549, 550):
        raise InvalidExport("daira totals differ from the accepted 550 declared / 549-or-550 observed profile")

    alias_payload = _read_json(root / "output/push_aliases.json")
    if not isinstance(alias_payload, list) or len(alias_payload) != EXPECTED_ALIASES + 1:
        raise InvalidExport("push_aliases.json: expected header plus 151 data rows")
    if alias_payload[0] != list(ALIAS_HEADER):
        raise InvalidExport("push_aliases.json: unexpected six-column header")
    alias_rows: list[list[str]] = []
    alias_codes = set()
    for number, row in enumerate(alias_payload[1:], start=2):
        if not isinstance(row, list) or len(row) != 6:
            raise InvalidExport(f"push_aliases.json row {number}: expected six values")
        code, ref_fr, alias_fr, ref_ar, repo_ar, evidence = row
        canonical_row = canonical_by_code.get(code) if isinstance(code, str) else None
        if canonical_row is None or code in alias_codes:
            raise InvalidExport(f"push_aliases.json row {number}: unknown or duplicate commune code")
        for key, value in zip(ALIAS_HEADER, row, strict=True):
            _cell(value, f"push_aliases.json row {number} / {key}")
        if ref_fr != canonical_row["commune_fr"] or ref_ar != canonical_row["commune_ar"]:
            raise InvalidExport(f"push_aliases.json row {number}: reference labels differ from canonical historical labels")
        alias_codes.add(code)
        alias_rows.append([code, ref_fr, alias_fr, ref_ar, repo_ar, evidence])

    if len(alias_codes) != EXPECTED_ALIASES:
        raise InvalidExport("push_aliases.json: expected 151 distinct aliases")

    return {
        "communes.csv": _csv_bytes(COMMUNE_HEADER, expected_communes),
        "wilayas.csv": _csv_bytes(WILAYA_HEADER, wilaya_rows),
        "aliases.csv": _csv_bytes(ALIAS_HEADER, alias_rows),
    }


def write_exports(exports: dict[str, bytes], output: Path, status: dict) -> None:
    """Write to a new directory only; never overwrite an earlier operator export."""
    output.mkdir(parents=False, exist_ok=False)
    complete = False
    try:
        for name in ("communes.csv", "wilayas.csv", "aliases.csv"):
            raw = exports[name]
            with (output / name).open("xb") as stream:
                stream.write(raw)
                stream.flush()
        status_raw = (json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with (output / SOURCE_STATUS_FILE).open("xb") as stream:
            stream.write(status_raw)
            stream.flush()
        complete = True
    finally:
        if not complete:
            shutil.rmtree(output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="new, non-existing directory for candidate CSVs and a blocking source-status marker")
    parser.add_argument("--candidate-only", action="store_true",
                        help="required acknowledgement: output remains blocked and is NOT an import package")
    args = parser.parse_args(argv)
    try:
        if not args.candidate_only:
            raise InvalidExport("source daira readiness is blocked; pass --candidate-only only for offline review outputs")
        status = source_status()
        exports = build_exports()
        write_exports(exports, args.output, status)
        commune_rows = list(csv.DictReader(io.StringIO(exports["communes.csv"].decode("utf-8"))))
        observed_pairs = len({(row["wilaya_code"], row["daira_fr"], row["daira_ar"])
                              for row in commune_rows})
        print(json.dumps({
            "status": "CANDIDATE_ONLY_BLOCKED",
            "outputs": {name: {"bytes": len(raw)} for name, raw in exports.items()},
            "communes": EXPECTED_COMMUNES,
            "wilayas": EXPECTED_WILAYAS,
            "aliases": EXPECTED_ALIASES,
            "declaredDairas": EXPECTED_DECLARED_DAIRAS,
            "observedDairaPairs": observed_pairs,
            "sourceReadback": "REPOSITORY_PAYLOADS_NOT_GOOGLE_SHEETS",
            "sourceStatusFile": SOURCE_STATUS_FILE,
            "productionReadiness": "blocked",
        }, ensure_ascii=False, indent=2))
        return 0
    except (InvalidExport, OSError) as error:
        print(json.dumps({"status": "REJECTED", "reason": str(error)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
