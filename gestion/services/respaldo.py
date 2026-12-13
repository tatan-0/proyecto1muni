"""Respaldo de la base y de los archivos subidos (D-078).

Genera `sgr-respaldo-AAAAMMDD-HHMMSS.zip` con:
- `datos.json`: todos los datos (dumpdata), sin sesiones ni tablas que Django recrea solo;
- `media/...`: fotos y PDF de evidencia, solo si se guardan en el disco del servidor;
- `LEEME.txt`: cómo restaurarlo.
Después borra los respaldos más antiguos y deja los últimos `conservar`.
"""
import os
import re
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.management import call_command
from django.utils import timezone

PATRON = re.compile(r"^sgr-respaldo-\d{8}-\d{6}(-\d+)?\.zip$")
EXCLUIR = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]


def destino_por_defecto():
    return Path(os.environ.get("SGR_RESPALDO_DIR") or Path(settings.BASE_DIR) / "respaldos")


def _leeme(con_archivos):
    archivos = (
        "3. Copiar la carpeta media/ del ZIP a MEDIA_ROOT del servidor."
        if con_archivos
        else "3. Las fotos y PDF no se incluyen: están en el bucket S3, que guarda sus propias versiones."
    )
    return (
        "Respaldo del Sistema de Gestión de Resultados (SGR) - Municipalidad de La Serena\n"
        f"Creado: {timezone.localtime():%d-%m-%Y %H:%M}\n\n"
        "Contiene datos personales de funcionarios y vecinos: guárdalo en un lugar con acceso restringido.\n\n"
        "Cómo restaurar en una base vacía:\n"
        "1. python manage.py migrate\n"
        "2. python manage.py loaddata datos.json\n"
        f"{archivos}\n"
    )


def _nombre_libre(destino):
    base = f"sgr-respaldo-{timezone.localtime():%Y%m%d-%H%M%S}"
    ruta, n = destino / f"{base}.zip", 2
    while ruta.exists():
        ruta, n = destino / f"{base}-{n}.zip", n + 1
    return ruta


def rotar(destino, conservar):
    """Borra los respaldos más antiguos; solo toca archivos con el nombre de un respaldo."""
    respaldos = sorted(
        (p for p in Path(destino).iterdir() if p.is_file() and PATRON.match(p.name)),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    borrados = respaldos[max(conservar, 1):]
    for viejo in borrados:
        viejo.unlink()
    return borrados


def crear_respaldo(destino=None, conservar=7):
    destino = Path(destino) if destino else destino_por_defecto()
    destino.mkdir(parents=True, exist_ok=True)
    con_archivos = isinstance(default_storage, FileSystemStorage)  # en AWS con bucket, es S3
    ruta = _nombre_libre(destino)
    parcial = ruta.with_suffix(".zip.tmp")
    with tempfile.TemporaryDirectory(dir=destino) as tmp:
        datos = Path(tmp) / "datos.json"
        with open(datos, "w", encoding="utf-8") as salida:  # --output usaría la codificación de Windows
            call_command("dumpdata", exclude=EXCLUIR, natural_foreign=True, natural_primary=True,
                         indent=1, stdout=salida, verbosity=0)
        with zipfile.ZipFile(parcial, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.write(datos, "datos.json")
            z.writestr("LEEME.txt", _leeme(con_archivos))
            n_archivos = 0
            media = Path(default_storage.location) if con_archivos else None
            if media and media.is_dir():
                for archivo in sorted(media.rglob("*")):
                    if archivo.is_file():
                        z.write(archivo, "media/" + archivo.relative_to(media).as_posix())
                        n_archivos += 1
    parcial.replace(ruta)
    borrados = rotar(destino, conservar)
    return ruta, n_archivos, borrados
