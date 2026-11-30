# -*- coding: utf-8 -*-
"""
Sincronizador de Estaciones de Carga UTE Mueve para EV Uruguay (ev.servicioti.com.uy).
Cobertura verificada de los 19 departamentos del Uruguay (29 estaciones georreferenciadas).
"""

from __future__ import annotations

from pathlib import Path

from db_manager import DB_PATH, get_connection

# (id, operador, nombre, direccion, departamento, lat, lon, conectores, potencia_kw, tipo_carga)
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


def seed_chargers(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute("DELETE FROM charging_stations;")
    cur.executemany(
        """
        INSERT INTO charging_stations (
            id, operador, nombre, direccion, departamento, latitud, longitud,
            conectores, potencia_kw, tipo_carga
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        RED_NACIONAL_CARGADORES,
    )
    conn.commit()
    conn.close()

    if not quiet:
        print(f"[Cargadores] {len(RED_NACIONAL_CARGADORES)} estaciones UTE Mueve sincronizadas (19/19 departamentos).")
    if export:
        from export_to_json import export_db_to_json
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(RED_NACIONAL_CARGADORES)


if __name__ == "__main__":
    seed_chargers()
