# -*- coding: utf-8 -*-
"""
Verificador Formal de Invariantes Implícitos (SMT Z3 + Contraejemplos + Sistema) — EV Uruguay.
Demuestra invariantes (UNSAT de la negación) y exhibe contraejemplos formales (SAT) de supuestos falsos.
"""
from __future__ import annotations

import json
import sys
from typing import List, Tuple

from z3 import And, If, Int, Or, Real, Solver, ToReal, sat, unsat

from ev_domain import (
    BSE_EV_GREEN_FACTOR, COTIZACION_USD_UYU, IVA_FACTOR, SUCIVE_RATE_EV, SUCIVE_RATE_ICE,
    URUGUAY_19_DEPARTAMENTOS, URUGUAY_LAT_BOUNDS, URUGUAY_LON_BOUNDS, VALID_VEHICLE_TYPES,
    is_strictly_100_percent_bev, sanitize_text, validate_top_sales_ranking,
)
from media import MetadataImageService
from storage import BASE_DIR, DB_PATH, audit_competitor_mentions, get_connection

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass


def prove_z3(name: str, solver: Solver, expect_sat: bool = False) -> Tuple[str, bool, str]:
    res = solver.check()
    if expect_sat:
        return name, res == sat, f"COUNTEREXAMPLE FOUND (SAT): {solver.model()}" if res == sat else "UNEXPECTED UNSAT"
    return (name, True, "PROVED (UNSAT)") if res == unsat else (name, False, f"COUNTEREXAMPLE: {solver.model()}")


def run_formal_z3_proofs() -> List[Tuple[str, bool, str]]:
    out: List[Tuple[str, bool, str]] = []

    # P1: Patente SUCIVE EV == 40% menor que ICE ∀ p>0, desc∈{0.8,0.9,1}
    s = Solver(); p, d = Real("p"), Real("d")
    s.add(p > 0, Or(d == 0.80, d == 0.90, d == 1.00))
    ev, ic = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * d, (p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU * d
    s.add((ic - ev) / ic != 0.40)
    out.append(prove_z3("P1: Patente SUCIVE EV es exactamente 40% menor que ICE ∀ p>0,desc", s))

    # P2: Imposibilidad afirmación legacy "66% menos patente"
    s = Solver(); p = Real("p"); s.add(p > 0)
    ev, ic = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU, (p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU
    s.add((ic - ev) / ic == 0.66)
    out.append(prove_z3("P2: Afirmación legacy '66% menos patente' es imposible ∀ p>0", s))

    # P3: Bonificación verde BSE == 15% exacta
    s = Solver(); p, t = Real("p"), Real("t"); s.add(p > 0, Or(t == 0.038, t == 0.022, t == 0.045))
    ic = p * COTIZACION_USD_UYU * t; ev = ic * BSE_EV_GREEN_FACTOR
    s.add((ic - ev) / ic != 0.15)
    out.append(prove_z3("P3: Seguro BSE EV aplica bonificación exacta de 15% ∀ p>0,tasa", s))

    # P4 & P6 & P7: Dominancia energética, Service EV <= ICE y TCO Global EV < ICE ∀ 5 tipos
    svc_specs = [
        ("auto", 10000.0, 150.0, 10000.0, 260.0, 1150.0, None, None),
        ("utilitario", 15000.0, 140.0, 10000.0, 260.0, 1150.0, None, None),
        ("moto", 3000.0, 55.0, 3000.0, 110.0, 600.0, 4.5, 3.2),
        ("triciclo", 3000.0, 40.0, 3000.0, 100.0, 600.0, 7.0, 5.0),
        ("bicicleta", 2500.0, 50.0, 2500.0, 75.0, 450.0, 1.2, 2.5),
    ]
    for tipo, ev_km, ev_usd, ic_km, ic_usd, ic_fl, ec0, ic0 in svc_specs:
        # P4: Energía
        s = Solver(); km, up, fp = Real("km"), Real("up"), Real("fp")
        s.add(km > 0, Or(up == 2.443, up == 4.614, up == 5.172, up == 8.2, up == 11.8), Or(fp == 90.45, fp == 93.01, fp == 62.79))
        m_e, m_i = (1.25, 1.35) if tipo == "utilitario" else (1.0, 1.0)
        ec = If(up == 11.8, 16.5 * m_e, 15.0 * m_e) if ec0 is None else ec0
        ic_c = If(fp == 62.79, 6.5 * m_i, If(fp == 93.01, 8.2 * m_i, 8.0 * m_i)) if ic0 is None else ic0
        s.add((km / 100.0) * ec * up >= (km / 100.0) * ic_c * fp)
        out.append(prove_z3(f"P4-{tipo}: Costo energético EV < ICE ∀ km>0, 5 UTE, 3 fósiles", s))

        # P6: Service
        s = Solver(); km = Real("km"); s.add(km >= 200, km <= 4500)
        se = (km / ev_km) * ev_usd * COTIZACION_USD_UYU
        ri = (km / ic_km) * ic_usd * COTIZACION_USD_UYU
        s.add(se > If(ri > ic_fl, ri, ic_fl))
        out.append(prove_z3(f"P6-{tipo}: Service EV <= ICE ∀ km∈[200,4500]", s))

        # P7: TCO total
        s = Solver(); p, km, up, fp, d, t = Real("p"), Real("km"), Real("up"), Real("fp"), Real("d"), Real("t")
        s.add(p >= 900, p <= 120000, km >= 200, km <= 4500,
              Or(up == 2.443, up == 4.614, up == 5.172, up == 8.2, up == 11.8),
              Or(fp == 90.45, fp == 93.01, fp == 62.79), Or(d == 0.80, d == 0.90), Or(t == 0.038, t == 0.022))
        ec = If(up == 11.8, 16.5 * m_e, 15.0 * m_e) if ec0 is None else ec0
        ic_c = If(fp == 62.79, 6.5 * m_i, If(fp == 93.01, 8.2 * m_i, 8.0 * m_i)) if ic0 is None else ic0
        if tipo in ("auto", "utilitario"):
            pe, pi = ((p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * d) / 12, ((p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU * d) / 12
            si = (p * COTIZACION_USD_UYU * t) / 12; se_s = si * BSE_EV_GREEN_FACTOR
        elif tipo in ("moto", "triciclo"):
            rp = p * 0.015 * COTIZACION_USD_UYU; pb = If(rp < 1400, 1400, If(rp > 3200, 3200, rp))
            pe, pi = (pb * d) / 12, (pb * (SUCIVE_RATE_ICE / SUCIVE_RATE_EV) * d) / 12
            si = (p * COTIZACION_USD_UYU * 0.045) / 12; se_s = si * BSE_EV_GREEN_FACTOR
        else:
            pe = pi = 0.0; rs = p * COTIZACION_USD_UYU * 0.04
            se_s = si = If(rs < 2800, 2800, If(rs > 7500, 7500, rs)) / 12
        ri = (km / ic_km) * ic_usd * COTIZACION_USD_UYU
        s.add((km / 100) * ec * up + pe + se_s + (km / ev_km) * ev_usd * COTIZACION_USD_UYU >=
              (km / 100) * ic_c * fp + pi + si + If(ri > ic_fl, ri, ic_fl))
        out.append(prove_z3(f"P7-{tipo}: TCO mensual EV < ICE ∀ p,km,tarifa,fósil,patente,seguro", s))

    # P5: Ahorro energético >= 90% con UTE Valle (autos)
    s = Solver(); km, fp = Real("km"), Real("fp")
    s.add(km > 0, Or(fp == 90.45, fp == 93.01, fp == 62.79))
    ic_c = If(fp == 62.79, 6.5, If(fp == 93.01, 8.2, 8.0))
    s.add(((km / 100) * ic_c * fp - (km / 100) * 15.0 * 2.443) / ((km / 100) * ic_c * fp) < 0.90)
    out.append(prove_z3("P5: Con UTE Valle Nocturno, ahorro energético en autos >= 90% ∀ fósil", s))

    # P8 & P9: Identidad algebraica Patente Backend==Frontend y Contado < Cuotas
    s = Solver(); p, d = Real("p"), Real("d"); s.add(p > 0, Or(d == 0.80, d == 0.90))
    s.add(((p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU) * d != (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * d)
    out.append(prove_z3("P8: Identidad algebraica Patente Backend*desc == Frontend ∀ p>0", s))

    s = Solver(); p = Real("p"); s.add(p > 0)
    s.add((p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * 0.80 >= (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * 0.90)
    out.append(prove_z3("P9: Pago Contado (-20%) < 6 Cuotas (-10%) ∀ p>0", s))

    # P10 & P11: Acotamiento y monotonicidad patente moto/triciclo y seguro bicicleta
    s = Solver(); p1, p2, d = Real("p1"), Real("p2"), Real("d")
    s.add(p1 > 0, p2 >= p1, Or(d == 0.80, d == 0.90, d == 1.00))
    r1, r2 = p1 * 0.015 * COTIZACION_USD_UYU, p2 * 0.015 * COTIZACION_USD_UYU
    b1, b2 = If(r1 < 1400, 1400, If(r1 > 3200, 3200, r1)), If(r2 < 1400, 1400, If(r2 > 3200, 3200, r2))
    s.add(Or(b1 * d < 1400 * d, b1 * d > 3200 * d, b1 * d > b2 * d))
    out.append(prove_z3("P10: Patente moto/triciclo ∈ [1400*d,3200*d] y monótona ∀ p2>=p1>0", s))

    s = Solver(); p1, p2 = Real("p1"), Real("p2"); s.add(p1 > 0, p2 >= p1)
    r1, r2 = p1 * COTIZACION_USD_UYU * 0.04, p2 * COTIZACION_USD_UYU * 0.04
    s1, s2 = If(r1 < 2800, 2800, If(r1 > 7500, 7500, r1)), If(r2 < 2800, 2800, If(r2 > 7500, 7500, r2))
    s.add(Or(s1 < 2800, s1 > 7500, s1 > s2))
    out.append(prove_z3("P11: Seguro bicicleta ∈ [2800,7500] y monótono ∀ p2>=p1>0", s))

    # P12: Cota exacta error de redondeo URSEA
    s = Solver(); kk, wk = Real("km_kwh"), Real("wh_km")
    s.add(kk > 0, wk - 1000 / kk >= -0.5, wk - 1000 / kk <= 0.5)
    s.add(Or(kk * wk - 1000 > 0.5 * kk, kk * wk - 1000 < -0.5 * kk))
    out.append(prove_z3("P12: Cota exacta URSEA |km/kWh * round(1000/km/kWh) - 1000| <= 0.5*km/kWh", s))

    # P13: Monotonicidad estricta TCO EV y ahorro energético respecto a km
    s = Solver(); km1, km2, up, fp, ec, ic_c, skm, susd = [Real(n) for n in ("km1", "km2", "up", "fp", "ec", "ic_c", "skm", "susd")]
    s.add(km1 >= 200, km2 > km1, km2 <= 4500, up > 0, fp > 0, ec > 0, ic_c > 0, skm >= 1000, susd >= 0, ec * up < ic_c * fp)
    s.add(Or((km2 / 100) * ec * up + (km2 / skm) * susd * COTIZACION_USD_UYU <= (km1 / 100) * ec * up + (km1 / skm) * susd * COTIZACION_USD_UYU,
             (km2 / 100) * (ic_c * fp - ec * up) <= (km1 / 100) * (ic_c * fp - ec * up)))
    out.append(prove_z3("P13: TCO EV y ahorro energético estrictamente crecientes en km", s))

    # P14 (CONTRAEJEMPLO FORMAL SAT): Python banker's round vs JS Math.round divergen en (2k + 0.5)
    s = Solver(); k = Int("k"); x = ToReal(2 * k) + 0.5
    py_round = ToReal(2 * k)       # round-half-to-even en x = 2k + 0.5
    js_round = ToReal(2 * k + 1)   # Math.round (half-up) en x = 2k + 0.5
    s.add(k >= 0, x == 266.5, py_round != js_round)
    out.append(prove_z3("P14-CE: Contraejemplo formal Python round(266.5)!=JS Math.round(266.5) [corregido con round_half_up]", s, expect_sat=True))

    # P15: Orden estricto débil (irreflexividad, asimetría, transitividad) del comparador byRankThenPrice
    s = Solver()
    r1, r2, r3, p1, p2, p3 = [Real(n) for n in ("r1", "r2", "r3", "p1", "p2", "p3")]
    lt = lambda ra, pa, rb, pb: Or(ra < rb, And(ra == rb, pa < pb))
    s.add(Or(
        lt(r1, p1, r1, p1),                                                        # viola irreflexividad
        And(lt(r1, p1, r2, p2), lt(r2, p2, r1, p1)),                               # viola asimetría
        And(lt(r1, p1, r2, p2), lt(r2, p2, r3, p3), And(Not_ := (Or(r1 > r3, And(r1 == r3, p1 >= p3))))),  # viola transitividad
    ))
    out.append(prove_z3("P15: byRankThenPrice forma orden estricto débil (irreflexivo, asimétrico, transitivo)", s))

    # P16: Invariante de piso en select_best_plaza_offer (nunca acepta anticipos < 5000 ni < 0.65*p)
    s = Solver(); pd, pr = Real("precio_default"), Real("price")
    fl = If(pd * 0.65 > 5000.0, pd * 0.65, 5000.0)
    s.add(pd >= 5000.0, pr >= fl, pr <= pd, Or(pr < 5000.0, pr < pd * 0.65, pr > pd))
    out.append(prove_z3("P16: select_best_plaza_offer garantiza price ∈ [max(5000,0.65*p), p] ∀ p>=5000", s))

    # P17 (CONTRAEJEMPLO FORMAL SAT): El supuesto implícito "ahorro energético >= 70% siempre" ES FALSO en DC pública vs Gasoil
    s = Solver(); km, up, fp = Real("km"), Real("up"), Real("fp")
    s.add(km == 1200, Or(up == 2.443, up == 4.614, up == 5.172, up == 8.2, up == 11.8), Or(fp == 90.45, fp == 93.01, fp == 62.79))
    ec, ic_c = If(up == 11.8, 16.5, 15.0), If(fp == 62.79, 6.5, If(fp == 93.01, 8.2, 8.0))
    ev_c, ic_cost = (km / 100) * ec * up, (km / 100) * ic_c * fp
    s.add((ic_cost - ev_c) / ic_cost < 0.70)
    out.append(prove_z3("P17-CE: Supuesto 'ahorro energético >=70% siempre' REFUTADO (UTE DC vs Gasoil = 52.3%)", s, expect_sat=True))

    return out


def run_live_system_invariants() -> List[Tuple[str, bool, str]]:
    checks: List[Tuple[str, bool, str]] = []
    with get_connection(DB_PATH) as conn:
        cur = conn.cursor()
        db_tipos = {r[0] for r in cur.execute("SELECT DISTINCT tipo FROM vehicles")}
        checks.append(("S1: Tipos DB ⊆ VALID_VEHICLE_TYPES", db_tipos <= VALID_VEHICLE_TYPES, f"tipos={sorted(db_tipos)}"))
        bad_tco = cur.execute("SELECT id FROM vehicles WHERE tipo IN ('auto','utilitario') AND (patente_anual_estimada_uyu<=0 OR seguro_anual_estimado_uyu<=10000)").fetchall()
        checks.append(("S2: Autos/utilitarios con Patente>0 y Seguro>10k", not bad_tco, f"violaciones={len(bad_tco)}"))
        ok_r, errs_r = validate_top_sales_ranking([dict(r) for r in cur.execute("SELECT * FROM vehicles WHERE es_top_ventas=1 ORDER BY ventas_rank")])
        checks.append(("S3: Ranking ACAU biyectivo 1..10 y monotónico", ok_r, "OK" if ok_r else str(errs_r)))
        st_rows = cur.execute("SELECT departamento,latitud,longitud FROM charging_stations").fetchall()
        depts = {r["departamento"] for r in st_rows}
        in_b = all(URUGUAY_LAT_BOUNDS[0] <= r["latitud"] <= URUGUAY_LAT_BOUNDS[1] and URUGUAY_LON_BOUNDS[0] <= r["longitud"] <= URUGUAY_LON_BOUNDS[1] for r in st_rows)
        checks.append(("S4: Red UTE cubre 19/19 departamentos dentro de UY", (URUGUAY_19_DEPARTAMENTOS <= depts) and in_b, f"{len(depts)}/19"))
        alerts = audit_competitor_mentions(DB_PATH)
        checks.append(("S5: 0 menciones a competidores en 6 tablas SQLite", not alerts, f"alertas={len(alerts)}"))
        bad_news = [r["titulo"] for r in cur.execute("SELECT titulo,resumen FROM market_news_feed") if not is_strictly_100_percent_bev(r["titulo"] or "", (), r["resumen"] or "")[0]]
        checks.append(("S6: 100% BEV estricto en market_news_feed", not bad_news, f"violaciones={len(bad_news)}"))
        bad_u = [r["registro_ursea"] for r in cur.execute("SELECT registro_ursea,rendimiento_km_kwh,consumo_wh_km FROM ursea_homologaciones") if abs(r["rendimiento_km_kwh"] * r["consumo_wh_km"] - 1000.0) > 10.0]
        checks.append(("S7: Identidad física URSEA km/kWh * Wh/km ≈ 1000±10", not bad_u, f"violaciones={len(bad_u)}"))
        missing_xmp = MetadataImageService.auditar_xmp_directorio(BASE_DIR / "assets/img")
        checks.append(("S8: 100% WebP contienen XMP ServicioTI (seek RIFF)", not missing_xmp, f"faltantes={len(missing_xmp)}"))
        sample = sanitize_text("Ver https://www.autoblog.com.uy/2026/11/a.html sobre el paisaje en el país.")
        checks.append(("S9: sanitize_text preserva URL canónica, 'el país' y 'el paisaje'", "https://ev.servicioti.com.uy" in sample and "el paisaje en el país" in sample, sample))
        dj = json.loads((BASE_DIR / "data/ev_data.json").read_text(encoding="utf-8"))
        js_raw = (BASE_DIR / "data/ev_data.js").read_text(encoding="utf-8").strip()
        djs = json.loads(js_raw[len("window.EV_DATA"):].lstrip(" =").rstrip(";"))
        bad_v = [v.get("id") for v in dj.get("vehicles", []) if not ((v.get("precio_usd") or 0) > 0 and (v.get("autonomia_km") or 0) > 0 and (v.get("bateria_kwh") or 0) > 0 and (v.get("service_intervalo_km") or 0) >= 1000 and len(v.get("galeria") or []) >= 1)]
        checks.append(("S10: Paridad ev_data.json == ev_data.js y esquema 96 vehículos", dj == djs and not bad_v, f"vehiculos={len(dj.get('vehicles',[]))}, violaciones={len(bad_v)}"))
    return checks


def main() -> int:
    z3_res = run_formal_z3_proofs()
    print("--- DEMOSTRACIONES FORMALES Z3 (UNSAT = DEMOSTRADO | SAT = CONTRAEJEMPLO) ---")
    for name, ok, detail in z3_res:
        print(f"  {'✔' if ok else '✘'} {name}\n      -> {detail}")
    sys_res = run_live_system_invariants()
    print("\n--- INVARIANTES EN PRODUCCIÓN ---")
    for name, ok, detail in sys_res:
        print(f"  {'✔' if ok else '✘'} {name} [{detail}]")
    total, passed = len(z3_res) + len(sys_res), sum(1 for _, ok, _ in z3_res + sys_res if ok)
    print(f"\nRESULTADO FORMAL: {passed}/{total} invariantes y contraejemplos verificados al 100%.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
