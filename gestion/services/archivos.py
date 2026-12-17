"""Entrega de fotos, PDF y TXT de evidencia solo a quien puede ver el registro (D-080, D-086).

Los archivos ya no se publican en /media/: cada enlace pasa por la vista `archivo_evidencia`, que aplica
las mismas reglas de alcance que las pantallas (perfil y delegación). Funciona igual con disco o con S3.
"""
import mimetypes
from pathlib import PurePosixPath

from django.http import Http404

TIPOS = ("gestion", "tarea", "ajuste", "compromiso")


def archivo_visible(user, tipo, pk):
    """Devuelve el archivo (FieldFile) si el usuario puede ver su registro; si no, Http404."""
    from gestion.models import AjusteDesempeno, Evidencia, EvidenciaCompromiso
    from gestion.permissions import funcionarios_visibles
    from gestion.services.gestiones import gestiones_visibles
    from gestion.services.tubo import compromisos_visibles
    from gestion.views.tareas import tareas_visibles

    if tipo == "gestion":
        obj, campo = gestiones_visibles(user).filter(pk=pk).first(), "foto_evidencia"
    elif tipo == "tarea":
        obj, campo = Evidencia.objects.filter(pk=pk, tarea__in=tareas_visibles(user)).first(), "imagen"
    elif tipo == "ajuste":
        obj, campo = AjusteDesempeno.objects.filter(pk=pk, funcionario__in=funcionarios_visibles(user)).first(), "adjunto"
    elif tipo == "compromiso":
        obj = EvidenciaCompromiso.objects.filter(pk=pk, compromiso__in=compromisos_visibles(user)).first()
        campo = "archivo"
    else:
        raise Http404
    archivo = getattr(obj, campo, None) if obj else None
    if not archivo:
        raise Http404
    return archivo


def tipo_de_contenido(nombre):
    """Tipo MIME según la extensión con que se guardó (la extensión ya refleja el contenido real, D-074)."""
    return mimetypes.guess_type(nombre)[0] or "application/octet-stream"


def nombre_descarga(nombre):
    return PurePosixPath(nombre).name
