from django.contrib.auth.decorators import login_required
from django.http import FileResponse
from django.views.decorators.http import require_GET

from gestion.services import archivos as servicio

EN_LINEA = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


@login_required
@require_GET
def archivo_evidencia(request, tipo, pk):
    """Entrega la foto o el PDF de una gestión, una tarea o un ajuste, solo si el registro es visible (D-080)."""
    archivo = servicio.archivo_visible(request.user, tipo, pk)
    tipo_mime = servicio.tipo_de_contenido(archivo.name)
    respuesta = FileResponse(
        archivo.open("rb"), content_type=tipo_mime, as_attachment=tipo_mime not in EN_LINEA,
        filename=servicio.nombre_descarga(archivo.name),
    )
    respuesta["Cache-Control"] = "private, max-age=300"
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta
