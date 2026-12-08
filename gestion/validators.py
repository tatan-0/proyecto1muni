import re

from django import forms
from django.core.exceptions import ValidationError

TAMANO_MAXIMO_FOTO = 5 * 1024 * 1024
TIPOS_FOTO = ("image/jpeg", "image/png", "image/webp")


def validar_foto(imagen):
    """Misma regla para evidencias de tareas y de gestiones: JPG/PNG/WebP de hasta 5 MB."""
    if imagen.size > TAMANO_MAXIMO_FOTO:
        raise forms.ValidationError("La foto no puede superar 5 MB.")
    if getattr(imagen, "content_type", "") not in TIPOS_FOTO:
        raise forms.ValidationError("Solo se aceptan fotos JPG, PNG o WebP.")
    return imagen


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
