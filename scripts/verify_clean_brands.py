# -*- coding: utf-8 -*-
"""Auditor rápido de ausencia total de menciones a competidores en SQLite."""

from sanitize_db import audit_competitor_mentions

if __name__ == "__main__":
    alerts = audit_competitor_mentions()
    print(f"Total de menciones encontradas: {len(alerts)}")
    for table, rid, col, preview in alerts:
        print(f"  [{table}] ID: {rid} | Col: {col} | Valor: {preview}")
