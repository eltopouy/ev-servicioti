# -*- coding: utf-8 -*-
"""Motor visual en memoria: XMP UTF-8 + EXIF ServicioTI, auditoría RIFF, estudio, badges y Pixel Art 16-Bit."""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import io
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import ExifTags, Image, ImageDraw, ImageFilter
from ev_domain import generar_nombre_badge, generar_nombre_pixel_art, read_webp_xmp_fast
from storage import BASE_DIR, get_connection

AUTOR_OFICIAL = "Andrés Franchi Ugartemendía"
AUTOR_ASCII = "Andres Franchi Ugartemendia"
URL_OFICIAL = "https://ev.servicioti.com.uy"
COPYRIGHT_TEXTO = f"Copyright © 2026 {AUTOR_OFICIAL}. Todos los derechos reservados. - {URL_OFICIAL}"
COPYRIGHT_ASCII = f"Copyright (c) 2026 {AUTOR_ASCII} - {URL_OFICIAL}"
CREDITO_OFICIAL = f"{AUTOR_OFICIAL} - ServicioTI (EV Uruguay)"
SOFTWARE_TAG = "ServicioTI EV Visual Engine (ev.servicioti.com.uy)"
IMG_DIR = BASE_DIR / "assets" / "img"
PROFILE_DIR = os.path.expanduser("~/.gemini_automation_profile")


class MetadataImageService:
    """Inyección XMP/EXIF en memoria y auditoría RIFF paralela sobre WebP."""

    @classmethod
    def _build_xmp(cls, titulo: str, descripcion: str, categoria: str = "Movilidad Eléctrica", keywords: Optional[List[str]] = None) -> bytes:
        t = html.escape(titulo or "Vehículo Eléctrico en Uruguay")
        d = html.escape(descripcion or "Directorio y análisis de vehículos eléctricos en Uruguay - ServicioTI.")
        c = html.escape(categoria.capitalize() if categoria else "Movilidad Eléctrica")
        kw = "".join(f"<rdf:li>{html.escape(k)}</rdf:li>" for k in (keywords or [
            "EV Uruguay", "Autos Eléctricos Uruguay", "Movilidad Sostenible", "Montevideo", "ServicioTI", AUTOR_OFICIAL, c
        ]))
        return (
            "<?xpacket begin='' id='W5M0MpCehiHzreSzNTczkc9d'?><x:xmpmeta xmlns:x='adobe:ns:meta/'>"
            "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
            "<rdf:Description rdf:about='' xmlns:dc='http://purl.org/dc/elements/1.1/' "
            "xmlns:xmp='http://ns.adobe.com/xap/1.0/' xmlns:xmpRights='http://ns.adobe.com/xap/1.0/rights/' "
            "xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/'>"
            f"<dc:creator><rdf:Seq><rdf:li>{AUTOR_OFICIAL}</rdf:li></rdf:Seq></dc:creator>"
            f"<dc:title><rdf:Alt><rdf:li xml:lang='x-default'>{t}</rdf:li></rdf:Alt></dc:title>"
            f"<dc:description><rdf:Alt><rdf:li xml:lang='x-default'>{d}</rdf:li></rdf:Alt></dc:description>"
            f"<dc:rights><rdf:Alt><rdf:li xml:lang='x-default'>{COPYRIGHT_TEXTO}</rdf:li></rdf:Alt></dc:rights>"
            f"<dc:subject><rdf:Bag>{kw}</rdf:Bag></dc:subject>"
            f"<xmpRights:Marked>True</xmpRights:Marked><xmpRights:WebStatement>{URL_OFICIAL}</xmpRights:WebStatement>"
            f"<photoshop:Credit>{CREDITO_OFICIAL}</photoshop:Credit><photoshop:Source>{URL_OFICIAL}</photoshop:Source>"
            f"<photoshop:Category>{c}</photoshop:Category><xmp:CreatorTool>{SOFTWARE_TAG}</xmp:CreatorTool>"
            "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>"
        ).encode("utf-8")

    @classmethod
    def guardar_con_metadatos(cls, img: Image.Image, destino: Path, titulo: str, descripcion: str = "", calidad: int = 80, formato: str = "WEBP") -> bool:
        path = Path(destino)
        try:
            rgb = img if img.mode == "RGB" else img.convert("RGB")
            exif = Image.Exif()
            exif[ExifTags.Base.UserComment] = b"UNICODE\x00" + f"EV Uruguay • {URL_OFICIAL} • {AUTOR_OFICIAL} • {titulo[:100]}".encode("utf-16le")
            exif[ExifTags.Base.Artist] = AUTOR_ASCII
            exif[ExifTags.Base.Copyright] = COPYRIGHT_ASCII
            exif[ExifTags.Base.Software] = SOFTWARE_TAG
            exif[ExifTags.Base.ImageDescription] = re.sub(r"[^\x20-\x7EáéíóúÁÉÍÓÚñÑüÜ¿¡.,;:\-]", " ", descripcion or titulo)[:180].encode("latin-1", "replace").decode("latin-1")
            buf = io.BytesIO()
            fmt = (formato or ("WEBP" if path.suffix.lower() == ".webp" else "JPEG")).upper()
            xmp = cls._build_xmp(titulo, descripcion)
            if fmt == "WEBP" or path.suffix.lower() == ".webp":
                rgb.save(buf, format="WEBP", quality=calidad, method=4, exif=exif, xmp=xmp)
            else:
                rgb.save(buf, format="JPEG", quality=calidad, optimize=True, progressive=True, subsampling=1, exif=exif, xmp=xmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(buf.getvalue())
            return True
        except Exception as e:
            print(f"[Metadatos] Error en {path.name}: {e}")
            return False

    @classmethod
    def auditar_xmp_directorio(cls, root_dir: Path) -> List[Path]:
        """Retorna todos los .webp sin marca XMP ServicioTI (scandir + seek RIFF paralelo)."""
        paths: List[Path] = []
        stack = [str(root_dir)]
        while stack:
            try:
                with os.scandir(stack.pop()) as it:
                    for e in it:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.name.endswith(".webp"):
                            paths.append(Path(e.path))
            except OSError:
                continue
        if not paths:
            return []
        with ThreadPoolExecutor(max_workers=16) as pool:
            flags = pool.map(lambda p: b"ServicioTI" in read_webp_xmp_fast(p), paths)
            return sorted(p for p, ok in zip(paths, flags) if not ok)


class GeminiStudioPipeline:
    """Compositor fotográfico editorial 4:3/4:5, badges circulares, Pixel Art 16-Bit y puente Gemini Web."""

    @classmethod
    def componer_estudio(cls, img_src: Image.Image, size: Tuple[int, int] = (1200, 900)) -> Image.Image:
        w, h = size
        canvas = Image.new("RGB", (w, h), (253, 253, 254))
        draw, floor_y = ImageDraw.Draw(canvas), int(h * 0.62)
        for y in range(floor_y, h):
            val = int(253 - ((y - floor_y) / float(h - floor_y)) * 14)
            draw.line([(0, y), (w, y)], fill=(val, val, val + 1))
        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse([(int(w * 0.1), int(h * 0.72)), (int(w * 0.9), int(h * 0.84))], fill=(0, 0, 0, 68))
        canvas.paste(shadow := shadow.filter(ImageFilter.GaussianBlur(radius=24)), (0, 0), shadow)
        src = img_src.convert("RGB")
        ratio = min((w * 0.92) / src.width, (h * 0.76) / src.height)
        nw, nh = max(10, int(src.width * ratio)), max(10, int(src.height * ratio))
        canvas.paste(src.resize((nw, nh), Image.Resampling.LANCZOS), ((w - nw) // 2, (h - nh) // 2))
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
        return MetadataImageService.guardar_con_metadatos(final, output_path, f"Badge Circular - {titulo}", calidad=85)

    @classmethod
    def generar_pixel_art(cls, img_hero: Image.Image, output_path: Path, titulo: str) -> bool:
        retro = img_hero.resize((64, 64), Image.Resampling.BILINEAR).quantize(colors=16, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB").resize((128, 128), Image.Resampling.NEAREST)
        return MetadataImageService.guardar_con_metadatos(retro, output_path, f"Pixel Art Retro 16-Bit - {titulo}", calidad=88)

    @classmethod
    async def sustituir_fondo_con_gemini_web(cls, imagen_path: Path, marca: str, modelo: str, output_path: Path, headless: bool = True) -> bool:
        prompt = f"Conserva intacta la carrocería original de este vehículo eléctrico {marca} {modelo}. Sustituye únicamente el fondo por un estudio minimalista blanco puro con sombra suave."
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                ctx = await p.chromium.launch_persistent_context(user_data_dir=PROFILE_DIR, channel="chrome", headless=headless, args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
                page = await ctx.new_page()
                await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=30000)
                box = await page.wait_for_selector("div[contenteditable='true'], textarea, rich-textarea", timeout=10000)
                if (upload := await page.query_selector("button[aria-label*='upload'], button[aria-label*='Subir']")) and imagen_path.exists():
                    async with page.expect_file_chooser() as fc:
                        await upload.click()
                    await (await fc.value).set_files(str(imagen_path))
                await box.fill(prompt); await page.keyboard.press("Enter")
                el = await page.wait_for_selector("img[src*='googleusercontent.com/gg/']", timeout=35000)
                data_url = await page.evaluate("async s => { const b = await (await fetch(s)).blob(); return await new Promise(r => { const f = new FileReader(); f.onloadend = () => r(f.result); f.readAsDataURL(b); }); }", await el.get_attribute("src"))
                with Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1]))) as im_g:
                    ok = MetadataImageService.guardar_con_metadatos(cls.componer_estudio(im_g), output_path, f"{marca} {modelo} - Estudio Editorial Oficial - EV Uruguay")
                await ctx.close()
                return ok
        except Exception as e:
            print(f"[Gemini Web] Fallback local: {e}")
            return False

    @classmethod
    def procesar_vehiculo(cls, vehicle_id: str, usar_gemini_web: bool = False) -> bool:
        with get_connection() as conn:
            row = conn.execute("SELECT id,tipo,marca,modelo,version,imagen_oficial_url FROM vehicles WHERE id=?", (vehicle_id,)).fetchone()
        if not row or not (hero_path := BASE_DIR / row["imagen_oficial_url"]).exists():
            return False
        if usar_gemini_web:
            asyncio.run(cls.sustituir_fondo_con_gemini_web(hero_path, row["marca"], row["modelo"], hero_path))
        v_dir, title = IMG_DIR / row["id"], f"{row['marca']} {row['modelo']}"
        with Image.open(hero_path) as hero:
            cls.generar_badge_circular(hero, v_dir / generar_nombre_badge(row["marca"], row["modelo"], row["version"] or "", row["tipo"]), title)
            cls.generar_pixel_art(hero, v_dir / generar_nombre_pixel_art(row["marca"], row["modelo"], row["version"] or "", row["tipo"]), title)
        return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Motor Visual EV Uruguay (estudio, badges, pixel art, XMP).")
    ap.add_argument("--vehicle", type=str)
    ap.add_argument("--use-gemini-web", action="store_true")
    ap.add_argument("--audit-xmp", action="store_true")
    args = ap.parse_args()
    if args.audit_xmp:
        print(f"[XMP] Faltantes: {len(MetadataImageService.auditar_xmp_directorio(IMG_DIR))}")
    elif args.vehicle:
        GeminiStudioPipeline.procesar_vehiculo(args.vehicle, args.use_gemini_web)
    else:
        ap.print_help()
