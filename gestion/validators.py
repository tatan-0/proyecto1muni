import re
import unicodedata

from django import forms
from django.core.exceptions import ValidationError

TAMANO_MAXIMO_FOTO = 5 * 1024 * 1024
TIPOS_FOTO = ("image/jpeg", "image/png", "image/webp")


EXTENSIONES_EVIDENCIA = {"jpg", "jpeg", "png", "webp", "pdf", "txt"}
# Gestiones y ajustes: sin TXT (no cambian). Tareas y tubo: también TXT (D-086).
ACCEPT_EVIDENCIA = "image/jpeg,image/png,image/webp,application/pdf"
ACCEPT_EVIDENCIA_CON_TXT = ACCEPT_EVIDENCIA + ",text/plain,.txt"
TAMANO_MAXIMO_TXT = 1024 * 1024
MENSAJE_TXT_ILEGIBLE = "El archivo de texto no se puede leer. Guárdalo como UTF-8."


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


def _texto_valido(archivo):
    """TXT de evidencia (D-086): no tiene firma, así que se valida por contenido.

    Hasta 1 MB, UTF-8 (con o sin BOM) o cp1252 (Bloc de notas antiguo), sin bytes nulos ni caracteres
    de control salvo tabulación y saltos de línea. Devuelve un archivo nuevo, siempre en UTF-8.
    """
    from django.core.files.uploadedfile import SimpleUploadedFile

    if archivo.size > TAMANO_MAXIMO_TXT:
        raise forms.ValidationError("El archivo de texto no puede superar 1 MB.")
    archivo.seek(0)
    datos = archivo.read()
    archivo.seek(0)
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            texto = datos.decode(codificacion)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise forms.ValidationError(MENSAJE_TXT_ILEGIBLE)
    if any(unicodedata.category(c) == "Cc" and c not in "\t\n\r" for c in texto):
        raise forms.ValidationError(
            "El archivo no es un texto válido: tiene caracteres que no son de texto. Solo se aceptan "
            "JPG, PNG, WebP, PDF o TXT."
        )
    return SimpleUploadedFile("evidencia.txt", texto.encode("utf-8"), content_type="text/plain")


def validar_evidencia(archivo, permitir_pdf=True, permitir_txt=False):
    """Evidencia: JPG, PNG, WebP o PDF de hasta 5 MB, comprobados por su firma (D-074).

    Con `permitir_txt` (solo tareas y tubo, D-086) también acepta TXT de hasta 1 MB, validado por su
    contenido y re-codificado en UTF-8. El nombre del archivo pasa a la extensión real detectada: un
    ejecutable renombrado a .jpg o .txt se rechaza.
    """
    tipo = tipo_por_firma(archivo)
    if tipo is None and permitir_txt:
        return _texto_valido(archivo)
    if archivo.size > TAMANO_MAXIMO_FOTO:
        raise forms.ValidationError("La evidencia no puede superar 5 MB.")
    if permitir_txt:
        permitidos = "JPG, PNG, WebP, PDF o TXT"
    else:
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


def es_txt(nombre):
    return str(nombre or "").lower().endswith(".txt")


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
