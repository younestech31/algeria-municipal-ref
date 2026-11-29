#!/usr/bin/env python3
"""Outline proposed daira VALUE changes for review, never apply them or grant jo.

This is NOT JSON Patch, a release candidate, or an approval of the 256 retained
values. The 283 changes are existing agent claims, all independently unaccepted.
"""
import argparse
import csv
import io
import json
from pathlib import Path

try:
    from review_planning_common import ROOT, encode, sha, load_worklist, with_checksums, publish
except ModuleNotFoundError:
    from tools.review_planning_common import ROOT, encode, sha, load_worklist, with_checksums, publish

DEST = Path('analysis/daira-correction-plan')


def make_plan(queue):
    if (queue['independent_review_completed'] is not False or queue['release_eligible'] is not False or
            queue['chain_complete'] is not False or queue['production_readiness'] != 'blocked'):
        raise ValueError('Plan expects a pending-only evidence worklist')
    rows = []
    for task in queue['tasks']:
        if task['scope'] != 'active_non_null_field':
            continue
        if any(value != ('not_reviewed' if key.endswith('_check') else '')
               for key, value in task['review'].items()):
            raise ValueError('Generated plan cannot import submitted findings')
        if task['agent_comparison_outcome'] not in {'assignment_conflict', 'seat_assignment_matches',
                                                    'same_membership_different_printed_seat'}:
            raise ValueError('Unknown agent comparison outcome')
        cell = queue['cells'][task['cell_id']]
        current = task['frozen_daira']
        if current is None:
            raise ValueError('No null promotions in the active-field plan')
        change = task['agent_comparison_outcome'] == 'assignment_conflict'
        proposed = cell['agent_seat_printed'] if change else current['value']
        if change and proposed == current['value']:
            raise ValueError('Claimed value change must differ from frozen value')
        rows.append({'code': task['code'], 'packet_id': task['packet_id'], 'task_id': task['task_id'],
                     'cell_id': task['cell_id'], 'action': 'propose_value_change' if change else 'retain_frozen_value_pending_review',
                     'frozen_field': current, 'proposed_value': proposed,
                     'source_literal_seat': cell['agent_seat_printed'], 'source_literal_member': task['agent_printed_member'],
                     'agent_outcome': task['agent_comparison_outcome'],
                     'source_file': cell['source_file'], 'pdf_page': cell['pdf_page'],
                     'printed_page': cell['printed_page'], 'source_locator': cell['source_locator'],
                     'evidence_image': cell['evidence_image'], 'independent_review_pending': True,
                     'continuity_pending': True, 'apply_allowed': False})
    if len({r['code'] for r in rows}) != len(rows) or len(rows) != queue['summary']['active_tasks']:
        raise ValueError('Plan must cover every active field once, and only those fields')
    rows.sort(key=lambda r: r['code'])
    return {'schema_version': '1.0', 'status': 'unaccepted_value_change_outline_only',
            'queue_id': queue['queue_id'], 'reference_sha256': queue['reference_sha256'],
            'apply_allowed': False, 'release_eligible': False, 'independent_review_completed': False,
            'chain_complete': False, 'production_readiness': 'blocked', 'current_promotions': 0,
            'summary': {'active_fields': len(rows), 'proposed_value_changes': sum(r['action'] == 'propose_value_change' for r in rows),
                        'retained_not_approved': sum(r['action'] != 'propose_value_change' for r in rows),
                        'excluded_historical_tasks': queue['summary']['historical_tasks_outside_acceptance'],
                        'excluded_null_fields': 1002, 'applied_changes': 0},
            'limitations': ['Source literal labels and proposed values are agent claims, not independent findings.',
                           'Only existing assignment_conflict claims propose a value change; spelling/case variants are not silently promoted.',
                           'Retaining a value does not approve it or prove legal continuity.',
                           'No proposed grade, legal effective date, JSON Patch or successor release is generated.',
                           'Source basis, identity, full cell and source hashes are in the referenced queue/task snapshot.'],
            'rows': rows}


def build(root=ROOT):
    queue = load_worklist(root)
    plan = make_plan(queue)
    paths = ['validation/independent-review-worklist/worklist.json', 'tools/plan_daira_corrections.py',
             'tools/review_planning_common.py']
    plan['inputs'] = {p: sha((root / p).read_bytes()) for p in paths}
    output = io.StringIO(newline='')
    columns = ['code', 'packet_id', 'task_id', 'action', 'frozen_value', 'proposed_value', 'source_literal_seat',
               'source_literal_member', 'source_file', 'pdf_page', 'source_locator', 'apply_allowed']
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    for row in plan['rows']:
        writer.writerow({**{k: row[k] for k in columns if k != 'frozen_value'}, 'frozen_value': row['frozen_field']['value']})
    lines = ['# خطة قيم دوائر مرشحة — ليست تصحيحاً مطبقاً', '',
             '**283 اقتراح تغيير قيمة +256 قيمة محتفظ بها دون اعتماد =539 حقلاً.**',
             'هذه إعادة تنظيم لنتيجة الوكيل القائمة، لا اكتشاف تعارضات جديدة أو قبول مستقل.', '',
             '- المصدر: لقطة قائمة المراجعة `'+queue['queue_id']+'`.',
             '- لكل صف الرمز ومعرف المهمة والخلية والقيمة المجمدة والقيمة المقترحة ومحدد المصدر.',
             '- القيم الـ256 لا تستبدل تلقائياً بتهجئة/حالة حروف المصدر؛ الاحتفاظ لا يعني القبول.',
             '- لا حقول null أو وهران تاريخية ضمن التغيير، ولا اسم أو رمز أو درجة أو سند جو جديد مقترح.',
             '- ليست JSON Patch ولا إصداراً مرشحاً جاهزاً. لا يوجد أمر تطبيق أو قبول؛ كل `apply_allowed=false`.',
             '- بعد مراجعة مستقلة واستكمال السلسلة القانونية فقط، يمكن إعداد إصدار خلف بفرق معلن. 2026.1 محفوظ.', '',
             '## اقتراحات التغيير حسب الحزمة', '', '| الحزمة | اقتراحات تغيير القيمة |', '|---|---|']
    for packet in sorted({r['packet_id'] for r in plan['rows']}):
        count = sum(r['packet_id'] == packet and r['action'] == 'propose_value_change' for r in plan['rows'])
        lines.append(f'| {packet} | {count} |')
    lines += ['', 'الملفات: `plan.json` و`plan.csv` و`SHA256SUMS`؛ [دليل المراجعة](../../docs/INDEPENDENT_REVIEW_WORKLIST.md).', '']
    return plan, with_checksums({'plan.json': encode(plan), 'plan.csv': output.getvalue().encode(), 'REPORT.md': '\n'.join(lines).encode()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    plan, files = build()
    publish(files, ROOT / DEST, args.check)
    print(json.dumps(plan['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
