import re

from django import forms
from django.core.exceptions import ValidationError

TAMANO_MAXIMO_FOTO = 5 * 1024 * 1024
TIPOS_FOTO = ("image/jpeg", "image/png", "image/webp")


EXTENSIONES_EVIDENCIA = {"jpg", "jpeg", "png", "webp", "pdf"}
ACCEPT_EVIDENCIA = "image/jpeg,image/png,image/webp,application/pdf"


def tipo_por_firma(archivo):
    """Tipo real según los primeros bytes (D-074), no según el nombre ni lo que declara el navegador."""
    posicion = archivo.tell() if hasattr(archivo, "tell") else 0
    archivo.seek(0)
    cabecera = archivo.read(16)
    archivo.seek(posicion)
    if cabecera.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if cabecera.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP":
        return "webp"
    if cabecera.startswith(b"%PDF-"):
        return "pdf"
    return None


def _imagen_integra(archivo):
    from PIL import Image

    try:
        archivo.seek(0)
        Image.open(archivo).verify()
    except Exception:
        return False
    finally:
        archivo.seek(0)
    return True


def validar_evidencia(archivo, permitir_pdf=True):
    """Evidencia de gestiones y tareas: JPG, PNG, WebP o PDF de hasta 5 MB, comprobados por su firma.

    El nombre del archivo pasa a la extensión real detectada: un ejecutable renombrado a .jpg se rechaza.
    """
    if archivo.size > TAMANO_MAXIMO_FOTO:
        raise forms.ValidationError("La evidencia no puede superar 5 MB.")
    tipo = tipo_por_firma(archivo)
    permitidos = "JPG, PNG, WebP o PDF" if permitir_pdf else "JPG, PNG o WebP"
    if tipo is None or (tipo == "pdf" and not permitir_pdf):
        raise forms.ValidationError(f"El archivo no es una foto {permitidos} válida. Solo se aceptan {permitidos}.")
    if tipo != "pdf" and not _imagen_integra(archivo):
        raise forms.ValidationError("La foto está dañada o no se puede abrir.")
    archivo.name = f"evidencia.{tipo}"
    return archivo


def validar_foto(imagen):
    """Compatibilidad: solo fotos (sin PDF), con la misma comprobación por firma."""
    return validar_evidencia(imagen, permitir_pdf=False)


def es_pdf(nombre):
    return str(nombre or "").lower().endswith(".pdf")


# --- Teléfonos chilenos -------------------------------------------------------------------
_SEPARADORES = re.compile(r"[\s\-\.\(\)]")
MENSAJE_TELEFONO = (
    "Ingresa un teléfono chileno válido de 9 dígitos, por ejemplo +56 9 1234 5678 (celular) "
    "o +56 2 2123 4567 (fijo)."
)


def _digitos_nacionales(valor):
    """Los 9 dígitos nacionales, o None si el número no es un teléfono chileno válido."""
    texto = _SEPARADORES.sub("", str(valor or "").strip())
    if texto.startswith("+"):
        if not texto.startswith("+56"):
            return None
        texto = texto[3:]
    elif len(texto) == 11 and texto.startswith("56"):
        texto = texto[2:]
    if len(texto) != 9 or not texto.isdigit() or texto[0] in "01":
        return None
    return texto


def validar_telefono_cl(valor):
    """Acepta celulares (9 XXXX XXXX) y fijos (2 XXXX XXXX o código de área), con o sin +56,
    espacios, guiones o paréntesis."""
    if _digitos_nacionales(valor) is None:
        raise ValidationError(MENSAJE_TELEFONO, code="telefono_invalido")


def normalizar_telefono(valor):
    """Formato de almacenamiento `+56XXXXXXXXX`. Un valor vacío queda vacío."""
    if not str(valor or "").strip():
        return ""
    digitos = _digitos_nacionales(valor)
    if digitos is None:
        raise ValidationError(MENSAJE_TELEFONO, code="telefono_invalido")
    return f"+56{digitos}"
