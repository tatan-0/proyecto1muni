"""Comentarios sobre gestiones y compromisos (RF-038). Solo quien ve el objeto y no es solo lectura."""
from django.core.exceptions import PermissionDenied, ValidationError

from gestion.models import Comentario, Compromiso, Gestion
from gestion.permissions import es_solo_lectura
from gestion.services.auditoria import auditar
from gestion.services.gestiones import gestiones_visibles
from gestion.services.tubo import compromisos_visibles

LARGO_MAXIMO = 1000


def puede_comentar(user, objeto):
    if not user.is_authenticated or es_solo_lectura(user):
        return False
    if isinstance(objeto, Gestion):
        return gestiones_visibles(user).filter(pk=objeto.pk).exists()
    if isinstance(objeto, Compromiso):
        return compromisos_visibles(user).filter(pk=objeto.pk).exists()
    return False


def comentar(objeto, usuario, texto, request=None):
    texto = (texto or "").strip()
    if not texto:
        raise ValidationError("Escribe el comentario antes de enviarlo.")
    if len(texto) > LARGO_MAXIMO:
        raise ValidationError(f"El comentario no puede superar {LARGO_MAXIMO} caracteres.")
    if not puede_comentar(usuario, objeto):
        raise PermissionDenied("No puedes comentar este registro.")
    destino = {"gestion": objeto} if isinstance(objeto, Gestion) else {"compromiso": objeto}
    comentario = Comentario.objects.create(autor=usuario, texto=texto, **destino)
    auditar(usuario, "comentar", objeto, detalle=texto[:200], request=request)
    return comentario
