#!/usr/bin/env python3
"""Prepare a reproducible, blank external-review kit; never record reviewer findings.

Default: write a small tracked export inventory/report, not the ZIP. --export also
writes the content-addressed ZIP under ignored review-exports/. --check compares
reports without writing anything. No network, approvals, source edits or release writes.
"""
import argparse
import io
import json
from pathlib import Path
import zipfile

try:
    import build_daira_review_worklist as queue
    import verify_daira_review_bundle as verifier
except ModuleNotFoundError:
    from tools import build_daira_review_worklist as queue
    from tools import verify_daira_review_bundle as verifier

ROOT = Path(__file__).resolve().parents[1]
DEST = Path('analysis/independent-review-export')
EXPORT_DIR = Path('review-exports')
SUPPORT = ['release-status.json', 'LICENSE.md', 'LICENSES/ODbL-1.0.txt',
           'docs/INDEPENDENT_REVIEW_WORKLIST.md', 'docs/DAIRA_REVIEW_HANDOFF.md',
           'docs/DAIRA_LEGAL_CONTINUITY.md', 'docs/DAIRA_REVIEW_PLANNING.md', 'docs/DAIRA_REVIEW_EXPORT.md',
           'tools/export_daira_review_bundle.py', 'tools/verify_daira_review_bundle.py']


def read_bound(root, name, digest=None):
    verifier.safe_path(name)
    path = root / name
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Evidence must be a regular in-repository file, not a symlink')
    if any(p.is_symlink() for p in path.parents if p.is_relative_to(root)):
        raise ValueError('Evidence parent directory must not be a symlink')
    raw = path.read_bytes()
    if len(raw) > verifier.MAX_FILE or (digest is not None and verifier.sha(raw) != digest):
        raise ValueError('Oversized or stale evidence: ' + name)
    return raw


def start_here(worklist):
    return f'''# ابدأ هنا — حزمة أدلة لمراجع مستقل، ليست موافقة

> إعادة بناء من الجريدة الرسمية حتى التقسيم الإداري المؤرّخ 05/05/2026 (ج.ر 58). ليست نشراً حكومياً موحّداً. الحقول من الدرجة `secondary` ليست تسمية رسمية.

05/05 تاريخ القرار؛ ج.ر58 منشور12/08/2026، ومرسوم الدوائر مؤرخ15/07/2026.

## المطلوب من المستلم

هذه نسخة محمولة **فارغة النتائج** من لقطة التسليم `{worklist['queue_id']}`.
تحتوي539 مهمة حالية و26 مهمة تاريخية منفصلة لوهران، و219 خلية كاملة في39 حزمة.
المراجع المستقل لم يُسمّ بعد ولم تُسجل له قراءة. ادعاءات الوكيل ليست إجاباتك.

1. احتفظ بملف ZIP الأصلي وببصمة SHA-256 المقدمة خارجه. البصمة الداخلية لا تثبت
   هوية المرسل أو أصالة النشر الحكومي؛ يمكنك إعادة مقارنة الأدلة بمصدر مستقل.
2. بعد فك الضغط إلى مجلد جديد، تحقق دون تثبيت مكتبات أو اتصال:

   ```sh
   python tools/verify_daira_review_bundle.py .
   ```

   أو شغّل الأداة على ZIP دون استخراجه. الأداة لا تشغّل شيفرة مضمنة أخرى.
3. **انسخ** ورقة CSV إلى مكان خارج مجلد الأدلة قبل كتابة نتائجك:
   - `validation/independent-review-worklist/active-539.blank.csv`
   - `validation/independent-review-worklist/historical-oran-26.blank.csv`
   أبق عمود code نصياً من4 أرقام، خصوصاً0102 وما شابهه. لا تعدل القالب الأصلي.
4. افتح `validation/independent-review-worklist/worklist.json`: فيه الخلية كاملة،
   محددات الصفحات المطبوعة وPDF، شواهد الرمز والهوية، ملاحظات الحزمة والسياق القانوني.
   ملفات PDF **كاملة كما هي محلياً** وصور الأدلة المدرجة في قاموسي inputs وevidence_sha256
   مرفقة ببصماتها. وجودها لا يثبت اكتمال بحث التعديلات أو صحة الاستخراج.
5. اقرأ الصورة والأصل بنفسك، ثم افصل cell_check / identity_check / continuity_check.
   استخدم agree / disagree / unresolved في نسختك عند الفحص؛ اترك not_reviewed لما لم تفحصه.
   دوّن قراءتك وسند الرمز والاستمرارية والصفحات وتاريخ المراجعة الحقيقي وعلاقتك بالعمل.
   لا تملأ اسم مراجع أو تاريخاً نيابة عن شخص، ولا تنقل ادعاء الوكيل كقراءة مستقلة.
6. أعد نسخة النتائج مع queue_id وtask_id الأصليين وسندك والخلافات. الاحتفاظ بالمعرفات
   لا يثبت الاستقلال؛ يلزم تحقق بشري منفصل. لا أمر في الحزمة يستورد موافقة أو يعدل الإصدار.

## ماذا تضمن هذه الحزمة وما الذي لا تضمنه

- التحقق يربط البايتات بلقطة التسليم، ويحافظ على فصل539/26 والقوالب الفارغة.
- يشمل كل الأدلة والمدخلات **المفهرسة في اللقطة**، لا كل99PDF في المستودع أو كل منشورات الجريدة.
- ملفات الأدوات المرفقة للتوثيق؛ المدقق المحمول فقط مستقل بالمكتبة القياسية. لإعادة بناء
  المشروع كله أو تدقيق نسخة نتائج، استخدم المستودع ومتطلباته؛ ليست هذه نسخة تشغيل كاملة منه.
- بعض روابط التوثيق تشير إلى أبحاث خارج هذه اللقطة ولم تُضمّن. لا تعدّ غيابها قبولاً
  أو شهادة تغطية. مقترحات الهوية التاريخية125 والبحث الثانوي اللاحق خارج مهام539/26.
- الرجوع إلى مؤشر1985 أو2021/2026 لا يجعل رموز البلديات مطبوعة في ملحق الدوائر.
  ولا يثبت تغيير اسم بلدية استمرار إسناد دائرة أو valid_from.
- وهران1991 تاريخية؛ لا تملأ26 مهمة تاريخية حقول null. يجب فحص الاستكمال بين الصفحات
  والخلايا المركبة والجسور الموازية؛ لا تختزل الخلية إلى اسم مقرها.
- المرجع2026.1 معيب في283 إسناد دائرة مؤكد لدى الوكيل؛ وجود نسخة منه هنا سياق
  للمقارنة، لا توصية باستخدامه إنتاجياً.1002null باقية وصفر ترقيات والحجب مستمر.
- SHA-256/Git لا يثبتان أصالة حكومية أو هوية مراجع. لا توقيع قانوني أو اعتماد ضمني.

راجع `docs/INDEPENDENT_REVIEW_WORKLIST.md` و`docs/DAIRA_REVIEW_HANDOFF.md` قبل البدء.
'''.encode()


def collect(root=ROOT):
    root = Path(root).resolve()
    # Full existing upstream validators must pass. Never silently regenerate a stale queue.
    worklist, expected_outputs = queue.build(root)
    for name, raw in expected_outputs.items():
        if read_bound(root, str(queue.DEST / name)) != raw:
            raise ValueError('Stale review worksheet; refresh/review upstream artifacts first')
    payload = {}
    for kind in ('inputs', 'evidence_sha256'):
        for name, digest in worklist[kind].items():
            payload[name] = read_bound(root, name, digest)
    for name in expected_outputs:
        path = str(queue.DEST / name)
        payload[path] = read_bound(root, path)
    for name in SUPPORT:
        payload[name] = read_bound(root, name)
    payload['START_HERE.md'] = start_here(worklist)
    manifest = {'schema_version': '1.0', 'kind': 'external_review_evidence_not_approval',
                'queue_id': worklist['queue_id'], 'reference_sha256': worklist['reference_sha256'],
                'release_eligible': False, 'independent_review_completed': False,
                'chain_complete': False, 'current_promotions': 0, 'production_readiness': 'blocked',
                'scope': {'active_tasks': 539, 'historical_oran_outside_acceptance': 26},
                'files': {name: {'sha256': verifier.sha(raw), 'bytes': len(raw)}
                          for name, raw in sorted(payload.items())}}
    payload['bundle-manifest.json'] = verifier.encoded(manifest)
    payload['SHA256SUMS'] = verifier.checksums(payload)
    verifier.verify_entries(payload)
    return payload


def make_zip(payload):
    stream = io.BytesIO()
    # ZIP_STORED deliberately avoids zlib-version-dependent archive hashes.
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        for name, raw in sorted(payload.items()):
            verifier.safe_path(name)
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, raw)
    return stream.getvalue()


def build(root=ROOT):
    payload = collect(root)
    archive = make_zip(payload)
    manifest = json.loads(payload['bundle-manifest.json'])
    bundle_id = verifier.sha(payload['bundle-manifest.json'])
    filename = f"daira-review-{manifest['queue_id'][:12]}-{bundle_id[:12]}.zip"
    report = {'status': 'prepared_not_delivered_or_reviewed', 'release_eligible': False,
              'independent_review_completed': False, 'production_readiness': 'blocked',
              'queue_id': manifest['queue_id'], 'bundle_id': bundle_id,
              'archive': str(EXPORT_DIR / filename), 'archive_sha256': verifier.sha(archive),
              'archive_bytes': len(archive), 'uncompressed_bytes': sum(map(len, payload.values())),
              'archive_entries': len(payload), 'indexed_inputs': len(json.loads(payload[verifier.WORKLIST])['inputs']),
              'indexed_evidence_paths': len(json.loads(payload[verifier.WORKLIST])['evidence_sha256']),
              'scope': manifest['scope'], 'current_promotions': 0,
              'all_indexed_evidence_included': True, 'government_origin_authenticated_by_export': False,
              'signature_or_independence_attested': False}
    md = f'''# حزمة محمولة لتسليم المراجعة — لم تُرسل أو تُراجع بعد

**539 مهمة حالية +26 تاريخية لوهران، بلا نتائج أو أسماء مراجعين أو ترقيات.**

- لقطة التسليم: `{manifest['queue_id']}`؛219 خلية/39 حزمة كما هي.
- معرف قائمة محتويات الحزمة: `{bundle_id}`.
- الملف عند التصدير: `{report['archive']}`، حجمه{len(archive):,} بايت.
- بصمة ZIP للمقارنة خارج الحزمة: `{report['archive_sha256']}`.
- {len(payload)} ملفاً، تشمل جميع50 مدخلاً و110 مسارات أدلة مفهرسة في اللقطة، مع إزالة تكرار المسارات.
- PDF كاملة محلياً دون قص الصفحات أو تغيير البصمات؛ لا استرجاع حكومي أو اكتساب أعداد جديدة بهذه الأداة.
- `START_HERE.md` بالعربية، وقوالب CSV منفصلة539/26، ومدقق محمول بالمكتبة القياسية.

## الإنشاء والفحص

```sh
python tools/export_daira_review_bundle.py --check
python tools/export_daira_review_bundle.py --export
python tools/verify_daira_review_bundle.py {report['archive']}
```

ZIP مولد حتمي بطريقةZIP_STORED دون ضغط لتجنب اختلافاتzlib، وبلا طوابع وقت تشغيل أو مسارات مطلقة.
اسم الملف مرتبط بمعرف اللقطة وبصمة المحتويات؛ لا يستبدل ملفاً مختلفاً قائماً.
الأرشيف داخل مجلد متجاهل فيGit، والتقرير الصغير وقائمة المحتويات مثبتان.
الفحص `--check` لا يتطلب وجود ZIP ولا يكتب شيئاً؛ يعيد حسابه ويقارن التقرير.

## ما يحتاج فعلاً إلى إنسان مستقل

أرسل ZIP وبصمته إلى مراجع مستقل تختاره، لا تُسجّل أن الإرسال حدث من إنشاء الحزمة.
المراجع يفحص الخلية كاملة والهوية والسريان منفصلة، ويكتب في **نسخة خارج مجلد الحزمة**.
لا تعبئة اسم أو تاريخ نيابة عنه؛ لا استيراد موافقات أو تعديل2026.1 أو إنشاء إصدار/API.
نجاح المدقق سلامة لقطة فقط، لا أصالة حكومية أو استقلال شخص أو قبول قانوني.

لا حاجة لتغيير queue_id أو task_id من أجل التصدير. الأبحاث اللاحقة125 اقتراحاً
خارج المهام539/26 لا تُضمّن تلقائياً كقبول. تبقى1002null وصفر مراجعات مستقلة والحجب مستمراً.

[طريقة التسليم](../../docs/INDEPENDENT_REVIEW_WORKLIST.md) · [دليل الحزمة](../../docs/DAIRA_REVIEW_EXPORT.md)
'''.encode()
    outputs = {'report.json': verifier.encoded(report), 'REPORT.md': md,
               'bundle-manifest.json': payload['bundle-manifest.json']}
    outputs['SHA256SUMS'] = verifier.checksums(outputs)
    return outputs, archive, report


def write_archive(root, report, archive):
    root = Path(root).resolve()
    path = root / report['archive']
    if (Path(report['archive']).parent != EXPORT_DIR or path.suffix != '.zip'
            or not path.resolve().is_relative_to(root / EXPORT_DIR) or path.is_symlink()
            or (root / EXPORT_DIR).is_symlink()):
        raise ValueError('ZIP must stay inside the ignored review-exports directory')
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        if path.read_bytes() != archive:
            raise ValueError('Refusing to overwrite an existing different ZIP')
    else:
        with path.open('xb') as stream:
            stream.write(archive)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--check', action='store_true')
    group.add_argument('--export', action='store_true')
    args = parser.parse_args()
    outputs, archive, report = build()
    for name, raw in outputs.items():
        path = ROOT / DEST / name
        if args.check:
            if not path.is_file() or path.read_bytes() != raw:
                raise SystemExit(f'Stale review export report: {path}')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    if args.export:
        write_archive(ROOT, report, archive)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
