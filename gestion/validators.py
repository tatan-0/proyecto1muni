from django import forms

TAMANO_MAXIMO_FOTO = 5 * 1024 * 1024
TIPOS_FOTO = ("image/jpeg", "image/png", "image/webp")


def validar_foto(imagen):
    """Misma regla para evidencias de tareas y de gestiones: JPG/PNG/WebP de hasta 5 MB."""
    if imagen.size > TAMANO_MAXIMO_FOTO:
        raise forms.ValidationError("La foto no puede superar 5 MB.")
    if getattr(imagen, "content_type", "") not in TIPOS_FOTO:
        raise forms.ValidationError("Solo se aceptan fotos JPG, PNG o WebP.")
    return imagen
