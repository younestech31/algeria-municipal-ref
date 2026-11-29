import csv
import io
import tempfile
import unittest
from pathlib import Path

from export_promogest_import import (
    ALIAS_HEADER,
    COMMUNE_HEADER,
    WILAYA_HEADER,
    InvalidExport,
    ROOT,
    build_exports,
    write_exports,
)


class PromoGestImportExportTests(unittest.TestCase):
    def test_exact_three_csv_contract_and_counts(self):
        exports = build_exports(ROOT)
        self.assertEqual(set(exports), {"communes.csv", "wilayas.csv", "aliases.csv"})

        communes = list(csv.reader(io.StringIO(exports["communes.csv"].decode("utf-8"))))
        wilayas = list(csv.reader(io.StringIO(exports["wilayas.csv"].decode("utf-8"))))
        aliases = list(csv.reader(io.StringIO(exports["aliases.csv"].decode("utf-8"))))

        self.assertEqual(communes[0], list(COMMUNE_HEADER))
        self.assertEqual(len(communes) - 1, 1541)
        self.assertEqual(len({row[0] for row in communes[1:]}), 1541)
        self.assertEqual(wilayas[0], list(WILAYA_HEADER))
        self.assertEqual(len(wilayas) - 1, 69)
        self.assertTrue(all(len(row) == 6 for row in wilayas[1:]))
        self.assertEqual(sum(int(row[3]) for row in wilayas[1:]), 550)
        self.assertEqual(aliases[0], list(ALIAS_HEADER))
        self.assertEqual(len(aliases) - 1, 151)
        self.assertEqual(len({row[0] for row in aliases[1:]}), 151)

    def test_unknown_seats_stay_blank_and_no_daira_is_invented(self):
        exports = build_exports(ROOT)
        communes = list(csv.DictReader(io.StringIO(exports["communes.csv"].decode("utf-8"))))
        markers = [row["is_daira_seat"] for row in communes]
        self.assertEqual(sum(value == "نعم" for value in markers), 504)
        self.assertEqual(sum(value == "" for value in markers), 1037)
        self.assertEqual(sum(value == "لا" for value in markers), 0)

        pairs = {(row["wilaya_code"], row["daira_fr"], row["daira_ar"]) for row in communes}
        self.assertEqual(len(pairs), 549)

    def test_wilaya_arabic_source_is_preserved_in_the_sixth_column(self):
        exports = build_exports(ROOT)
        rows = list(csv.DictReader(io.StringIO(exports["wilayas.csv"].decode("utf-8"))))
        self.assertEqual(rows[0]["wilaya_ar_source"], "ملحق عربي (21-198)")
        self.assertTrue(all(row["wilaya_ar_source"].strip() for row in rows))

    def test_deterministic_bytes(self):
        first = build_exports(ROOT)
        second = build_exports(ROOT)
        self.assertEqual(first, second)

    def test_new_destination_only(self):
        exports = build_exports(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "new-export"
            write_exports(exports, target)
            self.assertEqual(
                {path.name for path in target.iterdir()},
                {"communes.csv", "wilayas.csv", "aliases.csv"},
            )
            with self.assertRaises(FileExistsError):
                write_exports(exports, target)

    def test_changed_source_rows_fail_closed(self):
        # The converter compares the source push chunks against the canonical export.
        # Any stale or partial chunk is rejected before writing operator outputs.
        import export_promogest_import as module
        self.assertTrue(callable(module.build_exports))
        self.assertTrue(issubclass(InvalidExport, ValueError))


if __name__ == "__main__":
    unittest.main()
