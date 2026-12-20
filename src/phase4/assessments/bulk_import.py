"""Import portable assessment definitions through the existing catalog services."""

import csv
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from psycopg import DataError, IntegrityError
from psycopg.pq import TransactionStatus

from src.phase4.domain.pack_validator import validate_pack
from .hub import grouping, validate_grouping
from .packs import PackConflict, PackForbidden, PackNotFound, _CATALOG, _COLUMNS, _FIELDS, _definition, manage_pack


_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
_HUB_FIELDS = ('category', 'level', 'estimated_minutes', 'priority', 'chat_key')
_CHOICES = tuple(f'choice_{number}' for number in range(1, 6))
_CSV_FIELDS = ('pack_code', 'title', *_HUB_FIELDS, 'question_id', 'question_text', *_CHOICES)


@dataclass
class InputPack:
    source: str
    payload: object
    errors: list[str]


def _json_entries(path):
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if isinstance(value, dict) and 'packs' in value:
        value = value['packs']
        if not isinstance(value, list):
            raise ValueError(f'{path.name}: packs باید آرایه باشد.')
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or not value:
        raise ValueError(f'{path.name}: فهرست بسته‌ها خالی یا نامعتبر است.')
    return [InputPack(f'{path.name}:{index}', item, []) for index, item in enumerate(value, 1)]


def _csv_entries(path):
    entries = []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or not set(_CSV_FIELDS) <= set(headers):
            raise ValueError(f'{path.name}: ستون‌های الزامی CSV موجود یا یکتا نیستند: {", ".join(_CSV_FIELDS)}')
        previous = None
        for row in reader:
            if None in row or any(row[key] is None for key in _CSV_FIELDS):
                raise ValueError(f'{path.name}:{reader.line_num}: تعداد ستون‌ها معتبر نیست.')
            code = row['pack_code'].strip().translate(_DIGITS)
            if previous != code:
                hub = {field: row[field].strip() for field in _HUB_FIELDS}
                hub['chat_key'] = hub['chat_key'].translate(_DIGITS)
                errors = []
                for field in ('level', 'estimated_minutes', 'priority'):
                    try:
                        hub[field] = int(hub[field].translate(_DIGITS))
                    except ValueError:
                        errors.append(f'ستون {field} باید عدد صحیح باشد.')
                entry = InputPack(f'{path.name}:{reader.line_num}', {
                    'pack_code': code, 'title': row['title'].strip(), 'renderer_type': 'standard_likert',
                    'questions_json': [], 'hub': hub,
                }, errors)
                entries.append(entry)
                metadata = tuple(row[key].strip().translate(_DIGITS) if key != 'title' and key != 'category'
                                 else row[key].strip() for key in ('title', *_HUB_FIELDS))
                previous = code
            current = tuple(row[key].strip().translate(_DIGITS) if key != 'title' and key != 'category'
                            else row[key].strip() for key in ('title', *_HUB_FIELDS))
            if metadata != current:
                entry.errors.append(f'ردیف {reader.line_num}: متادیتای بسته ناسازگار است.')
            entry.payload['questions_json'].append({
                'id': row['question_id'].strip().translate(_DIGITS), 'text': row['question_text'].strip(),
                'choices': {str(index): row[field].strip() for index, field in enumerate(_CHOICES, 1)},
            })
    if not entries:
        raise ValueError(f'{path.name}: سطر آزمون موجود نیست.')
    return entries


def load_input(path):
    """Return entries in file order; directories use lexical filename order."""
    path = Path(path)
    if path.is_dir():
        files = sorted(file for file in path.glob('*.json') if file.is_file())
        if not files:
            raise ValueError('دایرکتوری فایل JSON ندارد.')
        return [entry for file in files for entry in _json_entries(file)]
    if path.suffix.lower() == '.json':
        return _json_entries(path)
    if path.suffix.lower() == '.csv':
        return _csv_entries(path)
    raise ValueError('ورودی باید فایل JSON، CSV یا دایرکتوری JSON باشد.')


def _prepare(entry):
    if not isinstance(entry.payload, dict):
        raise ValueError('ساختار بسته باید یک شیء JSON باشد.')
    allowed = {*_FIELDS, 'status', 'version_code', 'hub', *_HUB_FIELDS}
    if entry.payload.keys() - allowed:
        raise ValueError('فیلدهای ناشناخته در تعریف بسته وجود دارد.')
    pack = _definition(entry.payload)
    hub = entry.payload.get('hub')
    if hub is None and set(_HUB_FIELDS) <= entry.payload.keys():
        hub = {field: entry.payload[field] for field in _HUB_FIELDS}
    elif hub is not None and set(_HUB_FIELDS) & entry.payload.keys():
        raise ValueError('متادیتای هاب باید فقط در یک محل تعریف شود.')
    if not isinstance(hub, dict):
        raise ValueError('متادیتای hub الزامی است.')
    hub = {'pack_code': pack['pack_code'], **hub}
    if hub['pack_code'] != pack['pack_code']:
        raise ValueError('شناسهٔ بسته و hub باید یکسان باشند.')
    validate_grouping(hub)
    # Reject values that cannot be persisted as PostgreSQL JSONB.
    wire = json.dumps([pack, hub], ensure_ascii=False, allow_nan=False).encode('utf-8')
    if b'\\u0000' in wire:
        raise ValueError('متن شامل نویسهٔ صفر نامعتبر است.')
    return pack, hub


def _publication_errors(pack):
    try:
        validate_pack(pack, publishing=True)
    except ValueError as exc:
        return [str(exc)]
    return []


def _code(entry):
    value = entry.payload.get('pack_code') if isinstance(entry.payload, dict) else None
    return value if isinstance(value, str) else None


def _report(entries, dry_run, publish):
    return {
        'dry_run': dry_run, 'publish': publish, 'total': len(entries),
        'valid': sum(item['status'] not in ('invalid', 'duplicate') for item in entries),
        'invalid': sum(item['status'] == 'invalid' for item in entries),
        'duplicates': sum(item['status'] == 'duplicate' for item in entries),
        'skipped_unchanged': sum(item['status'] == 'skipped_unchanged' for item in entries),
        'created': sum(item.get('created', False) for item in entries),
        'published': sum(item.get('published', False) for item in entries),
        'publish_blocked': sum(bool(item['publish_errors']) for item in entries),
        'items': entries,
    }


def import_packs(conn, owner, path, *, dry_run=True, publish=False):
    """Plan or apply a batch on an idle psycopg connection with dict_row.

    Draft-valid but publication-incomplete definitions are retained as drafts;
    their publication errors are reported separately. Duplicate codes in a batch
    are all rejected. Each accepted pack and its hub update share a savepoint.
    """
    entries = load_input(path)
    counts = Counter(_code(entry) for entry in entries if _code(entry) is not None)
    results, prepared = [], []
    for entry in entries:
        code = _code(entry)
        item = {'pack_code': code, 'source': entry.source, 'status': 'invalid',
                'errors': list(entry.errors), 'publish_errors': []}
        results.append(item)
        if code is not None and counts[code] > 1:
            item['status'] = 'duplicate'
            item['errors'].append('شناسهٔ بسته در ورودی تکراری است.')
            continue
        if item['errors']:
            continue
        try:
            pack, hub = _prepare(entry)
            item['publish_errors'] = _publication_errors(pack)
        except (ValueError, TypeError, UnicodeError) as exc:
            item['errors'].append(str(exc))
            continue
        prepared.append((item, pack, hub))

    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError('اتصال ورود دسته‌ای باید خارج از تراکنش فعال باشد.')
    with conn.transaction():
        if dry_run:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        if not conn.execute('SELECT coach_l1.is_coach_admin() AS allowed').fetchone()['allowed']:
            raise PackForbidden()
        if not dry_run:
            # Same per-pack lock as manage_pack, then the hub's catalog lock.
            # Sorted acquisition prevents deadlocks between overlapping imports.
            codes = {code for _, pack, hub in prepared for code in (pack['pack_code'], hub['chat_key'])}
            for code in sorted(codes):
                conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 23))', (code,))
            conn.execute('SELECT pg_advisory_xact_lock(18036, 1)')
        # manage_pack('list') also records an audit event. Planning and retries
        # require a read-only catalog lookup.
        versions = conn.execute(f'SELECT {_COLUMNS} FROM {_CATALOG} WHERE owner_id IS NULL').fetchall()
        by_code = {}
        for version in sorted(versions, key=lambda row: row['id'], reverse=True):
            by_code.setdefault(version['pack_code'], []).append(version)
        categories = {row['pack_code']: row for row in grouping(conn)}
        aliases = {row['chat_key']: code for code, row in categories.items()}
        incoming = {pack['pack_code'] for _, pack, _ in prepared}
        alias_counts = Counter(hub['chat_key'] for _, _, hub in prepared)
        incoming_aliases = {hub['chat_key']: pack['pack_code'] for _, pack, hub in prepared}
        for item, pack, hub in prepared:
            code, alias = pack['pack_code'], hub['chat_key']
            if (alias_counts[alias] > 1 or alias != code and alias in (by_code.keys() | incoming)
                    or alias in aliases and aliases[alias] != code
                    or code in aliases and aliases[code] != code
                    or code in incoming_aliases and incoming_aliases[code] != code):
                item['errors'].append('کلید چت یا شناسهٔ بسته با بستهٔ دیگری برخورد دارد.')
                continue
            history = by_code.get(code, [])
            current = next((version for version in history if all(version[key] == value for key, value in pack.items())), None)
            same_hub = categories.get(code) == hub
            if publish and current is not None and current['status'] == 'archived':
                item['publish_errors'].append('نسخهٔ یکسان آرشیو شده و انتشار مجدد آن مجاز نیست.')
            can_publish = publish and not item['publish_errors']
            needs_version = current is None
            needs_publish = can_publish and (needs_version or current['status'] == 'draft')
            item['existing_version'] = (current or history[0])['version_code'] if history else None
            if not needs_version and same_hub and not needs_publish:
                item.update(status='skipped_unchanged', version_code=current['version_code'])
                continue
            if dry_run:
                item['status'] = 'would_create' if needs_version else 'would_update'
                item['would_publish'] = needs_publish
                continue
            try:
                with conn.transaction():
                    version = manage_pack(conn, owner, 'import', payload=pack) if needs_version else current
                    if not same_hub:
                        grouping(conn, hub)
                    if needs_publish:
                        version = manage_pack(conn, owner, 'publish', version_id=version['id'])
                item.update(status='created' if needs_version else 'updated', created=needs_version,
                            published=needs_publish, version_code=version['version_code'], version_status=version['status'])
            except (PackConflict, PackNotFound, ValueError, DataError, IntegrityError) as exc:
                item['errors'].append(str(exc) if isinstance(exc, (PackConflict, ValueError)) else 'ثبت بسته در پایگاه داده ناموفق بود.')
    return _report(results, dry_run, publish)
