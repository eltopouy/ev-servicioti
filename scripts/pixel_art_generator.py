# -*- coding: utf-8 -*-
"""
Generador Autónomo de Sprites Pixel Art 16-Bit en Memoria para EV Uruguay (ev.servicioti.com.uy).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image
from db_manager import BASE_DIR, get_connection
from ev_domain import generar_nombre_pixel_art
from metadata_image_service import MetadataImageService

IMG_DIR = BASE_DIR / "assets" / "img"


def generar_pixel_art_sprite(source_path: Path, dest_path: Path, titulo: str) -> bool:
    try:
        with Image.open(source_path) as img:
            small = img.resize((64, 64), Image.Resampling.BILINEAR)
            pixelated = small.quantize(colors=16, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB")
            retro = pixelated.resize((128, 128), Image.Resampling.NEAREST)
            return MetadataImageService.guardar_con_metadatos(
                retro,
                destino=dest_path,
                titulo=f"Icono Pixel Art 16-Bit - {titulo}",
                descripcion=f"Icono retro estilo arcade 16-Bit de {titulo} para EV Uruguay.",
                calidad=88,
            )
    except Exception as e:
        print(f"[PixelArt] Error en {source_path}: {e}")
        return False


def procesar_todo_catalogo() -> int:
    conn = get_connection()
    vehiculos = conn.execute("SELECT id, marca, modelo, version, tipo FROM vehicles").fetchall()
    conn.close()

    generados = 0
    for v in vehiculos:
        v_dir = IMG_DIR / v["id"]
        if not v_dir.exists():
            continue
        heroes = list(v_dir.glob("01-vista-isometrica-*.webp")) or list(v_dir.glob("01-*.webp"))
        if not heroes:
            continue
        pname = generar_nombre_pixel_art(v["marca"], v["modelo"], v["version"] or "", v["tipo"])
        if generar_pixel_art_sprite(heroes[0], v_dir / pname, f"{v['marca']} {v['modelo']}"):
            generados += 1
    print(f"[PixelArt] {generados} sprites generados con XMP ServicioTI.")
    return generados


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generador de iconos Pixel Art 16-Bit.")
    parser.add_argument("--all", action="store_true", default=True)
    parser.parse_args()
    procesar_todo_catalogo()
