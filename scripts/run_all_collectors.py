# -*- coding: utf-8 -*-
"""
Punto de entrada de ejecutar_colectores.bat para EV Uruguay (ev.servicioti.com.uy).
Actualiza cargadores UTE (19/19 departamentos) y ejecuta el pipeline completo sin destruir datos.
"""

from __future__ import annotations

import sys

from map_chargers_sync import seed_chargers
from orchestrator_ev_intelligence import run_ev_intelligence_pipeline

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def run_pipeline(offline: bool = False) -> None:
    seed_chargers(export=False)
    run_ev_intelligence_pipeline(offline=offline)


if __name__ == "__main__":
    run_pipeline(offline="--offline" in sys.argv)
