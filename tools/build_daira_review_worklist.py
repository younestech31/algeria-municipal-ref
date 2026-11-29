#!/usr/bin/env python3
"""Create a blank, evidence-bound external review worklist. Never approve reviews.

The generated worksheets are templates, not submitted review findings. Copy them
before annotating. --check verifies template bytes and upstream evidence; it cannot
verify a person's independence and has no approval/import/promotion operation.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

try:
    import validate_daira_reviews as review
    from daira_review_common import load_packet_paths
except ModuleNotFoundError:
    from tools import validate_daira_reviews as review
    from tools.daira_review_common import load_packet_paths

ROOT = Path(__file__).resolve().parents[1]
DEST = Path('validation/independent-review-worklist')
REFERENCE = 'releases/2026.1/reference.json'
EMPTY_REVIEW = {'reviewer_name': '', 'reviewed_at': '', 'observed_member': '', 'observed_seat': '',
                'observed_code_basis': '', 'legal_continuity_basis': '', 'notes': '',
                'cell_check': 'not_reviewed', 'identity_check': 'not_reviewed',
                'continuity_check': 'not_reviewed'}
CONTEXT_PATHS = ['extraction/reviewed_daira_identities.json',
                 'extraction/daira-amendment-observations.json', 'extraction/daira-continuity-research.json',
                 'extraction/oran-temporal-comparison.json',
                 'extraction/constantine-illizi-1991-observations.json',
                 'extraction/tlemcen-1991-2025-2026-observations.json']


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def asset_paths(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ('file', 'source_file', 'extraction', 'evidence_image') and isinstance(item, str):
                yield item
            elif key == 'additional_evidence_images':
                yield from item
            else:
                yield from asset_paths(item)
    elif isinstance(value, list):
        for item in value:
            yield from asset_paths(item)


def validate_context_sources(value, root=ROOT):
    """Reject stale hash claims in legal context instead of silently relinking them."""
    if isinstance(value, dict):
        for file_key, hash_key in (('file', 'sha256'), ('source_file', 'source_sha256'),
                                   ('evidence_image', 'evidence_sha256')):
            if file_key in value and hash_key in value:
                if sha((root / value[file_key]).read_bytes()) != value[hash_key]:
                    raise ValueError('Stale legal-context source or image digest')
        for item in value.values():
            validate_context_sources(item, root)
    elif isinstance(value, list):
        for item in value:
            validate_context_sources(item, root)


def validate_template(data, reference):
    """Validate pending-only worklist semantics, not reviewer attestations."""
    if (data['status'] != 'awaiting_external_review' or data['release_eligible'] is not False or
            data['independent_review_completed'] is not False or data['chain_complete'] is not False or
            data['current_promotions'] != 0 or data['production_readiness'] != 'blocked'):
        raise ValueError('A blank worklist cannot approve independence, legal continuity or production')
    expected_queue = sha(encode({k: data[k] for k in ('inputs', 'evidence_sha256', 'cells', 'packets')}))
    if data['queue_id'] != expected_queue:
        raise ValueError('Queue identifier is detached from the source/cell/evidence snapshot')
    tasks = data['tasks']
    ids = [t['task_id'] for t in tasks]
    keys = [(t['packet_id'], t['code']) for t in tasks]
    if len(ids) != len(set(ids)) or len(keys) != len(set(keys)):
        raise ValueError('Duplicate review task')
    expected = {code for code, commune in reference['communes'].items() if commune['daira'] is not None}
    active = [t for t in tasks if t['scope'] == 'active_non_null_field']
    if len(active) != len(expected) or {t['code'] for t in active} != expected:
        raise ValueError('Every active non-null field must have exactly one task')
    expected_historical = {code for code, commune in reference['communes'].items()
                           if commune['wilaya_code']['value'] == '31' and commune['daira'] is None}
    historical = [t for t in tasks if t['scope'] == 'historical_null_not_acceptance']
    if (len(historical) != len(expected_historical) or {t['code'] for t in historical} != expected_historical
            or any(t['packet_id'] != 'oran_1991_fr' for t in historical)):
        raise ValueError('Historical worklist must remain limited to the 26 Oran observations')
    expected_summary = {'active_tasks': len(active), 'historical_tasks_outside_acceptance': len(historical),
                        'source_cells': len(data['cells']), 'packets': len(data['packets']),
                        'active_agent_conflicts': sum(t['agent_comparison_outcome'] == 'assignment_conflict' for t in active),
                        'tasks_reviewed': 0, 'reviewers_attributed': 0}
    if data['summary'] != expected_summary:
        raise ValueError('Worklist counts or pending-review summary are inconsistent')
    for task in tasks:
        if task['review'] != EMPTY_REVIEW:
            raise ValueError('Generated worklist must not contain completed or attributed findings')
        if task['scope'] not in ('active_non_null_field', 'historical_null_not_acceptance'):
            raise ValueError('Unknown review task scope')
        field = reference['communes'][task['code']]['daira']
        if task['scope'] == 'historical_null_not_acceptance' and field is not None:
            raise ValueError('Historical tasks must not enlarge active-field acceptance')
        if task['frozen_daira'] != field:
            raise ValueError('Worklist must preserve the frozen field, not a proposed correction')
        if task['cell_id'] not in data['cells'] or data['cells'][task['cell_id']]['packet_id'] != task['packet_id']:
            raise ValueError('Missing or mismatched source-cell context')
        if any(path not in data['evidence_sha256'] for path in task['evidence_paths']):
            raise ValueError('Task evidence is not fingerprinted')
        payload = {k: v for k, v in task.items() if k not in ('task_id', 'review')}
        expected_id = sha(encode({'queue_id': data['queue_id'], 'task': payload}))
        if task['task_id'] != expected_id:
            raise ValueError('Task is detached from its queue/evidence snapshot')
    return data


def build(root=ROOT):
    root = Path(root)
    report, advisory, upstream_files = review.build(root)
    # Refuse stale source reports rather than silently derive tasks from them.
    for name, content in upstream_files.items():
        if (root / review.DEST / name).read_bytes() != content:
            raise ValueError('Rebuild and review stale upstream daira artifacts first')
    if (root / 'release-status.json').read_bytes() != review.encode(advisory):
        raise ValueError('Stale release advisory')
    reference = json.loads((root / REFERENCE).read_bytes())
    paths = load_packet_paths(root)
    inputs = {REFERENCE: sha((root / REFERENCE).read_bytes()),
              'validation/daira-review/report.json': sha((root / 'validation/daira-review/report.json').read_bytes()),
              'extraction/daira-review-packets.json': sha((root / 'extraction/daira-review-packets.json').read_bytes()),
              'tools/build_daira_review_worklist.py': sha((root / 'tools/build_daira_review_worklist.py').read_bytes()),
              'schemas/daira-review-worklist.schema.json': sha((root / 'schemas/daira-review-worklist.schema.json').read_bytes())}
    contexts = {}
    for path in CONTEXT_PATHS:
        raw = (root / path).read_bytes()
        inputs[path] = sha(raw)
        contexts[path] = json.loads(raw)
        context = contexts[path]
        if (context.get('release_eligible') is not False or context.get('independent_review_pending') is not True
                or context.get('chain_complete', False) is not False):
            raise ValueError('Legal/identity contexts must remain pending-only evidence')
        validate_context_sources(context, root)
    packets, cells, tasks, evidence = {}, {}, [], {}

    def bind_assets(value, extra=()):
        assets = sorted(set(asset_paths(value)) | set(extra))
        for path in assets:
            if path not in evidence:
                evidence[path] = sha((root / path).read_bytes())
        return assets

    bridge_records = {r['code']: r for r in contexts[CONTEXT_PATHS[0]]['records']}
    comparisons = {(r['packet_id'], r['code']): r for r in report['comparisons']}
    for path in paths:
        raw = (root / path).read_bytes()
        inputs[path] = sha(raw)
        packet = json.loads(raw)
        pid, source = packet['packet_id'], packet['source']
        packets[pid] = {'file': path, 'sha256': sha(raw), 'source': source, 'notes': packet.get('notes', []),
                        'continuity_status': packet['continuity_status'], 'independent_review_pending': True}
        for group in packet['groups']:
            cid = f"{pid}:row:{group['table_row']}"
            basis = group.get('basis', source)
            cells[cid] = {'packet_id': pid, 'table_row': group['table_row'],
                          'agent_seat_printed': group['seat_printed'],
                          'agent_members': [{'code': c['code'], 'name_printed': c['name_printed']} for c in group['communes']],
                          'source_file': source['file'], 'source_year': source['year'],
                          'instrument_date': source['instrument_date'], 'publication_date': source['publication_date'],
                          'pdf_page': basis['pdf_page'], 'printed_page': basis['printed_page'],
                          'source_locator': basis['locator'], 'evidence_image': basis['evidence_image']}
            for member in group['communes']:
                code = member['code']
                commune = reference['communes'][code]
                stages = [e for e in commune['history'] if e['year'] <= source['year']]
                if not stages:
                    raise ValueError('No eligible index stage for source cell')
                stage = max(stages, key=lambda e: e['year'])
                identity = {'index_stage_year': stage['year'], 'index_code': stage['code'],
                            'index_name_fr': stage['name_fr'], 'index_wilaya_code': stage['wilaya_code'],
                            'agent_identity_basis': member.get('identity_basis'),
                            'parallel_bridge_record': bridge_records.get(code)}
                published = commune['daira']
                row = comparisons[(pid, code)]
                scope = 'active_non_null_field' if published is not None else 'historical_null_not_acceptance'
                if published is not None and not any(b['file'] == source['file'] for b in published['basis']):
                    raise ValueError('Active task must cite the frozen field source, not another historical annex')
                task = {'packet_id': pid, 'code': code, 'scope': scope, 'cell_id': cid,
                        'agent_printed_member': member['name_printed'], 'frozen_daira': published,
                        'agent_comparison_outcome': row['outcome'], 'identity_context': identity,
                        'evidence_paths': bind_assets([source, cells[cid], identity, published], extra=[path])}
                tasks.append(task)
    # Include legal/identity research witnesses in the same hash-locked handoff.
    for context in contexts.values():
        bind_assets(context)
    queue_id = sha(encode({'inputs': inputs, 'evidence_sha256': evidence, 'cells': cells, 'packets': packets}))
    for task in tasks:
        task['task_id'] = sha(encode({'queue_id': queue_id, 'task': task}))
        task['review'] = dict(EMPTY_REVIEW)
    tasks.sort(key=lambda t: (t['scope'] != 'active_non_null_field',
                              t['agent_comparison_outcome'] != 'assignment_conflict', t['packet_id'], t['code']))
    worklist = {'schema_version': '1.0', 'status': 'awaiting_external_review',
                'release_eligible': False, 'independent_review_completed': False,
                'chain_complete': False, 'current_promotions': 0, 'production_readiness': 'blocked',
                'queue_id': queue_id, 'reference_sha256': inputs[REFERENCE], 'inputs': inputs,
                'evidence_sha256': evidence, 'packets': packets, 'cells': cells, 'tasks': tasks,
                'legal_context_paths': CONTEXT_PATHS[1:],
                'summary': {'active_tasks': sum(t['scope'] == 'active_non_null_field' for t in tasks),
                            'historical_tasks_outside_acceptance': sum(t['scope'] == 'historical_null_not_acceptance' for t in tasks),
                            'source_cells': len(cells), 'packets': len(packets),
                            'active_agent_conflicts': sum(t['scope'] == 'active_non_null_field' and t['agent_comparison_outcome'] == 'assignment_conflict' for t in tasks),
                            'tasks_reviewed': 0, 'reviewers_attributed': 0}}
    validate_template(worklist, reference)
    from jsonschema import Draft202012Validator
    Draft202012Validator(json.loads((root / 'schemas/daira-review-worklist.schema.json').read_bytes())).validate(worklist)
    files = {'worklist.json': encode(worklist)}
    columns = ['queue_id', 'task_id', 'packet_id', 'code', 'scope', 'cell_id', 'source_file',
               'pdf_page', 'printed_page', 'source_locator', 'evidence_image', 'index_stage_year',
               'agent_printed_member', 'agent_printed_seat', 'frozen_seat', 'agent_comparison_outcome', *EMPTY_REVIEW]
    for scope, filename in [('active_non_null_field', 'active-539.blank.csv'),
                            ('historical_null_not_acceptance', 'historical-oran-26.blank.csv')]:
        out = io.StringIO(newline='')
        writer = csv.DictWriter(out, fieldnames=columns, lineterminator='\n')
        writer.writeheader()
        for task in tasks:
            if task['scope'] != scope:
                continue
            cell = cells[task['cell_id']]
            writer.writerow({'queue_id': queue_id, **{k: task[k] for k in ('task_id', 'packet_id', 'code', 'scope', 'cell_id', 'agent_printed_member', 'agent_comparison_outcome')},
                             **{k: cell[k] for k in ('source_file', 'pdf_page', 'printed_page', 'source_locator', 'evidence_image')},
                             'index_stage_year': task['identity_context']['index_stage_year'],
                             'agent_printed_seat': cell['agent_seat_printed'],
                             'frozen_seat': task['frozen_daira']['value'] if task['frozen_daira'] else '', **EMPTY_REVIEW})
        files[filename] = out.getvalue().encode()
    files['SHA256SUMS'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(files.items())).encode()
    return worklist, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    worklist, files = build()
    for name, content in files.items():
        dest = ROOT / DEST / name
        if args.check:
            if not dest.is_file() or dest.read_bytes() != content:
                raise SystemExit(f'Stale blank independent-review worklist: {name}')
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
    print(json.dumps(worklist['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
