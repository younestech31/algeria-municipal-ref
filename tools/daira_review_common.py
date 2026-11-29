#!/usr/bin/env python3
"""Shared evidence-only review contracts. No release writes or independent approval."""
import json
import re
import unicodedata
from pathlib import Path

IDENTITIES = 'extraction/reviewed_daira_identities.json'
PACKET_REGISTRY = 'extraction/daira-review-packets.json'


def norm(text):
    return ''.join(c.lower() for c in unicodedata.normalize('NFKD', text)
                   if c.isalpha() and not unicodedata.combining(c))


def load_packet_paths(root):
    registry = json.loads((Path(root) / PACKET_REGISTRY).read_bytes())
    paths = registry['packets']
    if (registry['schema_version'] != '1.0' or not paths or len(set(paths)) != len(paths) or
        any(not re.fullmatch(r'extraction/reviewed_dairas/[a-z0-9_]+\.json', p) for p in paths)):
        raise ValueError('Invalid or duplicate review packet registry path')
    return tuple(paths)


def identity_sources(item):
    """All primary and (when present) explicitly cited historical page witnesses."""
    return {**item['sources'], **{f'historical_{k}': v for k, v in
                                 item.get('historical_index', {}).get('sources', {}).items()}}


def validate_identity_review(review, reference, snapshot):
    """Validate explicit, manually read bilingual bridges, never edit-distance aliases.

    Evidence text is a recorded agent transcription, NOT an independent approval.
    Arabic names here are limited identity evidence, not a new Arabic release.
    """
    if (review['review_method'] != 'agent_visual_parallel_gazette_transcription' or
        review['independent_review_pending'] is not True or review['release_eligible'] is not False or
        review['current_assignment_grade'] is not None):
        raise ValueError('Identity review must remain an agent-only non-release review')
    seen, accepted = set(), []
    for item in review['records']:
        key = item['year'], item['wilaya_code'], item['daira_member_fr']
        if key in seen:
            raise ValueError('Duplicate identity bridge')
        seen.add(key)
        code = item['code']
        event = next(e for e in reference['communes'][code]['history'] if e['year'] == item['year'])
        if event['wilaya_code']['value'] != item['wilaya_code'] or event['code']['value'] != code:
            raise ValueError('Identity bridge code/wilaya must match the indexed stage')
        sources = item['sources']
        if set(sources) != {'daira_fr', 'daira_ar', 'index_fr', 'index_ar'}:
            raise ValueError('Identity bridge requires both editions of both annexes')
        tables = [t for t in snapshot['tables'] if any(f"{t['id']}:{r['row']}" == item['group_id'] for r in t['rows'])]
        if len(tables) != 1:
            raise ValueError('Identity bridge must cite an explicit cell group')
        table = tables[0]
        row = next(r for r in table['rows'] if f"{table['id']}:{r['row']}" == item['group_id'])
        # Strip only the printed bullet; preserve the name spelling literally.
        lines = [re.sub(r'^[-–•]\s*', '', line.strip()) for line in row['communes_cell'].splitlines()]
        if (table['year'] != item['year'] or table['wilaya_code'] != item['wilaya_code'] or
            sources['daira_fr']['file'] != table['source_file'] or
            sources['daira_fr']['pdf_page'] != table['pdf_page'] or
            sources['daira_fr']['locator'] != item['group_id'] or
            sources['daira_ar']['locator'] != f"wilaya:{item['wilaya_code']}/member:{item['daira_member_ar']}" or
            norm(row['seat_cell']) != norm(item['daira_seat_fr']) or item['daira_member_fr'] not in lines):
            raise ValueError('Identity bridge does not match its literal source cell')
        if (any(sources[k]['locator'] != f'commune:{code}' for k in ('index_fr', 'index_ar')) or
            item['index_name_fr'] != event['name_fr']['value'] or
            not any(b['file'] == sources['index_fr']['file'] and b['page'] == sources['index_fr']['pdf_page']
                    and b['locator'] == f'commune:{code}' for b in event['name_fr']['basis'])):
            raise ValueError('Identity bridge must cite the indexed name/code row, not legacy daira')
        for kind in ('daira', 'index'):
            if sources[f'{kind}_ar']['file'] != sources[f'{kind}_fr']['file'].replace('/F', '/A'):
                raise ValueError('Identity bridge must pair Arabic and French editions of the same issue')
        for basis in identity_sources(item).values():
            expected = f"evidence/dairas/identity-research/{Path(basis['file']).stem}-p{basis['pdf_page']:02}.png"
            if basis['evidence_image'] != expected or basis['printed_page'] < 1:
                raise ValueError('Identity evidence page/image mismatch')
        if item['status'] == 'matched_parallel_arabic':
            if item['daira_member_ar'] != item['index_name_ar']:
                raise ValueError('Identity bridge requires exact Arabic equality; no singularization/fuzzy match')
            accepted.append(item)
        elif item['status'] == 'matched_parallel_arabic_historical_index':
            historical = item.get('historical_index')
            if not historical or historical['year'] >= item['year']:
                raise ValueError('Historical bridge requires an explicitly earlier index')
            previous = next((e for e in reference['communes'][code]['history']
                             if e['year'] == historical['year']), None)
            witnesses = historical['sources']
            if (previous is None or historical['source_code'] != previous['code']['value'] or
                historical['index_name_fr'] != previous['name_fr']['value'] or
                historical['index_name_fr'] != item['index_name_fr'] or
                item['daira_member_ar'] != historical['index_name_ar'] or
                set(witnesses) != {'index_fr', 'index_ar'} or
                witnesses['index_ar']['file'] != witnesses['index_fr']['file'].replace('/F', '/A') or
                any(b['locator'] != f"commune:{historical['source_code']}" for b in witnesses.values()) or
                not any(b['file'] == witnesses['index_fr']['file'] and
                        b['page'] == witnesses['index_fr']['pdf_page'] and
                        b['locator'] == f"commune:{historical['source_code']}" for b in previous['name_fr']['basis'])):
                raise ValueError('Historical bridge requires literal Arabic and French names plus indexed old/new codes')
            # The named earlier row must identify only this entity in its source-stage wilaya.
            same_named = {c for c, r in reference['communes'].items() for e in r['history']
                          if e['year'] == historical['year'] and
                          e['wilaya_code']['value'] == previous['wilaya_code']['value'] and
                          e['name_fr']['value'] == historical['index_name_fr']}
            current_named = {c for c, r in reference['communes'].items() for e in r['history']
                             if e['year'] == item['year'] and e['wilaya_code']['value'] == item['wilaya_code']
                             and e['name_fr']['value'] == item['index_name_fr']}
            if same_named != {code} or current_named != {code}:
                raise ValueError('Historical name/code bridge is ambiguous')
            accepted.append(item)
        elif item['status'] != 'pending_additional_identity_evidence':
            raise ValueError('Unknown identity review status')
    return accepted



def identity_binding(item):
    return {'source_code': item['code'], 'final_code': item['code'],
            'method': 'agent_parallel_gazette_identity_bridge_independent_review_pending',
            'basis': [{'file': IDENTITIES, 'locator': f"code:{item['code']}"}, *identity_sources(item).values()]}
