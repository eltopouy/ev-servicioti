# -*- coding: utf-8 -*-
"""
Radar Oficial de Precios de Plaza 100% BEV (Deduplicado: 1 oferta por modelo).
Filtra estrictamente híbridos/combustión y protege contra falsos precios (anticipos/usados).
"""

from __future__ import annotations

import urllib.request
from pathlib import Path
from typing import Dict, List

from bs4 import BeautifulSoup
from db_manager import DB_PATH, get_connection
from ev_domain import is_strictly_100_percent_bev, sanitize_text

MLU_AUTOS_EV_URL = "https://autos.mercadolibre.com.uy/electricos/"

BEV_MODEL_MAPPING: List[Dict] = [
    {"id": "mlu-baw-pony", "vehicle_id": "baw-pony-ev", "keywords": ("baw pony", "pony ev"), "precio_default": 9990.0, "titulo": "BAW Pony EV (Citycar 3 Puertas 100% Eléctrico)"},
    {"id": "mlu-chery-qq", "vehicle_id": "chery-qq-ice-cream", "keywords": ("qq ice cream", "ice cream"), "precio_default": 11990.0, "titulo": "Chery QQ Ice Cream (Kei Car Urbano Eléctrico)"},
    {"id": "mlu-baw-l7", "vehicle_id": "baw-l7-bagel-ev", "keywords": ("baw l7", "l7 bagel"), "precio_default": 12990.0, "titulo": "BAW L7 Bagel EV (Hatchback 5 Puertas 18.7 kWh)"},
    {"id": "mlu-geely-panda", "vehicle_id": "geely-panda-mini-ev", "keywords": ("panda mini", "geely panda"), "precio_default": 13990.0, "titulo": "Geely Panda Mini EV (Citycar Go 17 kWh LFP)"},
    {"id": "mlu-changan-lumin-155", "vehicle_id": "changan-lumin-155", "keywords": ("lumin 155", "changan lumin 155"), "precio_default": 13990.0, "titulo": "Changan Lumin 155 (Corn EV 12.9 kWh)"},
    {"id": "mlu-jmc-jmev-ev3", "vehicle_id": "jmev-ev3", "keywords": ("jmev ev3", "xiaoqilin", "jmc ev3"), "precio_default": 13990.0, "titulo": "JMC JMEV EV3.3 (Xiaoqilin Easy 21.4 kWh LFP)"},
    {"id": "mlu-changan-lumin-301", "vehicle_id": "changan-lumin-301", "keywords": ("lumin 301", "lumin sweet"), "precio_default": 16990.0, "titulo": "Changan Lumin 301 Sweet (DC Fast Charge 28 kWh)"},
    {"id": "mlu-dongfeng-nammi-330", "vehicle_id": "dongfeng-nammi-330", "keywords": ("nammi 330", "nammi box 330"), "precio_default": 17990.0, "titulo": "Dongfeng Nammi Box 330 (31.4 kWh EV)"},
    {"id": "mlu-jac-ejs1", "vehicle_id": "jac-e-js1", "keywords": ("jac e-js1", "e-js1", "ejs1"), "precio_default": 18990.0, "titulo": "JAC e-JS1 (City Luxury EV 30.2 kWh)"},
    {"id": "mlu-byd-seagull-ev300", "vehicle_id": "byd-seagull-ev300", "keywords": ("seagull ev300", "seagull 300", "seagull gl"), "precio_default": 18990.0, "titulo": "BYD Seagull EV300 (GL Active 30 kWh Blade LFP)"},
    {"id": "mlu-chery-eq1", "vehicle_id": "chery-eq1", "keywords": ("chery eq1", "little ant", "pequeña hormiga"), "precio_default": 19990.0, "titulo": "Chery eQ1 Little Ant (Pequeña Hormiga LFP 30.8 kWh)"},
    {"id": "mlu-renault-kwid-etech", "vehicle_id": "renault-kwid-e-tech", "keywords": ("kwid e-tech", "kwid electrico"), "precio_default": 20990.0, "titulo": "Renault Kwid E-Tech (100% Eléctrico 26.8 kWh)"},
    {"id": "mlu-byd-seagull-ev400", "vehicle_id": "byd-seagull-ev400-gs", "keywords": ("seagull ev400", "seagull 400", "seagull gs"), "precio_default": 21990.0, "titulo": "BYD Seagull EV400 (GS 38.88 kWh Blade LFP)"},
    {"id": "mlu-dongfeng-nammi-430", "vehicle_id": "dongfeng-nammi-box", "keywords": ("nammi 430", "nammi box 430"), "precio_default": 21990.0, "titulo": "Dongfeng Nammi Box 430 (EV B-Hatch 42.3 kWh)"},
    {"id": "mlu-byd-seagull-surf", "vehicle_id": "byd-seagull-surf", "keywords": ("seagull surf",), "precio_default": 23990.0, "titulo": "BYD Seagull Surf (Tope de Gama 43.2 kWh 88 CV)"},
    {"id": "mlu-geely-geometry-e", "vehicle_id": "geely-geometry-e", "keywords": ("geometry e",), "precio_default": 23990.0, "titulo": "Geely Geometry E (Compact City EV 39.4 kWh)"},
    {"id": "mlu-byd-e2", "vehicle_id": "byd-e2", "keywords": ("byd e2", "new e2"), "precio_default": 24990.0, "titulo": "BYD New e2 (Hatchback EV 405 Blade)"},
    {"id": "mlu-byd-yuan-pro", "vehicle_id": "byd-yuan-pro", "keywords": ("yuan pro",), "precio_default": 26990.0, "titulo": "BYD Yuan Pro (EV 380 SUV LFP Blade)"},
    {"id": "mlu-byd-dolphin-gs", "vehicle_id": "byd-dolphin-gs", "keywords": ("byd dolphin", "dolphin gs"), "precio_default": 28990.0, "titulo": "BYD Dolphin (GS EV e-Platform 3.0)"},
    {"id": "mlu-byd-t3-furgon", "vehicle_id": "byd-t3", "keywords": ("byd t3", "t3 furgon", "furgon t3"), "precio_default": 29990.0, "titulo": "BYD T3 (Furgón Utilitario Eléctrico 3.8m³)"},
    {"id": "mlu-farizon-v6e", "vehicle_id": "farizon-v6e", "keywords": ("farizon v6e", "v6e"), "precio_default": 29990.0, "titulo": "Farizon V6E (Mini Van Furgón Urbano 41.86 kWh)"},
    {"id": "mlu-tesla-model-3", "vehicle_id": "tesla-model-3-rwd", "keywords": ("tesla model 3", "model 3 highland"), "precio_default": 32990.0, "titulo": "Tesla Model 3 Highland (Standard Range RWD)"},
    {"id": "mlu-geely-ex5-pro", "vehicle_id": "geely-ex5-pro", "keywords": ("geely ex5", "ex5 pro"), "precio_default": 33990.0, "titulo": "Geely EX5 (Pro EV 2026 Short Blade)"},
    {"id": "mlu-tesla-model-y", "vehicle_id": "tesla-model-y-rwd", "keywords": ("tesla model y", "model y rwd"), "precio_default": 36490.0, "titulo": "Tesla Model Y (Standard Range RWD LFP)"},
    {"id": "mlu-omoda-e5", "vehicle_id": "omoda-e5", "keywords": ("omoda e5", "omoda 5 ev"), "precio_default": 38990.0, "titulo": "Omoda E5 (Premium EV 61 kWh)"},
    {"id": "mlu-byd-yuan-plus", "vehicle_id": "byd-yuan-plus", "keywords": ("yuan plus", "atto 3"), "precio_default": 39990.0, "titulo": "BYD Yuan Plus (EV 500 Flagship Atto 3)"},
    {"id": "mlu-volvo-ex30", "vehicle_id": "volvo-ex30", "keywords": ("volvo ex30", "ex30"), "precio_default": 42990.0, "titulo": "Volvo EX30 (Single Motor Extended Range Plus)"},
]

MLU_TO_VEHICLE_ID: Dict[str, str] = {m["id"]: m["vehicle_id"] for m in BEV_MODEL_MAPPING}


def select_best_plaza_offer(model_cfg: Dict, scraped_items: List[Dict]) -> Dict:
    """
    Elige el menor precio válido de plaza para un modelo BEV.
    Invariantes:
    - Solo acepta precios en el rango plausible [0.65 * precio_default, precio_default] (evita anticipos/cuotas).
    - Excluye cualquier título no 100% BEV (MHEV/PHEV/nafta/diésel).
    - Sanitiza vendedor y ubicación contra competidores.
    """
    default_p = float(model_cfg["precio_default"])
    floor_p = max(5000.0, default_p * 0.65)
    best_price = default_p
    best_seller = "Red Oficial de Concesionarios"
    best_loc = "Montevideo, Uruguay"

    for sc in scraped_items:
        title_l = str(sc.get("title") or "").lower()
        if not any(k in title_l for k in model_cfg["keywords"]):
            continue
        ok_bev, _ = is_strictly_100_percent_bev(title_l, (), "100% eléctrico")
        if not ok_bev:
            continue
        price = float(sc.get("price") or 0.0)
        if floor_p <= price <= best_price:
            best_price = price
            best_seller = sanitize_text(sc.get("seller") or best_seller) or best_seller
            best_loc = sanitize_text(sc.get("location") or best_loc) or best_loc

    return {"price": best_price, "seller": best_seller, "location": best_loc}


def fetch_mlu_ev_listings(db_path: Path = DB_PATH, offline: bool = False, quiet: bool = False) -> List[Dict]:
    scraped_items: List[Dict] = []
    if not offline:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
            "Accept-Language": "es-UY,es;q=0.9",
        }
        try:
            req = urllib.request.Request(MLU_AUTOS_EV_URL, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            soup = BeautifulSoup(html, "html.parser")
            for it in soup.find_all("li", class_="ui-search-layout__item"):
                t_tag = it.find("a", class_="poly-component__title") or it.find("h2")
                if not t_tag:
                    continue
                p_tag = it.find("span", class_="andes-money-amount__fraction")
                try:
                    price = float((p_tag.get_text(strip=True) if p_tag else "0").replace(".", "").replace(",", "."))
                except ValueError:
                    price = 0.0
                if price <= 5000:
                    continue
                s_tag = it.find("span", class_="poly-component__seller")
                l_tag = it.find("span", class_="poly-component__location")
                scraped_items.append({
                    "title": t_tag.get_text(strip=True).lower(),
                    "price": price,
                    "seller": s_tag.get_text(strip=True) if s_tag else "Concesionaria Oficial",
                    "location": l_tag.get_text(strip=True) if l_tag else "Montevideo, Uruguay",
                })
        except Exception as e:
            if not quiet:
                print(f"[Radar Plaza] Aviso de consulta: {e}")

    conn = get_connection(db_path)
    cur = conn.cursor()
    veh_imgs = dict(cur.execute("SELECT id, imagen_oficial_url FROM vehicles").fetchall())

    rows = []
    valid_ids = []
    for m in BEV_MODEL_MAPPING:
        mid, vid = m["id"], m["vehicle_id"]
        valid_ids.append(mid)
        best = select_best_plaza_offer(m, scraped_items)
        thumb = veh_imgs.get(vid, f"assets/img/{vid}/01-vista-isometrica-frontal-3-4-{vid}-ev-servicioti-uruguay.webp")
        rows.append((mid, m["titulo"], best["price"], best["seller"], f"https://ev.servicioti.com.uy/plaza/{mid}", thumb, best["location"]))

    existing = {
        tuple(r)
        for r in cur.execute("SELECT id, titulo, precio, vendedor, permalink, thumbnail, ubicacion FROM market_listings")
    }
    if existing != set(rows):
        cur.executemany(
            """
            INSERT INTO market_listings (id, tipo, titulo, precio, moneda, es_0km, vendedor, es_tienda_oficial, permalink, thumbnail, ubicacion)
            VALUES (?, 'auto', ?, ?, 'USD', 1, ?, 1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                titulo=excluded.titulo, precio=excluded.precio, moneda=excluded.moneda,
                vendedor=excluded.vendedor, permalink=excluded.permalink,
                thumbnail=excluded.thumbnail, ubicacion=excluded.ubicacion
            """,
            rows,
        )
        placeholders = ",".join("?" for _ in valid_ids)
        cur.execute(f"DELETE FROM market_listings WHERE id NOT IN ({placeholders})", valid_ids)
        conn.commit()
    conn.close()

    if not quiet:
        print(f"[Radar Plaza] {len(rows)} ofertas 100% BEV deduplicadas sincronizadas.")
    return BEV_MODEL_MAPPING


if __name__ == "__main__":
    fetch_mlu_ev_listings()
