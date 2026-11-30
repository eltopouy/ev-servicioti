# -*- coding: utf-8 -*-
"""
Servicio de Inyección de Metadatos (XMP UTF-8 + EXIF Unicode) y Optimización WebP para EV Uruguay.
Autor: Andrés Franchi Ugartemendía (ServicioTI)
"""

from __future__ import annotations

import html
import io
import re
from pathlib import Path
from typing import List, Optional

from PIL import ExifTags, Image
from ev_domain import read_webp_xmp_fast

AUTOR_OFICIAL = "Andrés Franchi Ugartemendía"
AUTOR_ASCII = "Andres Franchi Ugartemendia"
URL_OFICIAL = "https://ev.servicioti.com.uy"
URL_SERVICIO_TI = "https://servicioti.com.uy"
COPYRIGHT_TEXTO = f"Copyright © 2026 {AUTOR_OFICIAL}. Todos los derechos reservados. - {URL_OFICIAL}"
COPYRIGHT_ASCII = f"Copyright (c) 2026 {AUTOR_ASCII} - {URL_OFICIAL}"
CREDITO_OFICIAL = f"{AUTOR_OFICIAL} - ServicioTI (EV Uruguay)"
SOFTWARE_TAG = "ServicioTI EV Visual Engine (ev.servicioti.com.uy)"


class MetadataImageService:
    """Inyecta metadatos oficiales ServicioTI y optimiza imágenes WebP/JPEG directamente en memoria."""

    @classmethod
    def _construir_paquete_xmp(
        cls,
        titulo: str,
        descripcion: str,
        categoria: str = "Movilidad Eléctrica",
        keywords: Optional[List[str]] = None,
    ) -> str:
        t_esc = html.escape(titulo or "Vehículo Eléctrico en Uruguay")
        d_esc = html.escape(descripcion or "Directorio y análisis de vehículos eléctricos en Uruguay - ServicioTI.")
        c_esc = html.escape(categoria.capitalize() if categoria else "Movilidad Eléctrica")
        lista_kw = keywords or [
            "EV Uruguay", "Autos Eléctricos Uruguay", "Movilidad Sostenible",
            "Montevideo", "ServicioTI", AUTOR_OFICIAL, c_esc,
        ]
        items_kw = "".join(f"<rdf:li>{html.escape(k)}</rdf:li>" for k in lista_kw)
        return (
            "<?xpacket begin='' id='W5M0MpCehiHzreSzNTczkc9d'?>\n"
            "<x:xmpmeta xmlns:x='adobe:ns:meta/'>\n"
            " <rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>\n"
            "  <rdf:Description rdf:about=''\n"
            "    xmlns:dc='http://purl.org/dc/elements/1.1/'\n"
            "    xmlns:xmp='http://ns.adobe.com/xap/1.0/'\n"
            "    xmlns:xmpRights='http://ns.adobe.com/xap/1.0/rights/'\n"
            "    xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/'>\n"
            f"   <dc:creator><rdf:Seq><rdf:li>{AUTOR_OFICIAL}</rdf:li></rdf:Seq></dc:creator>\n"
            f"   <dc:title><rdf:Alt><rdf:li xml:lang='x-default'>{t_esc}</rdf:li></rdf:Alt></dc:title>\n"
            f"   <dc:description><rdf:Alt><rdf:li xml:lang='x-default'>{d_esc}</rdf:li></rdf:Alt></dc:description>\n"
            f"   <dc:rights><rdf:Alt><rdf:li xml:lang='x-default'>{COPYRIGHT_TEXTO}</rdf:li></rdf:Alt></dc:rights>\n"
            f"   <dc:subject><rdf:Bag>{items_kw}</rdf:Bag></dc:subject>\n"
            "   <xmpRights:Marked>True</xmpRights:Marked>\n"
            f"   <xmpRights:WebStatement>{URL_OFICIAL}</xmpRights:WebStatement>\n"
            f"   <photoshop:Credit>{CREDITO_OFICIAL}</photoshop:Credit>\n"
            f"   <photoshop:Source>{URL_OFICIAL}</photoshop:Source>\n"
            f"   <photoshop:Category>{c_esc}</photoshop:Category>\n"
            f"   <xmp:CreatorTool>{SOFTWARE_TAG}</xmp:CreatorTool>\n"
            "  </rdf:Description>\n"
            " </rdf:RDF>\n"
            "</x:xmpmeta>\n"
            "<?xpacket end='w'?>"
        )

    @classmethod
    def guardar_con_metadatos(
        cls,
        img: Image.Image,
        destino: Path,
        titulo: str,
        descripcion: str = "",
        calidad: int = 80,
        formato: str = "WEBP",
    ) -> bool:
        """Guarda un objeto PIL.Image con XMP+EXIF ServicioTI sin archivos temporales PNG en disco."""
        path_destino = Path(destino)
        try:
            rgb = img if img.mode == "RGB" else img.convert("RGB")
            exif = Image.Exif()
            comentario = f"EV Uruguay • {URL_OFICIAL} • {AUTOR_OFICIAL} • {titulo[:100]}"
            exif[ExifTags.Base.UserComment] = b"UNICODE\x00" + comentario.encode("utf-16le")
            exif[ExifTags.Base.Artist] = AUTOR_ASCII
            exif[ExifTags.Base.Copyright] = COPYRIGHT_ASCII
            exif[ExifTags.Base.Software] = SOFTWARE_TAG
            desc_limpia = re.sub(r"[^\x20-\x7EáéíóúÁÉÍÓÚñÑüÜ¿¡.,;:\-]", " ", descripcion or titulo)[:180]
            exif[ExifTags.Base.ImageDescription] = desc_limpia.encode("latin-1", errors="replace").decode("latin-1")

            xmp_bytes = cls._construir_paquete_xmp(titulo=titulo, descripcion=descripcion).encode("utf-8")
            buf = io.BytesIO()
            fmt = (formato or ("WEBP" if path_destino.suffix.lower() == ".webp" else "JPEG")).upper()
            if fmt == "WEBP" or path_destino.suffix.lower() == ".webp":
                rgb.save(buf, format="WEBP", quality=calidad, method=4, exif=exif, xmp=xmp_bytes)
            else:
                rgb.save(buf, format="JPEG", quality=calidad, optimize=True, progressive=True, subsampling=1, exif=exif, xmp=xmp_bytes)

            path_destino.parent.mkdir(parents=True, exist_ok=True)
            path_destino.write_bytes(buf.getvalue())
            return True
        except Exception as e:
            print(f"[Metadatos] Error al procesar {path_destino.name}: {e}")
            return False

    @classmethod
    def inyectar_y_optimizar(
        cls,
        ruta_imagen: Path,
        titulo: str,
        descripcion: str = "",
        calidad: int = 80,
        destino: Optional[Path] = None,
        formato: str = "WEBP",
    ) -> bool:
        path_origen = Path(ruta_imagen)
        if not path_origen.exists():
            return False
        with Image.open(path_origen) as img:
            return cls.guardar_con_metadatos(
                img,
                destino=Path(destino) if destino else path_origen,
                titulo=titulo,
                descripcion=descripcion,
                calidad=calidad,
                formato=formato,
            )

    @classmethod
    def auditar_xmp_directorio(cls, root_dir: Path, use_cache: bool = False) -> List[Path]:
        """Retorna todos los .webp sin marca XMP ServicioTI usando os.scandir (0 syscalls stat extra) + RIFF paralelo."""
        import os
        from concurrent.futures import ThreadPoolExecutor

        def _walk_webp(base: str):
            stack = [base]
            while stack:
                d = stack.pop()
                try:
                    with os.scandir(d) as it:
                        for e in it:
                            if e.is_dir(follow_symlinks=False):
                                stack.append(e.path)
                            elif e.name.endswith(".webp"):
                                yield e
                except OSError:
                    continue

        entries = list(_walk_webp(str(root_dir)))
        if not entries:
            return []

        if use_cache:
            cache = getattr(cls, "_xmp_stat_cache", {})
            missing: List[Path] = []
            to_scan = []
            for e in entries:
                st = e.stat(follow_symlinks=False)
                sig = (st.st_mtime_ns, st.st_size)
                cached = cache.get(e.path)
                if cached is not None and cached[0] == sig:
                    if not cached[1]:
                        missing.append(Path(e.path))
                else:
                    to_scan.append((e.path, sig))
            if to_scan:
                with ThreadPoolExecutor(max_workers=16) as pool:
                    flags = pool.map(lambda item: b"ServicioTI" in read_webp_xmp_fast(Path(item[0])), to_scan)
                    for (fpath, sig), ok in zip(to_scan, flags):
                        cache[fpath] = (sig, ok)
                        if not ok:
                            missing.append(Path(fpath))
                cls._xmp_stat_cache = cache
            return sorted(missing)

        paths = [Path(e.path) for e in entries]
        with ThreadPoolExecutor(max_workers=16) as pool:
            flags = pool.map(lambda p: b"ServicioTI" in read_webp_xmp_fast(p), paths)
            return sorted(p for p, ok in zip(paths, flags) if not ok)
