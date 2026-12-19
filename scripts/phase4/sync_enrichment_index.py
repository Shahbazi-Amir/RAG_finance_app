#!/usr/bin/env python3
"""Reconcile pending enrichment revisions using an authorized admin owner."""

import argparse
import json
import os
from pathlib import Path
import sys

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.phase4.enrichment.reindex import list_sync, sync_item
from src.phase4.enrichment.service import EnrichmentError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="Authorized phase4 admin owner ID")
    parser.add_argument("--item", help="Reconcile a specific draft UUID, including already synced items")
    args = parser.parse_args()
    dsn = os.getenv("DB_APP_DSN")
    if not dsn:
        parser.error("DB_APP_DSN is required")
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("SELECT set_config('app.owner_id',%s,false)", (args.owner,))
            if args.item:
                ids = [args.item]
            else:
                # Snapshot IDs before applying; failed items stay pending for retry.
                ids, offset = [], 0
                while batch := list_sync(conn, pending_only=True, offset=offset):
                    ids.extend(item["id"] for item in batch)
                    offset += len(batch)
            failed = False
            for ident in ids:
                result = sync_item(conn, ident)
                print(json.dumps(result, ensure_ascii=False))
                failed |= result["sync_status"] != "synced"
            return int(failed)
    except (EnrichmentError, psycopg.Error, ValueError):
        print("ENRICHMENT_SYNC_UNAVAILABLE", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
