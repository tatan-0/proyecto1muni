from django.shortcuts import redirect
from django.urls import reverse


class CambioClaveObligatorioMiddleware:
    """Si la cuenta tiene una contraseña temporal, solo puede cambiarla o cerrar sesión."""

    RUTAS_LIBRES = ("/cuenta/cambiar-clave/", "/logout/", "/static/", "/media/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and not request.path.startswith(self.RUTAS_LIBRES)
        ):
            perfil = getattr(user, "perfil_sector", None)
            if perfil is not None and perfil.debe_cambiar_clave:
                return redirect(reverse("cambiar_clave"))
        return self.get_response(request)

class AuditarAccesoDenegadoMiddleware:
    """Cada respuesta 403 queda en la auditoría como `acceso_denegado` (D-075).

    Se registra la ruta sin el query string (puede traer datos personales), el método y la IP.
    Cubre los PermissionDenied de las vistas y las respuestas 403 directas, incluida la falla de CSRF.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code == 403 and not request.path.startswith(("/static/", "/media/")):
            try:
                from gestion.services.auditoria import auditar

                auditar(
                    getattr(request, "user", None), "acceso_denegado", entidad="ruta",
                    entidad_id=((request.resolver_match and request.resolver_match.url_name) or "")[:40],
                    detalle=f"{request.method} {request.path[:300]}", request=request,
                )
            except Exception:  # la auditoría nunca debe romper la respuesta
                import logging

                logging.getLogger(__name__).exception("No se pudo auditar un acceso denegado")
        return response
