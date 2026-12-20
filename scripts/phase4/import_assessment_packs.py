#!/usr/bin/env python3
"""Preview or import assessment packs using the owner-scoped application role."""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.phase4.assessments.bulk_import import import_packs
from src.phase4.assessments.packs import PackForbidden


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='Preview without changing the catalog (default).')
    mode.add_argument('--apply', action='store_true', help='Write validated packs and hub metadata.')
    parser.add_argument('--publish', action='store_true', help='Publish only packs that pass the publication gate.')
    parser.add_argument('--actor-owner-id', required=True)
    parser.add_argument('--dsn', default=os.getenv('DB_APP_DSN') or os.getenv('PHASE4_MIGRATION_DSN'))
    parser.add_argument('--report-json', type=Path)
    args = parser.parse_args(argv)
    if not args.dsn:
        parser.error('Provide --dsn or DB_APP_DSN / PHASE4_MIGRATION_DSN.')
    try:
        with psycopg.connect(args.dsn, autocommit=True, row_factory=dict_row) as conn:
            report = import_packs(conn, args.actor_owner_id, args.input, dry_run=not args.apply, publish=args.publish)
    except (OSError, ValueError, csv.Error) as exc:
        print(f'Import failed: {exc}', file=sys.stderr)
        return 2
    except PackForbidden:
        print('Import failed: an active coach administrator is required.', file=sys.stderr)
        return 2
    except psycopg.Error:
        print('Import failed: database operation failed.', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report_json:
        try:
            args.report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        except OSError:
            print('Could not write JSON report.', file=sys.stderr)
            return 2
    return int(bool(report['invalid'] or report['duplicates'] or args.publish and report['publish_blocked']))


if __name__ == '__main__':
    sys.exit(main())
