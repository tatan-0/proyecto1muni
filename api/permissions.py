"""Permisos DRF del SGR.

Reutilizan las reglas de ``gestion.permissions`` para que la web y la API apliquen
exactamente la misma política de roles (ADMINISTRADOR / DELEGADO / FUNCIONARIO).
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from gestion.models import Funcionario, Gestion
from gestion.permissions import usuario_es_admin, usuario_tiene_acceso_sgr


class IsSGRUser(BasePermission):
    """Usuario autenticado con alguno de los roles del SGR."""

    message = "Tu cuenta no tiene un rol autorizado para usar la API del SGR."

    def has_permission(self, request, view):
        return bool(request.user and usuario_tiene_acceso_sgr(request.user))


class AdminWriteOrReadOnly(IsSGRUser):
    """Lectura para cualquier rol del SGR; escritura solo para el administrador."""

    message = "Solo el perfil Administrador puede crear, modificar o eliminar este recurso."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return usuario_es_admin(request.user)


class IsAdmin(IsSGRUser):
    """Recurso exclusivo del administrador."""

    message = "Este recurso es exclusivo del perfil Administrador."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and usuario_es_admin(request.user)


class GestionPermission(IsSGRUser):
    """Reglas de la transacción *Gestión*.

    - Lectura: cualquier rol, limitada por el queryset de la vista.
    - Creación: administrador o usuario con perfil de funcionario activo.
    - Modificación/eliminación: administrador, o el autor mientras la semana siga abierta.
    """

    message = "No tienes permiso para realizar esta operación sobre la gestión."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS or usuario_es_admin(request.user):
            return True
        if request.method == "POST":
            try:
                return bool(request.user.perfil_sgr.activo)
            except Funcionario.DoesNotExist:
                self.message = "Tu cuenta no tiene un perfil de funcionario activo."
                return False
        return True

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS or usuario_es_admin(request.user):
            return True
        if obj.creado_por_id != request.user.pk:
            self.message = "Solo el autor de la gestión puede modificarla o eliminarla."
            return False
        if not Gestion.periodo_semanal_abierto(obj.fecha):
            self.message = "El período semanal de esta gestión ya está cerrado."
            return False
        return True
