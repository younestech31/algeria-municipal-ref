#!/usr/bin/env python3
"""Read-only structural CSV linter. NEVER verifies independence or grants approval."""
import argparse
import csv
from datetime import date
import io
import json
from pathlib import Path

try:
    from review_planning_common import ROOT, load_worklist
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, load_worklist

TEMPLATES = {'active': 'active-539.blank.csv', 'historical-oran': 'historical-oran-26.blank.csv'}
CHECKS = ('cell_check', 'identity_check', 'continuity_check')
TEXT = ('reviewer_name', 'reviewed_at', 'observed_member', 'observed_seat',
        'observed_code_basis', 'legal_continuity_basis', 'notes')
REVIEW = set(CHECKS + TEXT)
STATES = {'not_reviewed', 'agree', 'disagree', 'unresolved'}


def parse_csv(text):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff'), newline=''), strict=True)
    columns = reader.fieldnames
    if not columns or len(columns) != len(set(columns)):
        raise ValueError('Missing or duplicate CSV column names')
    rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError('CSV rows must have exactly the header column count')
    return columns, rows


def lint(text, template_text, allow_partial=False):
    columns, rows = parse_csv(text)
    expected_columns, template = parse_csv(template_text)
    if set(columns) != set(expected_columns):
        raise ValueError('Columns differ from the selected blank template')
    expected = {r['task_id']: r for r in template}
    errors, seen, touched, completed = [], set(), 0, 0
    for number, row in enumerate(rows, 2):
        prefix = f'CSV record {number}: '
        task = row['task_id']
        if task not in expected:
            errors.append(prefix + 'unknown/stale task or wrong scope')
            continue
        if task in seen:
            errors.append(prefix + 'duplicate task')
        seen.add(task)
        for key in expected_columns:
            if key not in REVIEW and row[key] != expected[task][key]:
                errors.append(prefix + 'modified snapshot column ' + key)
        states = [row[key] for key in CHECKS]
        if any(s not in STATES for s in states):
            errors.append(prefix + 'invalid check state (approval words are not supported)')
        checked = any(s != 'not_reviewed' for s in states)
        has_content = checked or any(row[k].strip() for k in TEXT)
        touched += has_content
        completed += all(s in STATES - {'not_reviewed'} for s in states)
        if has_content:
            for key in ('reviewer_name', 'reviewed_at'):
                if not row[key].strip():
                    errors.append(prefix + 'missing ' + key)
            try:
                if date.fromisoformat(row['reviewed_at']).isoformat() != row['reviewed_at']:
                    raise ValueError('Noncanonical date')
            except ValueError:
                errors.append(prefix + 'reviewed_at must be a real YYYY-MM-DD date; date is not verified')
        required = {'cell_check': ('observed_member', 'observed_seat'),
                    'identity_check': ('observed_code_basis',),
                    'continuity_check': ('legal_continuity_basis',)}
        for key, fields in required.items():
            if row[key] in STATES - {'not_reviewed'}:
                for field in fields:
                    if not row[field].strip():
                        errors.append(prefix + 'missing ' + field + ' for recorded ' + key)
        if any(s in {'disagree', 'unresolved'} for s in states) and not row['notes'].strip():
            errors.append(prefix + 'disagreement/unresolved checks need notes')
    missing = len(set(expected) - seen)
    if missing and not allow_partial:
        errors.append(f'Missing {missing} tasks; use --allow-partial only for an explicitly partial submission')
    return {'status': 'structurally_valid_not_approved' if not errors else 'structural_errors',
            'structural_valid': not errors, 'scope_rows_expected': len(expected), 'rows_received': len(rows),
            'distinct_expected_tasks_received': len(seen), 'missing_tasks': missing, 'partial_allowed': allow_partial,
            'rows_with_review_content': touched, 'rows_with_all_three_checks_recorded_not_verified': completed,
            'independence_verified': False, 'review_truth_verified': False, 'release_eligible': False,
            'acceptance_granted': False, 'promotions': 0, 'errors': errors,
            'warnings': ['This linter checks structure and snapshot consistency only, not the truth of dates, names, readings or legal bases.',
                         'Even a full file of agree checks cannot verify independence, prove continuity, or unblock production.',
                         'Historical Oran scope never accepts current assignments or fills null fields.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('submission', type=Path)
    parser.add_argument('--scope', choices=TEMPLATES, default='active')
    parser.add_argument('--allow-partial', action='store_true')
    args = parser.parse_args()
    try:
        load_worklist()  # Revalidate source hashes and blank snapshot before trusting its IDs.
        template = (ROOT / 'validation/independent-review-worklist' / TEMPLATES[args.scope]).read_text(encoding='utf-8')
        report = lint(args.submission.read_text(encoding='utf-8-sig'), template, args.allow_partial)
    except (ValueError, OSError, csv.Error) as exc:
        print(json.dumps({'structural_valid': False, 'acceptance_granted': False, 'release_eligible': False,
                          'error': str(exc)}, ensure_ascii=False, sort_keys=True))
        raise SystemExit(1)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    raise SystemExit(0 if report['structural_valid'] else 1)


if __name__ == '__main__':
    main()
