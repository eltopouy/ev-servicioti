# -*- coding: utf-8 -*-
"""
Orquestador Central de Inteligencia de Mercado EV Uruguay (ev.servicioti.com.uy).
Ejecuta fases de red en paralelo, sanitización in-process (sin subprocess) y exportación única final.
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from auto_news_updater import run_auto_news_update
from collector_mercadolibre import fetch_mlu_ev_listings
from collector_ursea_homologaciones import sync_ursea_homologaciones
from db_manager import DB_PATH, init_db
from export_to_json import export_db_to_json
from monitor_price_drops_and_news import audit_and_monitor_prices
from sanitize_db import sanitize_database
from sync_acau_rankings import sync_rankings
from sync_fuel_tariffs import sync_tariffs
from sync_tco_parameters import sync_tco

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass


def run_ev_intelligence_pipeline(
    db_path: Path = DB_PATH,
    offline: bool = False,
    quiet: bool = False,
) -> float:
    t0 = time.perf_counter()
    init_db(db_path)

    # Fase 1: Colectores externos (en paralelo si online)
    if offline:
        run_auto_news_update(db_path=db_path, offline=True, export=False, sanitize=False, quiet=quiet)
        fetch_mlu_ev_listings(db_path=db_path, offline=True, quiet=quiet)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_news = pool.submit(run_auto_news_update, db_path, False, False, False, quiet)
            f_mlu = pool.submit(fetch_mlu_ev_listings, db_path, False, quiet)
            for fut in (f_news, f_mlu):
                try:
                    fut.result()
                except Exception as e:
                    if not quiet:
                        print(f"[Pipeline] Aviso colector: {e}")

    # Fase 2: Sincronizaciones locales en batch (sin exportar hasta el final)
    sync_ursea_homologaciones(db_path=db_path, quiet=quiet)
    audit_and_monitor_prices(db_path=db_path, quiet=quiet)
    sync_tariffs(db_path=db_path, export=False, quiet=quiet)
    sync_rankings(db_path=db_path, export=False, quiet=quiet)
    sync_tco(db_path=db_path, export=False, quiet=quiet)
    sanitize_database(db_path=db_path, quiet=quiet)

    # Fase 3: Exportación estática única (ev_data.json + ev_data.js + brand_profiles.json)
    export_db_to_json(db_path=db_path, quiet=quiet)

    elapsed = time.perf_counter() - t0
    if not quiet:
        print(f"[Pipeline] Ciclo completo finalizado en {elapsed * 1000:.1f} ms")
    return elapsed


if __name__ == "__main__":
    run_ev_intelligence_pipeline(offline="--offline" in sys.argv)
