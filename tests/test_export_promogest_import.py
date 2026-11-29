import csv
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "export_promogest_import", ROOT / "tools" / "export_promogest_import.py"
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class PromoGestImportExportTests(unittest.TestCase):
    def test_source_advisory_keeps_daira_release_blocked(self):
        status = module.source_status(ROOT)
        self.assertEqual(status["status"], "CANDIDATE_ONLY_BLOCKED")
        self.assertEqual(status["productionReadiness"], "blocked")
        self.assertEqual(status["criticalIssue"]["id"], "DAIRA-2026.1-001")
        critical_issue = status["criticalIssue"]
        review_report = json.loads(
            (ROOT / "validation" / "daira-review" / "report.json").read_text(encoding="utf-8")
        )
        self.assertEqual(critical_issue["confirmedVisualConflicts"], 283)
        self.assertEqual(critical_issue["confirmedVisualConflicts"], review_report["issues"][0]["confirmed_count"])
        self.assertEqual(critical_issue["state"], "open")
        self.assertFalse(review_report["coverage"]["independent_review_completed"])
        self.assertEqual(review_report["current_grade_promotions"], 0)
        self.assertEqual(status["cellAuditCounts"]["totalAssignmentsAudited"], 539)
        self.assertEqual(status["cellAuditCounts"]["candidateDiffersFromPublished"], 266)
        self.assertEqual(status["cellAuditCounts"]["candidateMatchesPublished"], 252)
        self.assertEqual(status["cellAuditCounts"]["unresolvedIdentity"], 6)

    def test_exact_three_csv_contract_and_counts(self):
        exports = module.build_exports(ROOT)
        self.assertEqual(set(exports), {"communes.csv", "wilayas.csv", "aliases.csv"})

        communes = list(csv.reader(io.StringIO(exports["communes.csv"].decode("utf-8"))))
        wilayas = list(csv.reader(io.StringIO(exports["wilayas.csv"].decode("utf-8"))))
        aliases = list(csv.reader(io.StringIO(exports["aliases.csv"].decode("utf-8"))))

        self.assertEqual(communes[0], list(module.COMMUNE_HEADER))
        self.assertEqual(len(communes) - 1, 1541)
        self.assertEqual(len({row[0] for row in communes[1:]}), 1541)
        self.assertEqual(wilayas[0], list(module.WILAYA_HEADER))
        self.assertEqual(len(wilayas) - 1, 69)
        self.assertTrue(all(len(row) == 6 for row in wilayas[1:]))
        self.assertEqual(sum(int(row[3]) for row in wilayas[1:]), 550)
        self.assertEqual(aliases[0], list(module.ALIAS_HEADER))
        self.assertEqual(len(aliases) - 1, 151)
        self.assertEqual(len({row[0] for row in aliases[1:]}), 151)

    def test_unknown_seats_stay_blank_and_no_daira_is_invented(self):
        exports = module.build_exports(ROOT)
        communes = list(csv.DictReader(io.StringIO(exports["communes.csv"].decode("utf-8"))))
        markers = [row["is_daira_seat"] for row in communes]
        self.assertEqual(sum(value == "نعم" for value in markers), 504)
        self.assertEqual(sum(value == "" for value in markers), 1037)
        self.assertEqual(sum(value == "لا" for value in markers), 0)
        pairs = {(row["wilaya_code"], row["daira_fr"], row["daira_ar"]) for row in communes}
        self.assertEqual(len(pairs), 549)

    def test_wilaya_arabic_source_is_preserved_in_the_sixth_column(self):
        exports = module.build_exports(ROOT)
        rows = list(csv.DictReader(io.StringIO(exports["wilayas.csv"].decode("utf-8"))))
        self.assertEqual(rows[0]["wilaya_ar_source"], "ملحق عربي (21-198)")
        self.assertTrue(all(row["wilaya_ar_source"].strip() for row in rows))

    def test_deterministic_bytes(self):
        first = module.build_exports(ROOT)
        second = module.build_exports(ROOT)
        self.assertEqual(first, second)

    def test_candidate_write_always_carries_non_importable_status_marker(self):
        exports = module.build_exports(ROOT)
        status = module.source_status(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "new-candidate"
            module.write_exports(exports, target, status)
            self.assertEqual(
                {path.name for path in target.iterdir()},
                {"communes.csv", "wilayas.csv", "aliases.csv", module.SOURCE_STATUS_FILE},
            )
            marker = json.loads((target / module.SOURCE_STATUS_FILE).read_text(encoding="utf-8"))
            self.assertEqual(marker["status"], "CANDIDATE_ONLY_BLOCKED")
            self.assertEqual(marker["productionReadiness"], "blocked")
            with self.assertRaises(FileExistsError):
                module.write_exports(exports, target, status)

    def test_cli_requires_explicit_candidate_only_acknowledgement(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "not-created"
            self.assertEqual(module.main(["--output", str(target)]), 2)
            self.assertFalse(target.exists())

    def test_changed_source_rows_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "output", root / "output")
            shutil.copytree(ROOT / "releases", root / "releases")
            shutil.copy2(ROOT / "release-status.json", root / "release-status.json")
            (root / "analysis").mkdir()
            shutil.copytree(ROOT / "analysis/daira-cell-audit", root / "analysis/daira-cell-audit")
            chunk = root / "output/push_chunk_1.json"
            payload = json.loads(chunk.read_text(encoding="utf-8"))
            payload[0][2] = "DRIFTED"
            chunk.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(module.InvalidExport):
                module.build_exports(root)


if __name__ == "__main__":
    unittest.main()
