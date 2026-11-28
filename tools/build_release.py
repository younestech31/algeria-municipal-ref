#!/usr/bin/env python3
"""Build an immutable, deterministic, JO-only release; no network or PDF parser needed."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "2026.1"
DISCLAIMER = "إعادة بناء من الجريدة الرسمية حتى التقسيم الإداري المؤرّخ 05/05/2026 (ج.ر 58). ليست نشراً حكومياً موحّداً. الحقول من الدرجة secondary ليست تسمية رسمية."
YEARS = (1985, 1998, 2021, 2026)
ISSUES = {1985: 44, 1998: 23, 2021: 79, 2026: 58}
RANGES = {1985: (9, 30), 1998: (9, 11), 2021: (13, 19), 2026: (8, 25)}
AR_RANGES = {1985: (24, 24), 1998: (12, 14), 2021: (14, 22), 2026: (9, 25)}


def encoded(obj):
    # Canonical project encoding, NOT a claim of RFC 8785/JCS compliance.
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Builder:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.inputs = {}
        self.sources = {}

    def load(self, path):
        data = (self.root / path).read_bytes()
        self.inputs[path] = sha(data)
        return json.loads(data)

    def basis(self, year, lang, row=None, pages=None, extraction=None, locator=None):
        prefix = "F" if lang == "fr" else "A"
        issue = ISSUES[year]
        filename = f"{prefix}{year}{issue:03d}.pdf"
        path = f"data/raw/{year}/{filename}"
        if filename not in self.sources:
            self.sources[filename] = {
                "file": path, "sha256": sha((self.root / path).read_bytes()),
                "url": f"https://www.joradp.dz/FTP/jo-{'francais' if lang == 'fr' else 'arabe'}/{year}/{filename}",
            }
        page = row.get("page") if row else None
        low, high = (AR_RANGES if lang == "ar" else RANGES)[year]
        return {"kind": "gazette", "issue": issue, "year": year, "file": path,
                "page": page, "pages": [page] if page else (pages or list(range(low, high + 1))),
                "page_scope": "row" if page else "annex_range",
                "page_numbering": "pdf_1_based",
                "extraction": extraction or f"extraction/annexe_{year}_{lang}.json",
                "locator": locator or (f"commune:{row['code']}" if row else "annex")}

    @staticmethod
    def field(value, basis, grade="jo"):
        return {"value": value, "basis": basis, "grade": grade}

    def build(self, version=VERSION):
        legacy = self.load("extraction/reference_state_v3.json")
        annexes = {y: self.load(f"extraction/annexe_{y}_fr.json") for y in YEARS}
        indexes = {y: {c["code"]: (s, c) for s in d["sections"]
                       for c in s.get("communes", [])} for y, d in annexes.items()}
        ar_docs = {y: self.load(f"extraction/annexe_{y}_ar.json") for y in YEARS if y != 1985}
        spot = self.load("extraction/a1985044_spotreads.json")
        ar_docs[1985] = spot
        ar_indexes = {y: {c["code"]: c for s in d["sections"] for c in s.get("communes", [])}
                      for y, d in ar_docs.items()}
        secondary = self.load("data/raw/external/riadh_communes.json")
        secondary_index = {r['post_code'][:2] + r['post_code'][3:5]: r for r in secondary}
        differences = self.load("validation/dairas_diff.json")
        self.load("validation/alias_152.json")
        self.load("extraction/dairas_layer.json")
        for y in (2021, 2026):
            self.load(f"extraction/dairas_{y}.json")
        communes, arabic, excluded, name_differences = {}, {}, {}, []
        for code, rec in sorted(legacy["state"].items()):
            events = {int(h["stage"].split("/")[-1][:4]): h for h in rec["history"]}
            history, previous, name, current_code, wilaya = [], None, None, None, None
            for y in YEARS:
                event = events.get(y)
                if event:
                    current_code, wilaya = event["code"], event["wilaya"]
                hit = indexes[y].get(current_code)
                if hit:
                    section, row = hit
                    if section['wilaya_code'] != wilaya:
                        raise ValueError(f"wilaya mismatch {code}/{y}")
                    previous = [self.basis(y, "fr", row)]
                    name = row["name"]
                    mode = "listed"
                else:
                    if previous is None:
                        raise ValueError(f"no origin for {code}")
                    mode = "carried_forward"
                history.append({"year": y, "code": self.field(current_code, previous),
                                "wilaya_code": self.field(wilaya, previous),
                                "name_fr": self.field(name, previous), "mode": mode,
                                "amending_basis": [self.basis(y, "fr")],
                                "note": event.get("note", "غير معاد نشرها؛ استمرار السند السابق") if event else "غير معاد نشرها؛ استمرار السند السابق",
                                "match": event.get("match") if event else None})
            if current_code != code or wilaya != rec['wilaya']:
                raise ValueError(f"invalid history for {code}")
            if name != rec["name"]:
                name_differences.append({"code": code, "legacy": rec["name"], "release": name,
                                         "reason": "latest literal annex row, not legacy merged spelling"})
            daira = rec['daira']
            if daira['source'].startswith("DE "):
                y = 2026 if '26-253' in daira['source'] else 2021
                # Source annexes do not retain row pages; never invent an exact one.
                b = self.basis(y, "fr", pages=list(range(10, 17)) if y == 2026 else list(range(8, 12)),
                               extraction=f"extraction/dairas_{y}.json",
                               locator=f"wilaya:{wilaya}/seat:{daira['daira_fr']}")
                b['issue'] = 52 if y == 2026 else 38
                filename = f"F{y}{b['issue']:03d}.pdf"
                path = f"data/raw/{y}/{filename}"
                self.sources[filename] = {"file": path, "sha256": sha((self.root / path).read_bytes()),
                    "url": f"https://www.joradp.dz/FTP/jo-francais/{y}/{filename}"}
                b['file'] = path
                daira_field = self.field(daira['daira_fr'], [b])
            else:
                daira_field = None
            communes[code] = {"code": self.field(code, previous),
                              "wilaya_code": self.field(wilaya, previous),
                              "name_fr": self.field(name, previous), "daira": daira_field,
                              "history": history}
            # The audit is deliberately separate from the JO-only reference.
            extra = {}
            if daira_field is None:
                extra['daira'] = self.field(daira['daira_fr'], [{"kind": "secondary",
                    "file": "extraction/dairas_layer.json", "locator": f"wilaya:{wilaya}",
                    "source": daira['source'], "page": None}], "secondary")
            if 'alias_fr_2026' in rec:
                extra['name_fr_alias'] = self.field(rec['alias_fr_2026'], [{"kind": "alias",
                    "file": "validation/alias_152.json", "locator": f"code:{code}",
                    "page": None, "evidence": rec['alias_evidence']}], "jo_alias")
            if extra:
                excluded[code] = extra
            tag = rec['name_ar_src']
            if tag.startswith('riadh2002'):
                if secondary_index[code]['name_ar'] != rec['name_ar']:
                    raise ValueError(f"secondary Arabic mismatch {code}")
                ar = self.field(rec['name_ar'], [{"kind": "secondary",
                    "file": "data/raw/external/riadh_communes.json", "page": None,
                    "locator": f"post_code:{secondary_index[code]['post_code']}", "source": tag}], 'secondary')
            else:
                y = next(y for y in YEARS if str(y) in tag)
                source_code = code if code in ar_indexes[y] else rec['history'][0]['code']
                row = ar_indexes[y][source_code]
                extraction = "extraction/a1985044_spotreads.json" if y == 1985 else None
                b = self.basis(y, 'ar', row, extraction=extraction)
                corrected = code == '4241'
                literal = row.get('name_ar', row.get('name'))
                if not corrected and literal != rec['name_ar']:
                    raise ValueError(f"official Arabic mismatch {code}")
                ar = self.field(rec['name_ar'], [b], 'jo_alias' if corrected else 'jo')
                ar['printed_value'] = literal
                if corrected:
                    ar['note'] = rec['name_ar_note']
                    ar['basis'].append({"kind": "alias", "file": "extraction/crossref_ons_fr.json",
                                        "locator": "code:4241", "page": None, "evidence": rec['name_ar_note']})
                    self.load('extraction/crossref_ons_fr.json')
            ar['source_label'] = tag
            arabic[code] = ar
        ar_counts = dict(Counter(a['grade'] for a in arabic.values()))
        daira_counts = Counter(d['source'] for ds in legacy['dairas'].values() for d in ds)
        literal_dairas = sum(c['daira'] is not None for c in communes.values())
        counts = {"communes": len(communes), "wilayas": len({r['wilaya_code']['value'] for r in communes.values()}),
                  "reconstructed_dairas": sum(daira_counts.values()), "jo_dairas": 210,
                  "secondary_dairas": 340, "communes_with_jo_daira": literal_dairas,
                  "communes_without_jo_daira": len(communes) - literal_dairas}
        if (counts['communes'], counts['wilayas'], literal_dairas) != (1541, 69, 539):
            raise ValueError(f"unexpected coverage {counts}")
        envelope = {"version": version, "disclaimer": DISCLAIMER}
        reference = {**envelope, "schema_version": "1.0", "counts": counts, "communes": communes}
        audit = {**envelope, "excluded_fields": excluded,
                 "literal_name_changes_from_v3": name_differences,
                 "daira_counts": {"reconstruction": 550, "glama_claim": 553, "repo_csv_claim": 545,
                                  "by_source": dict(daira_counts)},
                 "daira_discrepancies": differences['jo_vs_repo'],
                 "reported_wilaya_discrepancy": {"requested": "05", "recorded": "30", "resolved": False},
                 "arabic_grades": ar_counts,
                 "arabic_legacy_source_counts": {"gazette_sourced": 683, "secondary": 858},
                 "limitations": ["340 dairas / 1002 assignments remain secondary; no promotion by assertion",
                                 "4241 is a corrected reading, graded jo_alias rather than literal jo",
                                 "page_scope=annex_range is not an exact row-page citation",
                                 "1985 OCR spellings remain literal extraction readings, not normalized 2026 aliases"]}
        stream = io.StringIO(newline='')
        columns = ['version', 'code', 'wilaya_code', 'name_fr', 'daira', 'code_basis',
                   'wilaya_code_basis', 'name_fr_basis', 'daira_basis', 'disclaimer']
        writer = csv.DictWriter(stream, columns, lineterminator='\n')
        writer.writeheader()
        for code, c in communes.items():
            row = {'version': version, 'disclaimer': DISCLAIMER}
            for key in ('code', 'wilaya_code', 'name_fr', 'daira'):
                row[key] = c[key]['value'] if c[key] else ''
                row[key + '_basis'] = json.dumps(c[key]['basis'], ensure_ascii=False, sort_keys=True, separators=(',', ':')) if c[key] else ''
            writer.writerow(row)
        files = {'reference.json': encoded(reference), 'communes.csv': stream.getvalue().encode('utf-8'),
                 'arabic-provenance.json': encoded({**envelope, 'grades': ar_counts, 'names': arabic}),
                 'audit.json': encoded(audit), 'sources.json': encoded({**envelope, 'sources': self.sources})}
        for path in ('schemas/reference.schema.json', 'schemas/arabic-provenance.schema.json',
                     'docs/DATA_DICTIONARY.md', 'LICENSE.md', 'LICENSES/ODbL-1.0.txt'):
            data = (self.root / path).read_bytes()
            self.inputs[path] = sha(data)
            files[Path(path).name] = data
        self.inputs['tools/build_release.py'] = sha((self.root / 'tools/build_release.py').read_bytes())
        manifest = {**envelope, 'release_id': f'dz-communes-{version}', 'release_date': '2026-11-28',
                    'status': 'jo_only_with_explicit_gaps', 'counts': counts,
                    'encoding': 'UTF-8; JSON sort_keys=true, indent=2, ensure_ascii=false, LF; CSV LF',
                    'reference_sha256': sha(files['reference.json']),
                    'files': {p: sha(b) for p, b in sorted(files.items())},
                    'inputs': self.inputs,
                    'source_pdfs': {v['file']: v['sha256'] for v in self.sources.values()},
                    'previous_version': None, 'changes': 'Initial JO-only release; see audit.json for v3 differences.'}
        files['manifest.json'] = encoded(manifest)
        files['SHA256SUMS'] = ''.join(f'{sha(b)}  {p}\n' for p, b in sorted(files.items())).encode()
        return files


def publish(files, dest, check=False):
    dest = Path(dest)
    if dest.exists():
        actual = {str(p.relative_to(dest)): p.read_bytes() for p in dest.rglob('*') if p.is_file()}
        if actual != files:
            raise ValueError('Immutable release differs: create a new version; do not overwrite it.')
        return
    if check:
        raise ValueError(f'Missing release: {dest}')
    dest.mkdir(parents=True)
    for name, data in files.items():
        (dest / name).write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', default=VERSION)
    parser.add_argument('--check', action='store_true', help='Compare without writing')
    parser.add_argument('--output', type=Path, help='Default: releases/<version>')
    args = parser.parse_args()
    import re
    if not re.fullmatch(r'\d{4}\.\d+', args.version):
        parser.error('version must be YYYY.N')
    if args.version != VERSION:
        parser.error('New releases require an explicit reviewed version/metadata change in the builder.')
    files = Builder().build(args.version)
    publish(files, args.output or ROOT / 'releases' / args.version, args.check)
    print(f'{args.version}: verified {len(files)} deterministic artifacts (no API started)')


if __name__ == '__main__':
    main()
