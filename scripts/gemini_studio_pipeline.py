# -*- coding: utf-8 -*-
"""
Pipeline Editorial de Estudio 4:3 / 4:5, Badges Circulares, Pixel Art y Gemini Web para EV Uruguay.
Opera en memoria sin archivos PNG temporales e inyecta XMP UTF-8 + EXIF ServicioTI.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import os
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFilter
from db_manager import BASE_DIR, get_connection
from ev_domain import generar_nombre_badge, generar_nombre_pixel_art
from metadata_image_service import MetadataImageService

IMG_DIR = BASE_DIR / "assets" / "img"
PROFILE_DIR = os.path.expanduser("~/.gemini_automation_profile")


class GeminiStudioPipeline:
    """Compositor fotográfico editorial y puente opcional con Gemini Web (Imagen 3)."""

    @classmethod
    def componer_estudio(cls, img_src: Image.Image, size: Tuple[int, int] = (1200, 900)) -> Image.Image:
        w, h = size
        canvas = Image.new("RGB", (w, h), (253, 253, 254))
        draw = ImageDraw.Draw(canvas)
        floor_y = int(h * 0.62)
        for y in range(floor_y, h):
            val = int(253 - ((y - floor_y) / float(h - floor_y)) * 14)
            draw.line([(0, y), (w, y)], fill=(val, val, val + 1))

        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse(
            [(int(w * 0.1), int(h * 0.72)), (int(w * 0.9), int(h * 0.84))], fill=(0, 0, 0, 68)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=24))
        canvas.paste(shadow, (0, 0), shadow)

        src = img_src.convert("RGB")
        ratio = min((w * 0.92) / float(src.width), (h * 0.76) / float(src.height))
        nw, nh = max(10, int(src.width * ratio)), max(10, int(src.height * ratio))
        scaled = src.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas.paste(scaled, ((w - nw) // 2, (h - nh) // 2))
        return canvas

    @classmethod
    def generar_badge_circular(cls, img_hero: Image.Image, output_path: Path, titulo: str) -> bool:
        thumb = img_hero.resize((128, 128), Image.Resampling.LANCZOS).convert("RGBA")
        mask = Image.new("L", (128, 128), 0)
        ImageDraw.Draw(mask).ellipse((2, 2, 126, 126), fill=255)
        badge = Image.new("RGBA", (128, 128), (255, 255, 255, 0))
        badge.paste(thumb, (0, 0), mask=mask)
        ImageDraw.Draw(badge).ellipse((2, 2, 126, 126), outline=(17, 24, 39, 210), width=2)
        final = Image.new("RGB", (128, 128), (255, 255, 255))
        final.paste(badge, (0, 0), badge)
        return MetadataImageService.guardar_con_metadatos(
            final, output_path, titulo=f"Badge Circular - {titulo}",
            descripcion=f"Miniatura circular de {titulo} - EV Uruguay", calidad=85,
        )

    @classmethod
    def generar_pixel_art(cls, img_hero: Image.Image, output_path: Path, titulo: str) -> bool:
        small = img_hero.resize((64, 64), Image.Resampling.BILINEAR)
        retro = small.quantize(colors=16, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB").resize((128, 128), Image.Resampling.NEAREST)
        return MetadataImageService.guardar_con_metadatos(
            retro, output_path, titulo=f"Pixel Art Retro 16-Bit - {titulo}",
            descripcion=f"Icono arcade 16-Bit de {titulo} - EV Uruguay", calidad=88,
        )

    @classmethod
    async def sustituir_fondo_con_gemini_web(cls, imagen_path: Path, marca: str, modelo: str, output_path: Path, headless: bool = True) -> bool:
        prompt = (
            f"Conserva intacta la carrocería original de este vehículo eléctrico {marca} {modelo}. "
            "Sustituye únicamente el fondo por un estudio minimalista blanco puro con sombra suave en el piso."
        )
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                ctx = await p.chromium.launch_persistent_context(
                    user_data_dir=PROFILE_DIR, channel="chrome", headless=headless,
                    args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
                )
                page = await ctx.new_page()
                await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=30000)
                box = await page.wait_for_selector("div[contenteditable='true'], textarea, rich-textarea", timeout=10000)
                upload = await page.query_selector("button[aria-label*='upload'], button[aria-label*='Subir']")
                if upload and imagen_path.exists():
                    async with page.expect_file_chooser() as fc:
                        await upload.click()
                    await (await fc.value).set_files(str(imagen_path))
                await box.fill(prompt)
                await page.keyboard.press("Enter")
                el = await page.wait_for_selector("img[src*='googleusercontent.com/gg/']", timeout=35000)
                data_url = await page.evaluate(
                    "async s => { const b = await (await fetch(s)).blob(); return await new Promise(r => { const f = new FileReader(); f.onloadend = () => r(f.result); f.readAsDataURL(b); }); }",
                    await el.get_attribute("src"),
                )
                raw = base64.b64decode(data_url.split(",", 1)[1])
                with Image.open(io.BytesIO(raw)) as im_g:
                    ok = MetadataImageService.guardar_con_metadatos(
                        cls.componer_estudio(im_g), output_path,
                        titulo=f"{marca} {modelo} - Estudio Editorial Oficial - EV Uruguay",
                        descripcion=f"Fotografía oficial de estudio de {marca} {modelo}.",
                    )
                await ctx.close()
                return ok
        except Exception as e:
            print(f"[Gemini Web] Fallback local: {e}")
            return False

    @classmethod
    def procesar_vehiculo(cls, vehicle_id: str, usar_gemini_web: bool = False) -> bool:
        conn = get_connection()
        row = conn.execute("SELECT id, tipo, marca, modelo, version, imagen_oficial_url FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        conn.close()
        if not row:
            return False
        hero_path = BASE_DIR / row["imagen_oficial_url"]
        if not hero_path.exists():
            return False
        if usar_gemini_web:
            asyncio.run(cls.sustituir_fondo_con_gemini_web(hero_path, row["marca"], row["modelo"], hero_path))
        v_dir = IMG_DIR / row["id"]
        with Image.open(hero_path) as hero_img:
            cls.generar_badge_circular(hero_img, v_dir / generar_nombre_badge(row["marca"], row["modelo"], row["version"] or "", row["tipo"]), f"{row['marca']} {row['modelo']}")
            cls.generar_pixel_art(hero_img, v_dir / generar_nombre_pixel_art(row["marca"], row["modelo"], row["version"] or "", row["tipo"]), f"{row['marca']} {row['modelo']}")
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline de Estudio Fotográfico EV Uruguay.")
    parser.add_argument("--vehicle", type=str)
    parser.add_argument("--use-gemini-web", action="store_true")
    args = parser.parse_args()
    if args.vehicle:
        GeminiStudioPipeline.procesar_vehiculo(args.vehicle, usar_gemini_web=args.use_gemini_web)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
