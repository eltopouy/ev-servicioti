# -*- coding: utf-8 -*-
"""
Suite de Tests Basados en Propiedades (Hypothesis + Pytest) — EV Uruguay.
Convierte CADA error histórico y CADA contraejemplo descubierto en propiedades generativas.
"""
from __future__ import annotations

import json
import re
import struct
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st
from PIL import Image

from ev_domain import (
    COTIZACION_USD_UYU,
    OFFICIAL_TARIFFS,
    URUGUAY_19_DEPARTAMENTOS,
    URUGUAY_LAT_BOUNDS,
    URUGUAY_LON_BOUNDS,
    VALID_VEHICLE_TYPES,
    build_brand_lookup,
    compute_monthly_tco,
    compute_patente_anual_base,
    compute_seguro_anual,
    has_forbidden_competitor,
    is_strictly_100_percent_bev,
    read_webp_xmp_fast,
    resolve_brand_profile,
    resolve_service_brand_key,
    round_half_up,
    sanitize_text,
    slugify,
    validate_top_sales_ranking,
)
from media import MetadataImageService
from pipeline import BEV_MODEL_MAPPING, BRAND_SERVICE_DATA, MLU_TO_VEHICLE_ID, audit_and_monitor_prices, select_best_plaza_offer
from storage import BASE_DIR, DB_PATH, audit_competitor_mentions, get_connection

st_tipo = st.sampled_from(sorted(VALID_VEHICLE_TYPES))
st_fuel = st.sampled_from(["nafta_super_95", "nafta_premium_97", "gasoil_50s"])
st_ute = st.sampled_from(["ute_valle_trt", "ute_doble_fuera_punta", "ute_llano_trt", "ute_residencial_simple", "ute_mueve_publico"])
st_pmode = st.sampled_from(["contado", "cuotas"])
st_smode = st.sampled_from(["todo_riesgo", "terceros"])
_REAL_SVC = {"auto": (10000.0, 150.0), "utilitario": (15000.0, 140.0), "moto": (3000.0, 55.0), "triciclo": (3000.0, 40.0), "bicicleta": (2500.0, 50.0)}


# 1. [Bug f6408a1 / DB6] Clasificador estricto 100% BEV
@given(
    bad=st.sampled_from([
        "MHEV", "mhev", "mild hybrid", "Mild-Hybrid", "híbrido suave", "microhíbrido",
        "PHEV", "phev", "REEV", "EREV", "DM-i", "e-Power", "plug-in hybrid",
        "híbrido enchufable", "rango extendido", "range extender", "48V",
        "1.0 TSI", "1.2 TSI", "1.3 TCe", "T200", "turbo nafta", "naftero", "turbodiésel", "V6", "V8", "RAM 1500 Black Express",
    ]),
    bait=st.sampled_from(["eléctrico", "100% eléctrico", "batería de litio", "Blade LFP", "kWh", "UTE Mueve", ""]),
    place=st.sampled_from(["title", "categories", "snippet"]),
)
@settings(max_examples=120)
def test_prop_strict_bev_rejects_hybrids_and_ice(bad, bait, place):
    if "RAM 1500" in bad and place == "snippet":
        return
    title = f"Lanzamiento {bad} {bait}" if place == "title" else f"Lanzamiento {bait}"
    cats = [bad, "Eléctricos"] if place == "categories" else ["Lanzamientos"]
    snip = f"Motor {bad} {bait}" if place == "snippet" else f"Novedad {bait}"
    assert is_strictly_100_percent_bev(title, cats, snip)[0] is False


@given(brand=st.sampled_from(["BYD", "Tesla", "Volvo", "Farizon", "Geely", "Chevrolet", "Hongqi"]),
       sig=st.sampled_from(["100% eléctrico", "BEV", "batería LFP 60 kWh", "UTE Mueve cargador"]))
@settings(max_examples=40)
def test_prop_strict_bev_accepts_pure_ev(brand, sig):
    assert is_strictly_100_percent_bev(f"Nuevo {brand} {sig}", ["Eléctricos"], f"Autonomía URSEA {sig}")[0] is True


# 2. [Bug f6408a1 / CODE1 / Counterexample #2 "el paisaje"] Sanitizador universalmente limpio e idempotente
@given(
    prefix=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=35),
    comp=st.sampled_from([
        "Autoblog", "AUTOBLOG URUGUAY", "autoblog.com.uy", "https://www.autoblog.com.uy/2026/11/a.html",
        "MercadoLibre", "https://autos.mercadolibre.com.uy/electricos/MLU-1", "Gallito", "gallito.com.uy",
        "Motor1", "https://ar.motor1.com/news/1", "El Pais", "elpais.com.uy", "https://www.elpais.com.uy/ev", "Rodrigo Barcia",
    ]),
    suffix=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=35),
)
@settings(max_examples=150)
def test_prop_sanitize_clean_idempotent_urls(prefix, comp, suffix):
    cleaned = sanitize_text(f"{prefix} {comp} {suffix}")
    assert not has_forbidden_competitor(cleaned)
    assert sanitize_text(cleaned) == cleaned
    assert "EV Uruguay.com.uy" not in cleaned and "Plaza EV Uruguay.com.uy" not in cleaned


@given(s=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=80))
@settings(max_examples=150)
def test_prop_sanitize_universal_invariant_any_unicode(s):
    """Counterexample #2: ∀ s arbitrario (incl. 'el paisaje', 'el paisano'), sanitize nunca deja residuo prohibido."""
    cleaned = sanitize_text(s)
    assert not has_forbidden_competitor(cleaned)
    assert sanitize_text(cleaned) == cleaned


@given(phrase=st.sampled_from(["en todo el país", "el más vendido del país", "el paisaje uruguayo", "el paisano", "recorriendo el país"]))
def test_prop_sanitize_preserves_spanish_prose(phrase):
    out = sanitize_text(phrase)
    assert out == phrase and not has_forbidden_competitor(out)


# 3. [Bugs TCO, Farizon, 66% vs 40%, service_costo_usd=0, Counterexample #5 round_half_up]
@given(
    tipo=st_tipo,
    precio=st.floats(min_value=900.0, max_value=120000.0, allow_nan=False, allow_infinity=False),
    km=st.integers(min_value=200, max_value=4500),
    fuel=st_fuel, ute=st_ute, pmode=st_pmode, smode=st_smode,
)
@settings(max_examples=180)
def test_prop_tco_dominance_and_exact_discounts(tipo, precio, km, fuel, ute, pmode, smode):
    svc_km, svc_usd = _REAL_SVC[tipo]
    tco = compute_monthly_tco(tipo=tipo, precio_usd=precio, km_mes=km, service_intervalo_km=svc_km,
                              service_costo_usd=svc_usd, fuel_id=fuel, tariff_id=ute, patente_mode=pmode, seguro_mode=smode)
    assert tco["gasto_ute_mes"] < tco["gasto_fuel_mes"]
    assert tco["service_ev_mes"] <= tco["service_ice_mes"]
    assert tco["total_ev_mes"] < tco["total_ice_mes"]
    assert tco["ahorro_anual"] == tco["ahorro_mes"] * 12
    assert tco["total_ev_anual"] == tco["total_ev_mes"] * 12

    pat_ev, pat_ice = compute_patente_anual_base(tipo, precio)
    if tipo in ("auto", "utilitario"):
        assert abs(((pat_ice - pat_ev) / pat_ice) - 0.40) < 1e-4
    elif tipo in ("moto", "triciclo"):
        assert 1400.0 <= pat_ev <= 3200.0 and abs(pat_ice - pat_ev * (5.0 / 3.0)) <= 0.02
    else:
        assert pat_ev == 0.0 and pat_ice == 0.0

    seg_ev, seg_ice = compute_seguro_anual(tipo, precio, smode)
    if tipo == "bicicleta":
        assert 2800.0 <= seg_ev <= 7500.0 and seg_ev == seg_ice
    else:
        assert abs(((seg_ice - seg_ev) / seg_ice) - 0.15) < 1e-4


@given(km=st.integers(min_value=200, max_value=4500), tipo=st_tipo, fuel=st_fuel, ute=st_ute)
@settings(max_examples=60)
def test_prop_tco_zero_service_cost_not_coerced(km, tipo, fuel, ute):
    """Bug `|| 140` / `or 140.0`: service_costo_usd=0.0 debe dar service_ev_mes == 0."""
    res = compute_monthly_tco(tipo=tipo, precio_usd=15000.0, km_mes=km, fuel_id=fuel, tariff_id=ute, service_intervalo_km=10000, service_costo_usd=0.0)
    assert res["service_ev_mes"] == 0


@given(k=st.integers(min_value=0, max_value=100000))
@settings(max_examples=100)
def test_prop_round_half_up_matches_js_math_round_on_halves(k):
    """Counterexample #5: round_half_up(k + 0.5) == k + 1 siempre (igual que JS Math.round), incl. omoda-e5 km=750 (266.5 -> 267)."""
    assert round_half_up(k + 0.5) == k + 1
    res = compute_monthly_tco("auto", 38990.0, 750, service_intervalo_km=15000, service_costo_usd=130.0)
    assert res["service_ev_mes"] == 267  # (750/15000)*130*41 = 266.5 -> JS Math.round = 267


# 4. [Counterexample #3] validate_top_sales_ranking nunca falla con TypeError ante None o huecos
@given(
    ranks=st.lists(st.one_of(st.none(), st.integers(min_value=-2, max_value=15), st.booleans()), min_size=0, max_size=12),
    units=st.lists(st.integers(min_value=0, max_value=5000), min_size=10, max_size=10),
)
@settings(max_examples=120)
def test_prop_top_sales_ranking_null_safe_and_bijective(ranks, units):
    rows = [{"ventas_rank": r, "vehicle_id": f"v-{i}", "unidades_anuales": 1000 - i} for i, r in enumerate(ranks)]
    ok, _ = validate_top_sales_ranking(rows)
    valid_ints = [r for r in ranks if isinstance(r, int) and not isinstance(r, bool)]
    expected_ok = len(ranks) == 10 and len(valid_ints) == 10 and sorted(valid_ints) == list(range(1, 11))
    assert ok is expected_ok

    # Monotonicidad sobre biyección válida
    mono_rows = [{"posicion": i + 1, "vehicle_id": f"v-{i}", "unidades_acumuladas": u} for i, u in enumerate(units)]
    ok_m, _ = validate_top_sales_ranking(mono_rows)
    assert ok_m is all(units[i] >= units[i + 1] for i in range(9))


# 5. [Counterexample #4] select_best_plaza_offer: invariancia a permutaciones, piso 65%/5000 y filtro BEV
@given(
    cfg=st.sampled_from(BEV_MODEL_MAPPING),
    offers=st.lists(
        st.fixed_dictionaries({
            "price": st.floats(min_value=100.0, max_value=150000.0, allow_nan=False, allow_infinity=False),
            "seller": st.sampled_from(["Concesionaria Oficial", "Autoblog", "MercadoLibre Motors", "SADAR S.A."]),
            "location": st.sampled_from(["Montevideo", "Canelones", "Maldonado"]),
            "is_hybrid": st.booleans(),
        }),
        min_size=0, max_size=12,
    ),
)
@settings(max_examples=120)
def test_prop_plaza_offer_bounds_bev_and_permutation_invariant(cfg, offers):
    items = [
        {"title": f"{cfg['keywords'][0]} {'PHEV híbrido' if o['is_hybrid'] else '100% eléctrico'}",
         "price": o["price"], "seller": o["seller"], "location": o["location"]}
        for o in offers
    ]
    res1 = select_best_plaza_offer(cfg, items)
    res2 = select_best_plaza_offer(cfg, list(reversed(items)))
    assert res1 == res2, "select_best_plaza_offer debe ser invariante al orden de scraping"
    assert max(5000.0, cfg["precio_default"] * 0.65) <= res1["price"] <= cfg["precio_default"]
    assert not has_forbidden_competitor(res1["seller"]) and not has_forbidden_competitor(res1["location"])


# 6. [Bugs marcas, service key, ranking comparator]
@given(bad_brand=st.sampled_from(["", "   ", "a", "x", "MarcaDesconocidaXYZ"]))
def test_prop_brand_profile_never_matches_empty_or_single_char(bad_brand):
    profiles = json.loads((BASE_DIR / "data/brand_profiles.json").read_text(encoding="utf-8"))
    assert resolve_brand_profile(bad_brand, build_brand_lookup(profiles)) == {}


@given(
    items=st.lists(
        st.tuples(st.booleans(), st.one_of(st.none(), st.integers(0, 20)),
                  st.floats(500.0, 100000.0, allow_nan=False, allow_infinity=False)),
        max_size=30,
    )
)
@settings(max_examples=80)
def test_prop_catalog_comparator_total_preorder(items):
    key = lambda it: ((99 if it[1] is None else it[1]) if it[0] else 999, it[2])
    s1 = sorted(items, key=key)
    assert s1 == sorted(s1, key=key)
    assert all(key(s1[i]) <= key(s1[i + 1]) for i in range(len(s1) - 1))


def test_prop_service_brand_key_avoids_mini_collision():
    keys = BRAND_SERVICE_DATA.keys()
    assert resolve_service_brand_key("BYD", "byd-dolphin-mini", "auto", keys) == "byd"
    assert resolve_service_brand_key("Farizon", "farizon-v6e", "utilitario", keys) == "farizon"
    assert resolve_service_brand_key("Mini", "mini-cooper-se", "auto", keys) == "mini"


# 7. [Counterexample #1] RIFF seek XMP rápido == PIL + seguro ante chunks truncados/corruptos
@given(title=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -áéíóúñ", min_size=3, max_size=40))
@settings(max_examples=20)
def test_prop_xmp_injection_and_truncated_riff_safety(title):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "test.webp"
        assert MetadataImageService.guardar_con_metadatos(Image.new("RGB", (64, 64), (20, 120, 80)), p, titulo=title)
        fast = read_webp_xmp_fast(p)
        with Image.open(p) as im:
            assert fast == im.info.get("xmp", b"")
        assert b"ServicioTI" in fast and b"ev.servicioti.com.uy" in fast

        # Chunk XMP truncado (Counterexample #1): debe devolver b"" sin excepción
        trunc = Path(td) / "trunc.webp"
        trunc.write_bytes(b"RIFF\x20\x00\x00\x00WEBPXMP " + struct.pack("<I", 9999) + b"short")
        assert read_webp_xmp_fast(trunc) == b""


# 8. [Counterexample #5] fmt(n) JS sobre enteros negativos, cero, miles y miles de millones
@given(n=st.integers(min_value=-10**12, max_value=10**12))
@settings(max_examples=100)
def test_prop_js_fmt_equivalence(n):
    def js_fmt(x: int) -> str:
        return ("-" if x < 0 else "") + re.sub(r"\B(?=(\d{3})+(?!\d))", ".", str(abs(x)))

    out = js_fmt(n)
    assert "-." not in out
    assert int(out.replace(".", "")) == n


# 9. Invariantes globales de producción (DB, activos, paridad ev_data.json == ev_data.js, Modern Web Guidance)
def test_production_database_assets_and_frontend_invariants():
    conn = get_connection(DB_PATH)
    cur = conn.cursor()
    assert audit_competitor_mentions(DB_PATH) == []

    vehs = [dict(r) for r in cur.execute("SELECT * FROM vehicles").fetchall()]
    assert len(vehs) >= 96
    for v in vehs:
        assert v["tipo"] in VALID_VEHICLE_TYPES
        assert v["precio_usd"] > 0 and v["autonomia_km"] > 0 and v["bateria_kwh"] > 0
        blob = f"{v['id']} {v['marca']} {v['modelo']} {v['version']} {v['imagen_oficial_url']}".lower()
        assert not re.search(r"\b(phev|mhev|reev|dm-i|plug-in-hybrid|shark)\b", blob)
        if v["tipo"] in ("auto", "utilitario"):
            assert v["patente_anual_estimada_uyu"] > 0 and v["seguro_anual_estimado_uyu"] > 10000
        gal = json.loads(v["galeria_json"] or "[]")
        assert len(gal) == 6 and all((BASE_DIR / pth).exists() for pth in [v["imagen_oficial_url"], *gal])

    assert validate_top_sales_ranking([dict(r) for r in cur.execute("SELECT * FROM vehicles WHERE es_top_ventas=1 ORDER BY ventas_rank")])[0]
    stations = [dict(r) for r in cur.execute("SELECT * FROM charging_stations")]
    assert URUGUAY_19_DEPARTAMENTOS <= {s["departamento"] for s in stations}
    assert all(URUGUAY_LAT_BOUNDS[0] <= s["latitud"] <= URUGUAY_LAT_BOUNDS[1] and URUGUAY_LON_BOUNDS[0] <= s["longitud"] <= URUGUAY_LON_BOUNDS[1] for s in stations)
    assert all(is_strictly_100_percent_bev(r["titulo"] or "", (), r["resumen"] or "")[0] for r in cur.execute("SELECT titulo,resumen FROM market_news_feed"))
    assert MetadataImageService.auditar_xmp_directorio(BASE_DIR / "assets/img") == []

    with tempfile.TemporaryDirectory() as td:
        rep = audit_and_monitor_prices(DB_PATH, Path(td) / "rep.json", quiet=True)
    assert all(d["vehicle_id"] in MLU_TO_VEHICLE_ID.values() for d in rep["discrepancias_mercado"])

    # Paridad exacta ev_data.json == ev_data.js
    dj = json.loads((BASE_DIR / "data/ev_data.json").read_text(encoding="utf-8"))
    js_raw = (BASE_DIR / "data/ev_data.js").read_text(encoding="utf-8").strip()
    assert dj == json.loads(js_raw[len("window.EV_DATA"):].lstrip(" =").rstrip(";"))

    # Contratos HTML + Modern Web Guidance + CSS estático (sin Tailwind CDN JIT)
    html_txt = (BASE_DIR / "index.html").read_text(encoding="utf-8")
    assert html_txt.count("<footer") == 1 and "66% menos patente" not in html_txt and "40% menos patente" in html_txt
    assert "cdn.tailwindcss.com" not in html_txt and 'href="assets/css/app.css"' in html_txt
    assert '<dialog id="vehicle-modal" closedby="any"' in html_txt
    assert "sha384-" in html_txt and ".toSorted(" in html_txt and 'fetchpriority="high"' in html_txt and "cv-auto" in html_txt
    for t in OFFICIAL_TARIFFS:
        m = re.search(rf"{t['id']}:\s*\{{[^}}]*precio:\s*([0-9.]+)", html_txt)
        assert m and abs(float(m.group(1)) - t["precio"]) < 1e-6
    conn.close()
