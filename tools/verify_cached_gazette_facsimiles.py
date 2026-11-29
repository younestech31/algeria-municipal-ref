#!/usr/bin/env python3
"""Offline integrity check for cached PNG facsimiles, NOT PDF/source authentication.

No network, downloads, regeneration, approvals or release writing. Reacquisition
can use the manifest's immutable upstream Git blob/path reference separately.
"""
import argparse
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path

try:
    from review_planning_common import ROOT, sha
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, sha

MANIFEST = Path('extraction/cached-naming-facsimiles.json')
REPOSITORY = 'younestech31/PROMO-GEST'
REF = '60adbfbf9498fb1475ff7fba1e6228ecd78245d7'
ANCHORS = {
    'F1988009_p01.png': (1988, 9, 'fr', None, 1, 'issue_cover'),
    'F1988009_p14.png': (1988, 9, 'fr', 270, 14, 'operative_page'),
    'A1988009_pg19.png': (1988, 9, 'ar', 381, 19, 'operative_page'),
    'F1990004_p01.png': (1990, 4, 'fr', None, 1, 'issue_cover'),
    'F1990004_p25.png': (1990, 4, 'fr', 165, 25, 'operative_page'),
    'A1990004_pg29.png': (1990, 4, 'ar', 189, 29, 'operative_page'),
}

BLOB_IDS = {
    'F1988009_p01.png': '3032db910eeeaca8478e3989fcea3a10b483bc1a',
    'F1988009_p14.png': '752e79bf04e689a5c7c4b5d6c33de853032dc1cd',
    'A1988009_pg19.png': 'b3a79600ae5b4677e95baf7ecfb07ff99fd114f8',
    'F1990004_p01.png': 'f0abc022632efe16e7fc72adfd5c57e0733fa015',
    'F1990004_p25.png': '9f6a7800b6283afab160dc008b8da28ce1a3ed5c',
    'A1990004_pg29.png': '4f37cf6d8cd98112e1398defe192cb2052075477',
}


def png_dimensions(data):
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) > 10_000_000:
        raise ValueError('Expected a bounded PNG file, not a PDF or an arbitrary download')
    offset, dimensions, ended, first = 8, None, False, True
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], 'big')
        kind = data[offset + 4:offset + 8]
        stop = offset + 8 + size
        if stop + 4 > len(data):
            raise ValueError('Truncated PNG chunk')
        payload = data[offset + 8:stop]
        if zlib.crc32(kind + payload) & 0xffffffff != int.from_bytes(data[stop:stop + 4], 'big'):
            raise ValueError('PNG chunk CRC mismatch')
        if first and (kind != b'IHDR' or size != 13):
            raise ValueError('PNG must begin with a valid IHDR chunk')
        if kind == b'IHDR':
            if dimensions is not None:
                raise ValueError('Duplicate PNG IHDR')
            dimensions = struct.unpack('>II', payload[:8])
            if not all(0 < n <= 12000 for n in dimensions):
                raise ValueError('Unexpected PNG dimensions')
        offset = stop + 4
        first = False
        if kind == b'IEND':
            if size or offset != len(data):
                raise ValueError('Unexpected data at or after PNG IEND')
            ended = True
            break
    if dimensions is None or not ended:
        raise ValueError('Incomplete PNG structure')
    return dimensions


def verify(document, root=ROOT):
    if (document['schema_version'] != '1.0' or document['status'] != 'cached_page_facsimiles_only' or
            document['release_eligible'] is not False or document['chain_complete'] is not False or
            document['independent_review_pending'] is not True or document['independent_review_completed'] is not False):
        raise ValueError('Cached-page integrity is not independent approval or legal continuity')
    if document['repository'] != REPOSITORY or document['ref'] != REF:
        raise ValueError('Preserve the observed repository and immutable acquisition commit')
    allowed_document_keys = {'schema_version', 'status', 'repository', 'ref', 'assets', 'release_eligible',
        'chain_complete', 'independent_review_pending', 'independent_review_completed', 'discovery', 'limitations'}
    if set(document) != allowed_document_keys:
        raise ValueError('Unexpected cached-source manifest claim/field')
    assets = document['assets']
    names = [Path(a['file']).name for a in assets]
    if set(names) != set(ANCHORS) or len(names) != len(ANCHORS):
        raise ValueError('Expected exactly the six separately acquired facsimiles')
    for asset in assets:
        allowed_asset_keys = {'file', 'upstream_path', 'git_blob_sha', 'sha256', 'size_bytes', 'upstream_url',
            'year', 'issue', 'language', 'printed_page', 'upstream_pdf_page_hint_not_verified', 'role',
            'source_kind', 'pdf_file', 'pdf_sha256', 'full_issue_verified', 'government_origin_authenticated', 'width', 'height'}
        if set(asset) != allowed_asset_keys:
            raise ValueError('Unexpected asset claim: PNG facsimiles cannot gain a PDF locator or grade')
        name = Path(asset['file']).name
        if (asset['file'] != 'evidence/dairas/cached-facsimiles/' + name or
                asset['upstream_path'] != '.tmp-joradp/' + name):
            raise ValueError('Unexpected cached-page path; no traversal or unrelated files')
        keys = ('year', 'issue', 'language', 'printed_page', 'upstream_pdf_page_hint_not_verified', 'role')
        if tuple(asset[k] for k in keys) != ANCHORS[name]:
            raise ValueError('Preserve printed pages separately from unverified filename-derived PDF hints')
        if (asset['source_kind'] != 'third_party_cached_gazette_page_facsimile' or
                asset['pdf_file'] is not None or asset['pdf_sha256'] is not None or
                asset['full_issue_verified'] is not False or asset['government_origin_authenticated'] is not False or
                'pdf_page' in asset):
            raise ValueError('PNG hashes and filename hints must not become official PDF claims')
        if not re.fullmatch(r'[a-f0-9]{40}', asset['git_blob_sha']) or asset['git_blob_sha'] != BLOB_IDS[name]:
            raise ValueError('Git blob differs from the observed pinned-tree object')
        if asset['upstream_url'] != f'https://github.com/{REPOSITORY}/blob/{REF}/.tmp-joradp/{name}':
            raise ValueError('Upstream link must pin the acquisition commit/path')
        path = root / asset['file']
        if path.is_symlink():
            raise ValueError('Evidence assets must be regular captured files')
        data = path.read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if len(data) != asset['size_bytes'] or sha(data) != asset['sha256'] or blob != asset['git_blob_sha']:
            raise ValueError('Cached image bytes differ from the acquired SHA-256/Git blob')
        if png_dimensions(data) != (asset['width'], asset['height']):
            raise ValueError('PNG dimensions differ from acquisition metadata')
    discovery = document['discovery']
    if discovery['tree_truncated'] is not False or discovery['tree_entries'] != 1345:
        raise ValueError('Preserve the bounded acquisition-tree observation')
    if len(discovery['queries']) != 5 or len(discovery['secondary_documents_read']) != 2:
        raise ValueError('Discovery snapshot is limited to five searches and two read navigation documents')
    for document_read in discovery['secondary_documents_read']:
        if document_read['classification'] != 'secondary_navigation_read_not_independent_approval':
            raise ValueError('Upstream workpapers are not independent legal approval')
    for query in discovery['queries']:
        if (query['retrieval_scope'] != 'first_page_only_not_exhaustive' or
                query['classification'] != 'navigation_not_legal_evidence' or
                query['returned_first_page_count'] > query['per_page'] or
                query['returned_first_page_count'] > query['total_count_reported']):
            raise ValueError('Partial lexical searches cannot certify legal coverage')
    return {'status': 'cached_png_integrity_verified_not_authenticated', 'cached_png_files': len(assets),
            'operative_page_facsimiles': sum(a['role'] == 'operative_page' for a in assets),
            'issue_cover_facsimiles': sum(a['role'] == 'issue_cover' for a in assets),
            'full_issue_pdfs_acquired': 0, 'government_origin_authenticated': False,
            'independent_review_completed': False, 'release_eligible': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Read-only verification (also the default)')
    parser.parse_args()
    print(json.dumps(verify(json.loads((ROOT / MANIFEST).read_bytes())), sort_keys=True))


if __name__ == '__main__':
    main()
