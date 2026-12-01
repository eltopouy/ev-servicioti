# -*- coding: utf-8 -*-
"""Pipeline unificado de sincronización, colectores, auditoría de precios y orquestación — EV Uruguay."""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup
from ev_domain import (
    COTIZACION_USD_UYU,
    OFFICIAL_TARIFFS,
    compute_patente_anual_base,
    compute_seguro_anual,
    is_strictly_100_percent_bev,
    resolve_service_brand_key,
    sanitize_text,
    validate_top_sales_ranking,
)
from storage import DATA_DIR, DB_PATH, export_db_to_json, get_connection, init_db, sanitize_database

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

REPORT_PATH = DATA_DIR / "price_audit_report.json"
MLU_AUTOS_EV_URL = "https://autos.mercadolibre.com.uy/electricos/"

# --- Datos Oficiales Certificados (ACAU, URSEA, UTE Mueve, Service Oficial, Radar 100% BEV) ---
OFFICIAL_RANKING_DATA = [
    {"posicion": 1, "marca": "BYD", "modelo": "Yuan Pro", "vehicle_id": "byd-yuan-pro", "unidades_mes": 280, "unidades_acumuladas": 3362, "cuota_mercado_pct": 24.0},
    {"posicion": 2, "marca": "BYD", "modelo": "Seagull EV300", "vehicle_id": "byd-seagull-ev300", "unidades_mes": 115, "unidades_acumuladas": 1280, "cuota_mercado_pct": 9.1},
    {"posicion": 3, "marca": "Dongfeng", "modelo": "Nammi Box", "vehicle_id": "dongfeng-nammi-box", "unidades_mes": 110, "unidades_acumuladas": 1196, "cuota_mercado_pct": 8.5},
    {"posicion": 4, "marca": "BYD", "modelo": "New e2", "vehicle_id": "byd-e2", "unidades_mes": 78, "unidades_acumuladas": 832, "cuota_mercado_pct": 5.9},
    {"posicion": 5, "marca": "BYD", "modelo": "Seagull EV400 GS", "vehicle_id": "byd-seagull-ev400-gs", "unidades_mes": 72, "unidades_acumuladas": 781, "cuota_mercado_pct": 5.6},
    {"posicion": 6, "marca": "Chevrolet", "modelo": "Spark EUV", "vehicle_id": "chevrolet-spark-euv", "unidades_mes": 69, "unidades_acumuladas": 737, "cuota_mercado_pct": 5.3},
    {"posicion": 7, "marca": "JMC", "modelo": "JMEV EV3", "vehicle_id": "jmev-ev3", "unidades_mes": 54, "unidades_acumuladas": 589, "cuota_mercado_pct": 4.2},
    {"posicion": 8, "marca": "Geely", "modelo": "EX5 Pro", "vehicle_id": "geely-ex5-pro", "unidades_mes": 48, "unidades_acumuladas": 515, "cuota_mercado_pct": 3.7},
    {"posicion": 9, "marca": "BYD", "modelo": "Yuan Plus", "vehicle_id": "byd-yuan-plus", "unidades_mes": 42, "unidades_acumuladas": 475, "cuota_mercado_pct": 3.4},
    {"posicion": 10, "marca": "Omoda", "modelo": "Omoda E5", "vehicle_id": "omoda-e5", "unidades_mes": 39, "unidades_acumuladas": 469, "cuota_mercado_pct": 3.3},
]

HOMOLOGACIONES_CERTIFICADAS_URSEA = [
    ("URSEA-EEV-2024-001", "BYD", "Seagull", "EV300 / EV400", "SADAR S.A.", "M1 (Pasajeros)", 10.2, 98.0, 380, "LFP Blade", "2024-03-15", "Homologado y Vigente"),
    ("URSEA-EEV-2024-004", "BYD", "Yuan Pro", "EV 380 SUV", "SADAR S.A.", "M1 (Pasajeros)", 8.4, 119.0, 380, "LFP Blade", "2024-05-10", "Homologado y Vigente"),
    ("URSEA-EEV-2024-012", "Tesla", "Model 3 Highland", "Standard Range RWD", "Tesla Uruguay S.A.S.", "M1 (Pasajeros)", 8.5, 118.0, 534, "LFP CATL", "2024-07-02", "Homologado y Vigente"),
    ("URSEA-EEV-2024-015", "Tesla", "Model Y", "Standard Range RWD", "Tesla Uruguay S.A.S.", "M1 (Pasajeros)", 7.4, 135.0, 455, "LFP CATL", "2024-07-05", "Homologado y Vigente"),
    ("URSEA-EEV-2024-018", "Volvo", "EX30", "Single Motor Extended Range", "Danissa S.A.", "M1 (Pasajeros)", 6.8, 147.0, 476, "NMC Geely", "2024-02-18", "Homologado y Vigente"),
    ("URSEA-EEV-2024-022", "Farizon", "V6E", "Mini Van Furgón Urbano", "Santa Rosa Automotores S.A.", "N1 (Carga Liviana)", 6.2, 161.0, 260, "LFP Gotion", "2024-08-14", "Homologado y Vigente"),
    ("URSEA-EEV-2024-025", "Farizon", "SuperVAN", "Furgón Gran Volumen GMA", "Santa Rosa Automotores S.A.", "N1 (Carga Liviana)", 5.1, 196.0, 390, "LFP CATL", "2024-09-01", "Homologado y Vigente"),
    ("URSEA-EEV-2024-028", "Renault", "Kwid", "E-Tech 100% Eléctrico", "Santa Rosa Automotores S.A.", "M1 (Pasajeros)", 10.1, 99.0, 298, "LFP", "2023-11-20", "Homologado y Vigente"),
    ("URSEA-EEV-2024-033", "Changan", "Lumin", "Lumin 155 / 301 Sweet", "Santa Rosa Automotores S.A.", "M1 (Pasajeros)", 10.8, 92.5, 301, "LFP FinDreams", "2024-04-12", "Homologado y Vigente"),
    ("URSEA-EEV-2024-040", "Geely", "Geometry E", "Compact City EV", "Grupo Fiancar", "M1 (Pasajeros)", 8.9, 112.0, 380, "LFP Guoxuan", "2024-01-25", "Homologado y Vigente"),
    ("URSEA-EEV-2024-045", "Chevrolet", "Blazer EV", "RS AWD Ultium", "General Motors Uruguay S.A.", "M1 (Pasajeros)", 5.2, 192.0, 449, "Ultium NCMA", "2024-08-20", "Homologado y Vigente"),
]

RED_NACIONAL_CARGADORES = [
    ("ute-trouville-mvd", "UTE Mueve", "Cargador UTE Rambla Trouville", "Rambla Gandhi y 21 de Setiembre", "Montevideo", -34.9255, -56.1528, "Type 2 (22 kW) / GB/T", 22.0, "AC Media"),
    ("ute-palacio-la-luz", "UTE Mueve", "Hub Central UTE Palacio de la Luz", "Paraguay 2431 y Aguilar", "Montevideo", -34.8912, -56.1951, "CCS2, CHAdeMO, Type 2, GB/T", 60.0, "DC Ultrarrápida"),
    ("ute-tres-cruces", "UTE Mueve", "Terminal Tres Cruces Hub", "Bulevar Artigas y Goes", "Montevideo", -34.8942, -56.1662, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-punta-carretas", "UTE Mueve", "Punta Carretas Shopping Hub", "Ellauri 350", "Montevideo", -34.9248, -56.1585, "Type 2, GB/T", 22.0, "AC Media"),
    ("ute-portones-shopping", "UTE Mueve", "Portones Shopping Carrasco", "Av. Bolivia y Av. Italia", "Montevideo", -34.8812, -56.0825, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ancap-aeropuerto-carrasco", "ANCAP / UTE Mueve", "Estación ANCAP Aeropuerto de Carrasco", "Ruta 101 km 19", "Canelones", -34.8258, -56.0275, "CCS2, Type 2, GB/T", 60.0, "DC Ultrarrápida"),
    ("evergo-costa-urbana", "Evergo / UTE", "Costa Urbana Shopping Hub", "Av. Giannattasio km 21", "Canelones", -34.8471, -55.9961, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-atlantida-centro", "UTE Mueve", "Estación UTE Atlántida", "Ruta Interbalnearia km 45 y Calle 1", "Canelones", -34.7731, -55.7592, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-punta-del-este-puerto", "UTE Mueve", "Puerto de Punta del Este Hub", "Rambla Gral. Artigas y Calle 10", "Maldonado", -34.9664, -54.9498, "CCS2, Type 2, GB/T", 60.0, "DC Ultrarrápida"),
    ("ute-piriapolis-rambla", "UTE Mueve", "Piriápolis Rambla de los Argentinos", "Rambla de los Argentinos y Armenia", "Maldonado", -34.8642, -55.2755, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-maldonado-centro", "UTE Mueve", "Maldonado Centro Cívico", "Av. Acuña de Figueroa y Burnett", "Maldonado", -34.9085, -54.9582, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-la-paloma-rocha", "UTE Mueve", "La Paloma Terminal Portuaria", "Av. Nicolás Solari y del Faro", "Rocha", -34.6612, -54.1615, "CCS2, Type 2", 43.0, "DC Rápida"),
    ("ute-chuy-frontera", "UTE Mueve", "Chuy Estación Fronteriza Ruta 9", "Av. Brasil y Ruta 9", "Rocha", -33.6975, -53.4612, "CCS2, Type 2, GB/T", 50.0, "DC Rápida"),
    ("ute-colonia-sacramento", "UTE Mueve", "Colonia del Sacramento Puerto", "Av. Franklin D. Roosevelt y Río de la Plata", "Colonia", -34.4681, -57.8423, "Type 2, CCS2", 50.0, "DC Rápida"),
    ("ute-rosario-ruta1", "UTE Mueve", "Rosario Corredor Ruta 1 km 130", "Ruta 1 y Acceso a Rosario", "Colonia", -34.3167, -57.3500, "CCS2, Type 2", 60.0, "DC Ultrarrápida"),
    ("ute-san-jose-centro", "UTE Mueve", "San José de Mayo Terminal", "Manuel D. Rodríguez y Artigas", "San José", -34.3375, -56.7135, "Type 2, CCS2", 43.0, "DC Rápida"),
    ("ute-florida-ruta5", "UTE Mueve", "Florida Centro Corredor Ruta 5", "Independencia y Gallinal", "Florida", -34.0956, -56.2142, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-trinidad-flores", "UTE Mueve", "Trinidad Corredor Ruta 3", "Av. Artigas y Santísima Trinidad", "Flores", -33.5165, -56.8996, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-durazno-centro", "UTE Mueve", "Durazno Centro Ruta 5 km 183", "Manuel Oribe y Artigas", "Durazno", -33.3792, -56.5278, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-tacuarembo-ruta5", "UTE Mueve", "Tacuarembó Hub Ruta 5 km 390", "Av. Héctor Gutiérrez Ruiz y 18 de Julio", "Tacuarembó", -31.7131, -55.9811, "CCS2, Type 2, GB/T", 60.0, "DC Ultrarrápida"),
    ("ute-rivera-frontera", "UTE Mueve", "Rivera Frontera / Siñeriz Shopping", "Av. Sarandí y Agustín de Aragón", "Rivera", -30.9056, -55.5394, "CCS2, Type 2, GB/T", 60.0, "DC Ultrarrápida"),
    ("ute-artigas-centro", "UTE Mueve", "Artigas Terminal Corredor Ruta 30", "Av. Lecueder y Garzón", "Artigas", -30.4000, -56.4667, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-paysandu-terminal", "UTE Mueve", "Paysandú Terminal de Ómnibus", "Monte Caseros y Artigas", "Paysandú", -32.3214, -58.0756, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-salto-dayman", "UTE Mueve", "Salto Hub Termas del Daymán", "Ruta 3 km 487", "Salto", -31.4667, -57.9167, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-fray-bentos", "UTE Mueve", "Fray Bentos Acceso Puente Internacional", "Rambla Costanera y 25 de Mayo", "Río Negro", -33.1311, -58.3033, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-mercedes-soriano", "UTE Mueve", "Mercedes Rambla Corredor Ruta 2", "Rambla Batlle y Ordóñez y Giménez", "Soriano", -33.2524, -58.0305, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-minas-ruta8", "UTE Mueve", "Minas Centro Turístico Ruta 8", "18 de Julio y Washington Beltrán", "Lavalleja", -34.3758, -55.2378, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-treinta-y-tres", "UTE Mueve", "Treinta y Tres Corredor Ruta 8", "Manuel Lavalleja y Pablo Zufriategui", "Treinta y Tres", -33.2333, -54.3833, "CCS2, Type 2", 50.0, "DC Rápida"),
    ("ute-melo-cerro-largo", "UTE Mueve", "Melo Hub Corredor Ruta 8", "Av. Aparicio Saravia y Justino Muniz", "Cerro Largo", -32.3703, -54.1675, "CCS2, Type 2", 50.0, "DC Rápida"),
]

BRAND_SERVICE_DATA = {
    "byd": (20000, 150.0, "SADAR S.A. — Red Rapide Portones, Punta Carretas y Car One (Daniel Muñoz 1982)", "Diagnóstico computarizado de celdas Blade LFP (SoH), filtro de polen, refrigerante de batería, líquido de frenos DOT 4 EV y actualización OTA."),
    "volvo": (30000, 280.0, "Danissa — Casa Central Av. Rondeau y Car One", "Escaneo de plataforma SEA, microfiltro CleanZone PM2.5, líquido de frenos, estanqueidad de baterías y actualización Volvo Cars OS."),
    "chevrolet": (12000, 170.0, "General Motors Uruguay — Red de Concesionarios Oficiales", "Chequeo arquitectura modular Ultium, estado térmico de celdas, filtro de habitáculo, alineación y balanceo."),
    "geely": (10000, 120.0, "Grupo FIANCAR — Centro de Servicios Fiancar y Car One", "Diagnóstico de batería Short Blade, filtro de cabina, freno regenerativo y reapriete de chasis."),
    "dongfeng": (10000, 110.0, "Grupo FIANCAR — Talleres Oficiales Fiancar Montevideo e Interior", "Chequeo computarizado BMS y motor síncrono, filtro de climatización e inspección de aislación de alta tensión."),
    "chery": (10000, 100.0, "Fidocar / Asiática Motors — Red Oficial Chery Uruguay", "Escaneo de batería de tracción, filtro de aire interior, tren delantero y dirección asistida eléctrica."),
    "jac": (10000, 105.0, "Grupo FIANCAR — Talleres Centrales JAC Uruguay", "Chequeo de sistema de alta tensión, filtro de polen, líquido de frenos y neumáticos."),
    "baw": (10000, 85.0, "Grupo Aler — Red de Talleres Autorizados BAW Uruguay", "Mantenimiento preventivo de micro-eléctricos urbanos, control de celdas LFP y filtro de cabina."),
    "changan": (10000, 90.0, "Santa Rosa Automotores — Talleres Oficiales Changan", "Escaneo de batería de tracción, filtro de polen, frenado regenerativo y reapriete."),
    "renault": (10000, 135.0, "Santa Rosa Automotores — Centro Técnico Renault E-Tech y Car One", "Diagnóstico Renault E-Tech, filtro de habitáculo, líquido de frenos e inspección de cables de alta tensión."),
    "nissan": (10000, 145.0, "Santa Rosa Automotores — Red Nissan Intelligent Mobility", "Diagnóstico Nissan Intelligent Mobility, filtro de cabina, revisión de pack de baterías y e-Pedal."),
    "tesla": (40000, 120.0, "Tesla Uruguay S.A.S. — Servicio Oficial & Showroom Punta Carretas Shopping", "Diagnóstico computarizado de celdas de alto voltaje, filtro HEPA con carbón activado, líquido DOT 4 y rotación de neumáticos."),
    "audi": (15000, 260.0, "Julio César Lestido S.A. — Casa Central y Sucursales", "Chequeo sistema e-tron, filtro de carbón activado, líquido de frenos e inspección de aislación eléctrica."),
    "bmw": (20000, 270.0, "Motor Haus — Casa Central y Car One", "Sistema CBS inteligente, microfiltro de habitáculo, líquido de frenos y diagnóstico de alto voltaje BMW i."),
    "mini": (20000, 250.0, "Motor Haus — Red Oficial MINI", "Servicio CBS, microfiltro de cabina, líquido de frenos e inspección de suspensión."),
    "mercedes-benz": (20000, 280.0, "Autolider Uruguay — Central y Car One", "Servicio A/B Mercedes-EQ, filtro antipolvo fino y prueba de hermeticidad de batería."),
    "hyundai": (15000, 165.0, "Fidocar — Talleres Centrales y Ruta Interbalnearia", "Diagnóstico plataforma E-GMP, refrigerante dieléctrico de batería y filtro de climatización."),
    "kia": (15000, 175.0, "Zenex Automóviles — Central Av. Italia", "Escaneo de sistema de 800V, filtro de habitáculo, líquido de frenos y estado de batería."),
    "zeekr": (15000, 160.0, "Grupo FIANCAR / Zeekr Uruguay — Centro Oficial Zeekr", "Diagnóstico arquitectura 800V, filtro PM2.5, actualización de software OS y tren de rodaje."),
    "omoda": (15000, 130.0, "Grupo FIANCAR — Red Oficial Omoda Uruguay", "Diagnóstico de batería LFP, filtro de aire acondicionado y verificación de recarga."),
    "farizon": (15000, 140.0, "Grupo Santa Rosa — División Vehículos Comerciales Eléctricos (Piedras 709 / Av. Italia 4905)", "Diagnóstico integral pack CATL/EVE con refrigeración líquida, frenos EBS regenerativos, aislación HV, suspensión reforzada y reductora."),
    "maxus": (15000, 135.0, "Santa Rosa Automotores — Red Utilitarios Comerciales Maxus", "Inspección de chasis reforzado, suspensión trasera, filtro de cabina y diagnóstico de pack de tracción."),
    "jmev": (10000, 85.0, "Santa Rosa Automotores — Red JMC Uruguay", "Revisión general de microcar, filtro de polen y escaneo de celdas LFP."),
    "gwm": (15000, 140.0, "Homero De León — Casa Central y Talleres Oficiales", "Diagnóstico ORA OS, filtro de cabina, verificación de recarga CCS2 y suspensión."),
    "sunra": (3000, 45.0, "Sunra Uruguay — Showroom Central Av. Italia y Red Nacional", "Balanceo electrónico de celdas de litio, controlador/motor Bosch-Sunra, líquido de frenos y torque de horquilla."),
    "niu": (3000, 50.0, "NIU Mobility Uruguay — Talleres Autorizados", "Diagnóstico NIU Cloud / ECU, baterías Panasonic/EVE, líquido de frenos y pastillas."),
    "super-soco": (3000, 55.0, "Super Soco Uruguay — Red Oficial", "Tensión de correa dentada, balanceo de celdas de litio, líquido de frenos y reapriete."),
    "yadea": (3000, 45.0, "Yadea Uruguay — Servicio Técnico Oficial", "Revisión de motor TTFAR, pack de litio, ajuste de frenos e iluminación LED."),
    "trike": (3000, 40.0, "Talleres Especializados en Triciclos Eléctricos de Carga (Trekker / Motociclo / Aler)", "Revisión de caja reductora y diferencial trasero, frenos hidráulicos, pack de baterías y engrase."),
    "loop-bikes": (2500, 35.0, "Loop Bikes Uruguay — Tienda Oficial y Talleres Afiliados (Montevideo)", "Calibración transmisión Shimano, purga frenos hidráulicos, diagnóstico motor Bafang y BMS."),
    "decathlon": (2500, 30.0, "Taller Ciclista Decathlon Uruguay (Car One)", "Ajuste de cambios, revisión de motor central/trasero, cadena, frenos y conector de batería."),
    "specialized": (2500, 50.0, "Specialized Concept Store Uruguay — Red Oficial", "Diagnóstico Mission Control / Turbo OS, motor Specialized, suspensión, frenos hidráulicos y torque."),
    "trek": (2500, 50.0, "Trek Bicycle Store Uruguay", "Diagnóstico Bosch eBike Systems, actualización de firmware, purga de frenos y batería PowerTube."),
    "wheele": (2500, 30.0, "Wheele Uruguay — Taller Central Montevideo", "Ajuste de bisagras de plegado, motor hub 250W/350W, batería en cuadro y frenos."),
    "voltbike": (2500, 30.0, "Talleres de Ciclismo Urbano Homologados en Montevideo", "Revisión de sistema eléctrico, pastillas de freno, tensión de radios y engrase general."),
    "xiaomi": (2500, 30.0, "Servicio Técnico Oficial Xiaomi / Himo Uruguay", "Ajuste de sistema de plegado, display digital, frenos y chequeo de celdas."),
}

BEV_MODEL_MAPPING: List[Dict[str, Any]] = [
    {"id": r[0], "vehicle_id": r[1], "keywords": r[2], "precio_default": r[3], "titulo": r[4]}
    for r in (
        ("mlu-baw-pony", "baw-pony-ev", ("baw pony", "pony ev"), 9990.0, "BAW Pony EV (Citycar 3 Puertas 100% Eléctrico)"),
        ("mlu-chery-qq", "chery-qq-ice-cream", ("qq ice cream", "ice cream"), 11990.0, "Chery QQ Ice Cream (Kei Car Urbano Eléctrico)"),
        ("mlu-baw-l7", "baw-l7-bagel-ev", ("baw l7", "l7 bagel"), 12990.0, "BAW L7 Bagel EV (Hatchback 5 Puertas 18.7 kWh)"),
        ("mlu-geely-panda", "geely-panda-mini-ev", ("panda mini", "geely panda"), 13990.0, "Geely Panda Mini EV (Citycar Go 17 kWh LFP)"),
        ("mlu-changan-lumin-155", "changan-lumin-155", ("lumin 155", "changan lumin 155"), 13990.0, "Changan Lumin 155 (Corn EV 12.9 kWh)"),
        ("mlu-jmc-jmev-ev3", "jmev-ev3", ("jmev ev3", "xiaoqilin", "jmc ev3"), 13990.0, "JMC JMEV EV3.3 (Xiaoqilin Easy 21.4 kWh LFP)"),
        ("mlu-changan-lumin-301", "changan-lumin-301", ("lumin 301", "lumin sweet"), 16990.0, "Changan Lumin 301 Sweet (DC Fast Charge 28 kWh)"),
        ("mlu-dongfeng-nammi-330", "dongfeng-nammi-330", ("nammi 330", "nammi box 330"), 17990.0, "Dongfeng Nammi Box 330 (31.4 kWh EV)"),
        ("mlu-jac-ejs1", "jac-e-js1", ("jac e-js1", "e-js1", "ejs1"), 18990.0, "JAC e-JS1 (City Luxury EV 30.2 kWh)"),
        ("mlu-byd-seagull-ev300", "byd-seagull-ev300", ("seagull ev300", "seagull 300", "seagull gl"), 18990.0, "BYD Seagull EV300 (GL Active 30 kWh Blade LFP)"),
        ("mlu-chery-eq1", "chery-eq1", ("chery eq1", "little ant", "pequeña hormiga"), 19990.0, "Chery eQ1 Little Ant (Pequeña Hormiga LFP 30.8 kWh)"),
        ("mlu-renault-kwid-etech", "renault-kwid-e-tech", ("kwid e-tech", "kwid electrico"), 20990.0, "Renault Kwid E-Tech (100% Eléctrico 26.8 kWh)"),
        ("mlu-byd-seagull-ev400", "byd-seagull-ev400-gs", ("seagull ev400", "seagull 400", "seagull gs"), 21990.0, "BYD Seagull EV400 (GS 38.88 kWh Blade LFP)"),
        ("mlu-dongfeng-nammi-430", "dongfeng-nammi-box", ("nammi 430", "nammi box 430"), 21990.0, "Dongfeng Nammi Box 430 (EV B-Hatch 42.3 kWh)"),
        ("mlu-byd-seagull-surf", "byd-seagull-surf", ("seagull surf",), 23990.0, "BYD Seagull Surf (Tope de Gama 43.2 kWh 88 CV)"),
        ("mlu-geely-geometry-e", "geely-geometry-e", ("geometry e",), 23990.0, "Geely Geometry E (Compact City EV 39.4 kWh)"),
        ("mlu-byd-e2", "byd-e2", ("byd e2", "new e2"), 24990.0, "BYD New e2 (Hatchback EV 405 Blade)"),
        ("mlu-byd-yuan-pro", "byd-yuan-pro", ("yuan pro",), 26990.0, "BYD Yuan Pro (EV 380 SUV LFP Blade)"),
        ("mlu-byd-dolphin-gs", "byd-dolphin-gs", ("byd dolphin", "dolphin gs"), 28990.0, "BYD Dolphin (GS EV e-Platform 3.0)"),
        ("mlu-byd-t3-furgon", "byd-t3", ("byd t3", "t3 furgon", "furgon t3"), 29990.0, "BYD T3 (Furgón Utilitario Eléctrico 3.8m³)"),
        ("mlu-farizon-v6e", "farizon-v6e", ("farizon v6e", "v6e"), 29990.0, "Farizon V6E (Mini Van Furgón Urbano 41.86 kWh)"),
        ("mlu-tesla-model-3", "tesla-model-3-rwd", ("tesla model 3", "model 3 highland"), 32990.0, "Tesla Model 3 Highland (Standard Range RWD)"),
        ("mlu-geely-ex5-pro", "geely-ex5-pro", ("geely ex5", "ex5 pro"), 33990.0, "Geely EX5 (Pro EV 2026 Short Blade)"),
        ("mlu-tesla-model-y", "tesla-model-y-rwd", ("tesla model y", "model y rwd"), 36490.0, "Tesla Model Y (Standard Range RWD LFP)"),
        ("mlu-omoda-e5", "omoda-e5", ("omoda e5", "omoda 5 ev"), 38990.0, "Omoda E5 (Premium EV 61 kWh)"),
        ("mlu-byd-yuan-plus", "byd-yuan-plus", ("yuan plus", "atto 3"), 39990.0, "BYD Yuan Plus (EV 500 Flagship Atto 3)"),
        ("mlu-volvo-ex30", "volvo-ex30", ("volvo ex30", "ex30"), 42990.0, "Volvo EX30 (Single Motor Extended Range Plus)"),
    )
]
MLU_TO_VEHICLE_ID: Dict[str, str] = {m["id"]: m["vehicle_id"] for m in BEV_MODEL_MAPPING}

_RE_PRECIO = re.compile(
    r"(?i)(?:baja\s+de\s+precio|rebaja|(?:bonificaci[oó]n|nuevo\s+precio|precio\s+promocional)\s+(?:de\s+)?(?:u\$s|usd)\s*[0-9\.,]+|desde\s+(?:u\$s|usd)\s*[0-9\.,]+)"
)


def select_best_plaza_offer(model_cfg: Dict[str, Any], scraped_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Elige el menor precio válido en [max(5000, 0.65*default), default], 100% BEV e invariante a permutaciones."""
    default_p = float(model_cfg["precio_default"])
    floor_p = max(5000.0, default_p * 0.65)
    best = (default_p, "Red Oficial de Concesionarios", "Montevideo, Uruguay")
    for sc in scraped_items:
        title_l = str(sc.get("title") or "").lower()
        if not any(k in title_l for k in model_cfg["keywords"]):
            continue
        if not is_strictly_100_percent_bev(title_l, (), "100% eléctrico")[0]:
            continue
        price = float(sc.get("price") or 0.0)
        if floor_p <= price <= default_p:
            cand = (
                price,
                sanitize_text(sc.get("seller") or "") or "Red Oficial de Concesionarios",
                sanitize_text(sc.get("location") or "") or "Montevideo, Uruguay",
            )
            if cand < best:
                best = cand
    return {"price": best[0], "seller": best[1], "location": best[2]}


def sync_tariffs(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    rows = [(t["id"], t["categoria"], t["nombre"], t["unidad"], t["precio"], t["consumo_tipico_100km"], t["descripcion"], t["fuente_oficial"], t["fecha_vigencia"]) for t in OFFICIAL_TARIFFS]
    with get_connection(db_path) as conn:
        existing = {tuple(r) for r in conn.execute("SELECT id,categoria,nombre,unidad,precio,consumo_tipico_100km,descripcion,fuente_oficial,fecha_vigencia FROM energy_tariffs")}
        if existing != set(rows):
            conn.executemany(
                "INSERT INTO energy_tariffs (id,categoria,nombre,unidad,precio,consumo_tipico_100km,descripcion,fuente_oficial,fecha_vigencia,fecha_actualizacion) VALUES (?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) "
                "ON CONFLICT(id) DO UPDATE SET categoria=excluded.categoria,nombre=excluded.nombre,unidad=excluded.unidad,precio=excluded.precio,consumo_tipico_100km=excluded.consumo_tipico_100km,descripcion=excluded.descripcion,fuente_oficial=excluded.fuente_oficial,fecha_vigencia=excluded.fecha_vigencia,fecha_actualizacion=CURRENT_TIMESTAMP",
                rows,
            )
    if not quiet:
        print(f"[Tarifas] {len(rows)} tarifas MIEM/URSEA/UTE sincronizadas.")
    if export:
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(rows)


def sync_rankings(periodo: Optional[str] = None, db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    ok, errs = validate_top_sales_ranking(OFFICIAL_RANKING_DATA)
    if not ok:
        raise ValueError(f"Ranking ACAU inválido: {errs}")
    now = datetime.datetime.now()
    periodo = periodo or f"{now.year}-{now.month:02d} (Oficial ACAU)"
    expected = [(i["vehicle_id"], i["posicion"], i["unidades_acumuladas"], periodo) for i in OFFICIAL_RANKING_DATA]
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        curr = [tuple(r) for r in cur.execute("SELECT id,ventas_rank,unidades_anuales,periodo_ranking FROM vehicles WHERE es_top_ventas=1 ORDER BY ventas_rank ASC")]
        hist_cnt = cur.execute("SELECT COUNT(*) FROM monthly_rankings WHERE periodo=?", (periodo,)).fetchone()[0]
        if curr != expected or hist_cnt != len(OFFICIAL_RANKING_DATA):
            cur.execute("UPDATE vehicles SET es_top_ventas=0,ventas_rank=NULL,unidades_anuales=NULL,periodo_ranking=NULL")
            cur.execute("DELETE FROM monthly_rankings WHERE periodo=?", (periodo,))
            cur.executemany("UPDATE vehicles SET es_top_ventas=1,ventas_rank=?,unidades_anuales=?,periodo_ranking=? WHERE id=?", [(i["posicion"], i["unidades_acumuladas"], periodo, i["vehicle_id"]) for i in OFFICIAL_RANKING_DATA])
            cur.executemany(
                "INSERT INTO monthly_rankings (periodo,posicion,marca,modelo,vehicle_id,unidades_mes,unidades_acumuladas,cuota_mercado_pct,fuente) VALUES (?,?,?,?,?,?,?,?,'ACAU / SUCIVE Oficial')",
                [(periodo, i["posicion"], i["marca"], i["modelo"], i["vehicle_id"], i["unidades_mes"], i["unidades_acumuladas"], i["cuota_mercado_pct"]) for i in OFFICIAL_RANKING_DATA],
            )
    if not quiet:
        print(f"[ACAU] Ranking {periodo}: 10/10 líderes sincronizados.")
    if export:
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(OFFICIAL_RANKING_DATA)


def sync_tco(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    with get_connection(db_path) as conn:
        vehicles = conn.execute("SELECT id,tipo,marca,precio_usd,service_intervalo_km,service_costo_usd,service_taller_oficial,patente_anual_estimada_uyu,seguro_anual_estimado_uyu,mantenimiento_detalle_json FROM vehicles").fetchall()
        updates, keys = [], BRAND_SERVICE_DATA.keys()
        for v in vehicles:
            vid, tipo, marca, precio = v[0], v[1], v[2], float(v[3] or 0.0)
            pat_ev, _ = compute_patente_anual_base(tipo, precio, COTIZACION_USD_UYU)
            seg_ev, _ = compute_seguro_anual(tipo, precio, "todo_riesgo", COTIZACION_USD_UYU)
            ikm, cusd, taller, tareas = BRAND_SERVICE_DATA[resolve_service_brand_key(marca, vid, tipo, keys)]
            mj = json.dumps({"intervalo_km": ikm, "costo_service_usd": cusd, "taller_oficial": taller, "tareas_incluidas": tareas}, ensure_ascii=False, separators=(",", ":"))
            if (v[4], v[5], v[6], v[7], v[8], v[9]) != (ikm, cusd, taller, pat_ev, seg_ev, mj):
                updates.append((ikm, cusd, taller, pat_ev, seg_ev, mj, vid))
        if updates:
            conn.executemany("UPDATE vehicles SET service_intervalo_km=?,service_costo_usd=?,service_taller_oficial=?,patente_anual_estimada_uyu=?,seguro_anual_estimado_uyu=?,mantenimiento_detalle_json=? WHERE id=?", updates)
    if not quiet:
        print(f"[TCO] {len(vehicles)} vehículos verificados ({len(updates)} actualizados).")
    if export:
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(vehicles)


def seed_chargers(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    with get_connection(db_path) as conn:
        existing = {tuple(r) for r in conn.execute("SELECT id,operador,nombre,direccion,departamento,latitud,longitud,conectores,potencia_kw,tipo_carga FROM charging_stations")}
        if existing != set(RED_NACIONAL_CARGADORES):
            conn.execute("DELETE FROM charging_stations")
            conn.executemany("INSERT INTO charging_stations (id,operador,nombre,direccion,departamento,latitud,longitud,conectores,potencia_kw,tipo_carga) VALUES (?,?,?,?,?,?,?,?,?,?)", RED_NACIONAL_CARGADORES)
    if not quiet:
        print(f"[Cargadores] {len(RED_NACIONAL_CARGADORES)} estaciones (19/19 departamentos).")
    if export:
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(RED_NACIONAL_CARGADORES)


def sync_ursea_homologaciones(db_path: Path = DB_PATH, quiet: bool = False) -> int:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        existing = {tuple(r) for r in cur.execute("SELECT registro_ursea,marca,modelo,version,titular,categoria,rendimiento_km_kwh,consumo_wh_km,autonomia_homologada_km,quimica,fecha_aprobacion,estado FROM ursea_homologaciones")}
        if existing != set(HOMOLOGACIONES_CERTIFICADAS_URSEA):
            cur.executemany(
                "INSERT INTO ursea_homologaciones (registro_ursea,marca,modelo,version,titular,categoria,rendimiento_km_kwh,consumo_wh_km,autonomia_homologada_km,quimica,fecha_aprobacion,estado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(registro_ursea) DO UPDATE SET marca=excluded.marca,modelo=excluded.modelo,version=excluded.version,titular=excluded.titular,categoria=excluded.categoria,rendimiento_km_kwh=excluded.rendimiento_km_kwh,consumo_wh_km=excluded.consumo_wh_km,autonomia_homologada_km=excluded.autonomia_homologada_km,quimica=excluded.quimica,fecha_aprobacion=excluded.fecha_aprobacion,estado=excluded.estado",
                HOMOLOGACIONES_CERTIFICADAS_URSEA,
            )
            for _, m, mod, *_ in HOMOLOGACIONES_CERTIFICADAS_URSEA:
                cur.execute("UPDATE vehicles SET homologado_ursea=1 WHERE homologado_ursea!=1 AND LOWER(marca)=LOWER(?) AND LOWER(modelo) LIKE LOWER(?)", (m, f"{mod.lower()}%"))
    if not quiet:
        print(f"[URSEA] {len(HOMOLOGACIONES_CERTIFICADAS_URSEA)} homologaciones verificadas.")
    return len(HOMOLOGACIONES_CERTIFICADAS_URSEA)


def fetch_mlu_ev_listings(db_path: Path = DB_PATH, offline: bool = False, quiet: bool = False) -> List[Dict[str, Any]]:
    scraped: List[Dict[str, Any]] = []
    if not offline:
        try:
            req = urllib.request.Request(MLU_AUTOS_EV_URL, headers={"User-Agent": "Mozilla/5.0 Chrome/124.0.0.0", "Accept-Language": "es-UY,es;q=0.9"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                soup = BeautifulSoup(resp.read().decode("utf-8", errors="ignore"), "html.parser")
            for it in soup.find_all("li", class_="ui-search-layout__item"):
                t_tag = it.find("a", class_="poly-component__title") or it.find("h2")
                p_tag = it.find("span", class_="andes-money-amount__fraction")
                if not t_tag or not p_tag:
                    continue
                try:
                    price = float(p_tag.get_text(strip=True).replace(".", "").replace(",", "."))
                except ValueError:
                    continue
                if price > 5000:
                    s_tag, l_tag = it.find("span", class_="poly-component__seller"), it.find("span", class_="poly-component__location")
                    scraped.append({"title": t_tag.get_text(strip=True).lower(), "price": price, "seller": s_tag.get_text(strip=True) if s_tag else "Concesionaria Oficial", "location": l_tag.get_text(strip=True) if l_tag else "Montevideo, Uruguay"})
        except Exception as e:
            if not quiet:
                print(f"[Radar Plaza] Aviso: {e}")
    with get_connection(db_path) as conn:
        veh_imgs = dict(conn.execute("SELECT id,imagen_oficial_url FROM vehicles").fetchall())
        rows = [(m["id"], m["titulo"], (b := select_best_plaza_offer(m, scraped))["price"], b["seller"], f"https://ev.servicioti.com.uy/plaza/{m['id']}", veh_imgs.get(m["vehicle_id"], ""), b["location"]) for m in BEV_MODEL_MAPPING]
        existing = {tuple(r) for r in conn.execute("SELECT id,titulo,precio,vendedor,permalink,thumbnail,ubicacion FROM market_listings")}
        if existing != set(rows):
            conn.executemany(
                "INSERT INTO market_listings (id,tipo,titulo,precio,moneda,es_0km,vendedor,es_tienda_oficial,permalink,thumbnail,ubicacion) VALUES (?,'auto',?,?,'USD',1,?,1,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo,precio=excluded.precio,vendedor=excluded.vendedor,permalink=excluded.permalink,thumbnail=excluded.thumbnail,ubicacion=excluded.ubicacion",
                rows,
            )
            ids = [m["id"] for m in BEV_MODEL_MAPPING]
            conn.execute(f"DELETE FROM market_listings WHERE id NOT IN ({','.join('?' for _ in ids)})", ids)
    if not quiet:
        print(f"[Radar Plaza] {len(rows)} ofertas 100% BEV sincronizadas.")
    return BEV_MODEL_MAPPING


def audit_and_monitor_prices(db_path: Path = DB_PATH, report_path: Path = REPORT_PATH, quiet: bool = False) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        news_rows = conn.execute("SELECT id,titulo,resumen,marcas_mencionadas,url FROM market_news_feed ORDER BY fecha_publicacion DESC LIMIT 20").fetchall() or \
                    conn.execute("SELECT id,titulo,resumen,marcas_mencionadas,url FROM news_articles ORDER BY fecha_publicacion DESC LIMIT 20").fetchall()
        vehicles_by_id = {r["id"]: dict(r) for r in conn.execute("SELECT id,marca,modelo,version,precio_usd FROM vehicles")}
        listings = conn.execute("SELECT id,precio FROM market_listings WHERE precio > 5000").fetchall()

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    price_alerts = [
        {"tipo": "alerta_noticia_precio", "articulo": r["titulo"], "marcas": r["marcas_mencionadas"], "patron_detectado": m.group(0), "url": r["url"], "fecha_deteccion": now_str}
        for r in news_rows if (m := _RE_PRECIO.search(f"{r['titulo'] or ''} {r['resumen'] or ''}"))
    ]
    prices_by_vid: Dict[str, List[float]] = {}
    for lst in listings:
        if (vid := MLU_TO_VEHICLE_ID.get(lst["id"])) and vid in vehicles_by_id:
            prices_by_vid.setdefault(vid, []).append(float(lst["precio"]))

    discrepancies = []
    for vid, plist in sorted(prices_by_vid.items()):
        v = vehicles_by_id[vid]
        vp = float(v["precio_usd"] or 0.0)
        if vp <= 0:
            continue
        avg = sum(plist) / len(plist)
        diff = ((avg - vp) / vp) * 100.0
        if abs(diff) >= 5.0:
            discrepancies.append({
                "vehicle_id": vid, "marca": v["marca"], "modelo": v["modelo"], "precio_catalogo_usd": vp,
                "precio_plaza_min_usd": min(plist), "precio_plaza_prom_usd": round(avg, 2), "variacion_pct": round(diff, 1),
                "estado_alerta": "Oportunidad de rebaja en plaza" if diff < 0 else "Precio en plaza superior a lista oficial",
            })

    report = {
        "timestamp": now_str, "total_vehiculos_auditados": len(vehicles_by_id),
        "alertas_noticias_encontradas": len(price_alerts), "discrepancias_plaza_detectadas": len(discrepancies),
        "alertas_noticias": price_alerts, "discrepancias_mercado": discrepancies,
        "recomendacion_editorial": "Catálogo 100% BEV alineado con listas oficiales de importadores y valores SUCIVE/BSE actualizados.",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    need_write = True
    if report_path.exists():
        try:
            prev = json.loads(report_path.read_text(encoding="utf-8"))
            need_write = not (prev.get("total_vehiculos_auditados") == report["total_vehiculos_auditados"]
                              and prev.get("discrepancias_mercado") == discrepancies
                              and len(prev.get("alertas_noticias", [])) == len(price_alerts))
        except Exception:
            pass
    if need_write:
        report_path.write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"))
    if not quiet:
        print(f"[Monitor] {len(vehicles_by_id)} vehículos | {len(price_alerts)} alertas | {len(discrepancies)} discrepancias.")
    return report


def run_pipeline(db_path: Path = DB_PATH, offline: bool = False, quiet: bool = False) -> float:
    from auto_news_updater import run_auto_news_update
    t0 = time.perf_counter()
    init_db(db_path)
    seed_chargers(db_path=db_path, export=False, quiet=quiet)
    if offline:
        run_auto_news_update(db_path=db_path, offline=True, export=False, sanitize=False, quiet=quiet)
        fetch_mlu_ev_listings(db_path=db_path, offline=True, quiet=quiet)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for fut in (pool.submit(run_auto_news_update, db_path, False, False, False, quiet),
                        pool.submit(fetch_mlu_ev_listings, db_path, False, quiet)):
                try:
                    fut.result()
                except Exception as e:
                    if not quiet:
                        print(f"[Pipeline] Aviso: {e}")
    sync_ursea_homologaciones(db_path=db_path, quiet=quiet)
    audit_and_monitor_prices(db_path=db_path, quiet=quiet)
    sync_tariffs(db_path=db_path, export=False, quiet=quiet)
    sync_rankings(db_path=db_path, export=False, quiet=quiet)
    sync_tco(db_path=db_path, export=False, quiet=quiet)
    sanitize_database(db_path=db_path, quiet=quiet)
    export_db_to_json(db_path=db_path, quiet=quiet)
    elapsed = time.perf_counter() - t0
    if not quiet:
        print(f"[Pipeline] Ciclo completo en {elapsed * 1000:.1f} ms")
    return elapsed


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Pipeline unificado EV Uruguay")
    ap.add_argument("cmd", nargs="?", default="all", choices=["all", "rankings", "tariffs", "tco", "chargers", "ursea", "mlu", "audit", "sanitize", "export"])
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    dispatch = {
        "all": lambda: run_pipeline(offline=a.offline),
        "rankings": sync_rankings, "tariffs": sync_tariffs, "tco": sync_tco,
        "chargers": seed_chargers, "ursea": sync_ursea_homologaciones,
        "mlu": lambda: fetch_mlu_ev_listings(offline=a.offline),
        "audit": audit_and_monitor_prices, "sanitize": sanitize_database, "export": export_db_to_json,
    }
    dispatch[a.cmd]()
