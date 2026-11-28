import copy
import csv
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


build = module('build_release')
diff = module('diff_releases')


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = build.Builder().build()
        cls.reference = json.loads(cls.files['reference.json'])
        cls.arabic = json.loads(cls.files['arabic-provenance.json'])
        cls.audit = json.loads(cls.files['audit.json'])
        cls.manifest = json.loads(cls.files['manifest.json'])
        cls.schema = json.loads(cls.files['reference.schema.json'])
        cls.ar_schema = json.loads(cls.files['arabic-provenance.schema.json'])
        cls.validator = Draft202012Validator(cls.schema)
        cls.legacy = json.loads((ROOT / 'extraction/reference_state_v3.json').read_text())

    def test_schemas(self):
        for schema, data in ((self.schema, self.reference), (self.ar_schema, self.arabic)):
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema).validate(data)

    def test_communes_codes_and_coverage(self):
        communes = self.reference['communes']
        self.assertEqual(set(communes), set(self.legacy['state']))
        self.assertEqual(len(communes), 1541)
        self.assertEqual({r['wilaya_code']['value'] for r in communes.values()},
                         {f'{n:02d}' for n in range(1, 70)})
        self.assertNotIn('1600', communes)
        counts = self.reference['counts']
        self.assertEqual(counts['communes_with_jo_daira'], 539)
        self.assertEqual(counts['communes_without_jo_daira'], 1002)
        self.assertEqual(counts['reconstructed_dairas'], 550)
        source_keys = set(json.loads(self.files['sources.json'])['sources'])
        for code, record in communes.items():
            self.assertEqual(code, record['code']['value'])
            self.assertEqual(code[:2], record['wilaya_code']['value'])
            self.assertEqual(len(record['history']), 4)
            for key in ('code', 'wilaya_code', 'name_fr', 'daira'):
                field = record[key]
                if field is None:
                    continue
                self.assertEqual(field['grade'], 'jo')
                for basis in field['basis']:
                    self.assertEqual(basis['kind'], 'gazette')
                    self.assertIn(Path(basis['file']).name, source_keys)
                    self.assertIn(basis['page'], basis['pages']) if basis['page'] else self.assertEqual(basis['page_scope'], 'annex_range')
            self.assertNotIn('name_ar', record)
            self.assertNotIn('alias_fr_2026', record)

    def test_history_is_a_provenanced_chain(self):
        for code, record in self.reference['communes'].items():
            history = record['history']
            self.assertEqual([e['year'] for e in history], [1985, 1998, 2021, 2026])
            self.assertEqual(history[0]['code']['value'], self.legacy['state'][code]['history'][0]['code'])
            self.assertEqual(history[-1]['code'], record['code'])
            self.assertEqual(history[-1]['name_fr'], record['name_fr'])
            for previous, event in zip(history, history[1:]):
                if event['mode'] == 'carried_forward':
                    for key in ('code', 'wilaya_code', 'name_fr'):
                        self.assertEqual(previous[key], event[key])
                self.assertTrue(event['amending_basis'])
        # Explicit recoding, not treating the present code as an eternal identity.
        self.assertEqual(self.reference['communes']['6907']['history'][0]['code']['value'], '3219')

    def test_arabic_provenance_complete_and_honest(self):
        names = self.arabic['names']
        self.assertEqual(set(names), set(self.reference['communes']))
        self.assertEqual(dict(Counter(n['grade'] for n in names.values())),
                         {'jo': 682, 'jo_alias': 1, 'secondary': 858})
        for code, ar in names.items():
            self.assertEqual(ar['value'], self.legacy['state'][code]['name_ar'])
            self.assertEqual(ar['source_label'], self.legacy['state'][code]['name_ar_src'])
            if ar['grade'] == 'secondary':
                self.assertEqual(ar['source_label'], 'riadh2002 (ثانوي)')
                self.assertEqual(ar['basis'][0]['kind'], 'secondary')
            if ar['grade'] == 'jo':
                self.assertEqual(ar['value'], ar['printed_value'])
        self.assertEqual(names['4241']['grade'], 'jo_alias')
        self.assertNotEqual(names['4241']['value'], names['4241']['printed_value'])
        self.assertTrue(names['4241']['note'])

    def test_secondary_dairas_and_aliases_are_not_promoted(self):
        exclusions = self.audit['excluded_fields']
        self.assertEqual(sum('daira' in r for r in exclusions.values()), 1002)
        self.assertEqual(sum('name_fr_alias' in r for r in exclusions.values()), 151)
        for code, legacy in self.legacy['state'].items():
            record = self.reference['communes'][code]
            if legacy['daira']['source'].startswith('DE '):
                self.assertEqual(record['daira']['value'], legacy['daira']['daira_fr'])
            else:
                self.assertIsNone(record['daira'])
                self.assertEqual(exclusions[code]['daira']['grade'], 'secondary')
            if 'name_fr_alias' in exclusions.get(code, {}):
                self.assertEqual(exclusions[code]['name_fr_alias']['grade'], 'jo_alias')
        self.assertEqual(self.audit['daira_counts']['reconstruction'], 550)
        self.assertEqual(self.audit['daira_counts']['glama_claim'], 553)
        self.assertEqual(self.audit['daira_counts']['repo_csv_claim'], 545)
        self.assertEqual({d['wilaya'] for d in self.audit['daira_discrepancies']}, {'30', '33', '55', '58'})
        self.assertFalse(self.audit['reported_wilaya_discrepancy']['resolved'])

    def test_literal_name_differences_are_visible(self):
        expected = {code for code, r in self.reference['communes'].items()
                    if r['name_fr']['value'] != self.legacy['state'][code]['name']}
        self.assertEqual(expected, {d['code'] for d in self.audit['literal_name_changes_from_v3']})
        self.assertEqual(len(expected), 25)

    def test_csv_is_an_exact_projection_with_row_citations(self):
        rows = list(csv.DictReader(io.StringIO(self.files['communes.csv'].decode('utf-8'))))
        self.assertEqual(len(rows), 1541)
        self.assertEqual(rows[0]['code'], '0101')
        for row in rows:
            record = self.reference['communes'][row['code']]
            self.assertEqual(row['disclaimer'], build.DISCLAIMER)
            self.assertEqual(row['version'], build.VERSION)
            for key in ('code', 'wilaya_code', 'name_fr', 'daira'):
                field = record[key]
                self.assertEqual(row[key], field['value'] if field else '')
                self.assertEqual(json.loads(row[key + '_basis']) if field else row[key + '_basis'],
                                 field['basis'] if field else '')

    def test_manifests_hashes_sources_and_no_pdf_payload(self):
        for filename, digest in self.manifest['files'].items():
            self.assertEqual(hashlib.sha256(self.files[filename]).hexdigest(), digest)
        self.assertEqual(hashlib.sha256(self.files['reference.json']).hexdigest(),
                         self.manifest['reference_sha256'])
        for path, digest in (self.manifest['inputs'] | self.manifest['source_pdfs']).items():
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), digest)
        for line in self.files['SHA256SUMS'].decode().splitlines():
            digest, filename = line.split('  ', 1)
            self.assertEqual(hashlib.sha256(self.files[filename]).hexdigest(), digest)
        self.assertFalse(any(name.endswith('.pdf') for name in self.files))
        self.assertEqual(set(self.files), {p.name for p in (ROOT / 'releases/2026.1').iterdir()})

    def test_deterministic_and_checked_in(self):
        self.assertEqual(build.Builder().build(), self.files)
        build.publish(self.files, ROOT / 'releases/2026.1', check=True)

    def test_immutable_release_refuses_content_changes_and_check_never_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / 'release'
            with self.assertRaisesRegex(ValueError, 'Missing release'):
                build.publish({'sample': b'a'}, dest, check=True)
            self.assertFalse(dest.exists())
            build.publish({'sample': b'a'}, dest)
            build.publish({'sample': b'a'}, dest)
            with self.assertRaisesRegex(ValueError, 'Immutable release differs'):
                build.publish({'sample': b'b'}, dest)
            self.assertEqual((dest / 'sample').read_bytes(), b'a')

    def test_schema_rejects_secondary_alias_fields_and_unknown_properties(self):
        for bad in ('secondary', 'jo_alias'):
            data = copy.deepcopy(self.reference)
            data['communes']['0101']['name_fr']['grade'] = bad
            self.assertFalse(self.validator.is_valid(data))
        data = copy.deepcopy(self.reference)
        data['communes']['0101']['name_ar'] = {'value': 'أدرار', 'grade': 'secondary', 'basis': []}
        self.assertFalse(self.validator.is_valid(data))
        data = copy.deepcopy(self.reference)
        data['communes']['0101']['history'].reverse()
        self.assertFalse(self.validator.is_valid(data))
        data = copy.deepcopy(self.reference)
        data['communes']['0101']['name_fr']['basis'] = []
        self.assertFalse(self.validator.is_valid(data))

    def test_diff_handles_field_changes_additions_removals_and_pointers(self):
        old = {'a': {'value': 'old'}, 'gone': 1, 'a/b': ['x']}
        new = {'a': {'value': 'new'}, 'added': 2, 'a/b': ['y']}
        result = diff.changes(old, new)
        self.assertIn({'op': 'replace', 'path': '/a/value', 'old': 'old', 'new': 'new'}, result)
        self.assertIn({'op': 'replace', 'path': '/a~1b/0', 'old': 'x', 'new': 'y'}, result)
        self.assertIn({'op': 'remove', 'path': '/gone', 'old': 1}, result)
        self.assertIn({'op': 'add', 'path': '/added', 'new': 2}, result)
        self.assertEqual(diff.changes(old, old), [])
        manifest, reference = diff.load_release(ROOT / 'releases/2026.1')
        self.assertEqual(reference, self.reference)
        self.assertEqual(manifest, self.manifest)


if __name__ == '__main__':
    unittest.main()
