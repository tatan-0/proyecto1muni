from django.contrib.auth.decorators import login_required
from django.http import FileResponse
from django.views.decorators.http import require_GET

from gestion.services import archivos as servicio

EN_LINEA = {"image/jpeg", "image/png", "image/webp", "application/pdf", "text/plain"}


@login_required
@require_GET
def archivo_evidencia(request, tipo, pk):
    """Entrega la foto, el PDF o el TXT de un registro, solo si el registro es visible (D-080, D-086)."""
    return responder_archivo(servicio.archivo_visible(request.user, tipo, pk))


def responder_archivo(archivo):
    """Respuesta con las cabeceras seguras de D-080/D-086. También la usa la app móvil (api/movil.py)."""
    tipo_mime = servicio.tipo_de_contenido(archivo.name)
    # Los TXT se guardan siempre en UTF-8 (D-086): se declara para que tildes y ñ se vean bien.
    cabecera_tipo = f"{tipo_mime}; charset=utf-8" if tipo_mime == "text/plain" else tipo_mime
    respuesta = FileResponse(
        archivo.open("rb"), content_type=cabecera_tipo, as_attachment=tipo_mime not in EN_LINEA,
        filename=servicio.nombre_descarga(archivo.name),
    )
    respuesta["Cache-Control"] = "private, max-age=300"
    respuesta["X-Content-Type-Options"] = "nosniff"
    # Aunque un archivo traiga HTML o JavaScript, el navegador lo abre aislado y sin ejecutar nada (D-086).
    respuesta["Content-Security-Policy"] = "sandbox"
    return respuesta
