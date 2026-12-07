from gestion.permissions import (
    es_solo_lectura, puede_registrar_gestiones, puede_verificar, roles_de, usuario_es_admin,
)


def sgr_roles(request):
    from django.utils.functional import SimpleLazyObject

    from gestion.services.alertas import contar_pendientes

    return {
        # Perezoso: solo se calcula si la plantilla lo usa (la campana del menú).
        "sgr_alertas_pendientes": SimpleLazyObject(lambda: contar_pendientes(request.user)),
        "sgr_mensajeria": SimpleLazyObject(lambda: _usa_mensajeria(request.user)),
        "sgr_mensajes_no_leidos": SimpleLazyObject(lambda: _mensajes_no_leidos(request.user)),
        "sgr_crea_actividades": SimpleLazyObject(lambda: _crea_actividades(request.user)),
        "sgr_es_admin": usuario_es_admin(request.user),
        "sgr_roles": roles_de(request.user),
        "sgr_solo_lectura": es_solo_lectura(request.user),
        "sgr_puede_verificar": puede_verificar(request.user),
        "sgr_registra_gestiones": puede_registrar_gestiones(request.user),
    }


def _usa_mensajeria(user):
    from gestion.models import Funcionario
    from gestion.services.mensajeria import puede_enviar

    if not user.is_authenticated:
        return False
    return puede_enviar(user) or Funcionario.objects.filter(usuario=user, activo=True).exists()


def _mensajes_no_leidos(user):
    from gestion.models import LecturaMensaje

    if not user.is_authenticated:
        return 0
    return LecturaMensaje.objects.filter(funcionario__usuario=user, leido_en__isnull=True).count()


def _crea_actividades(user):
    from gestion.services.actividades import puede_crear_en_tubo, puede_crear_tarea

    return user.is_authenticated and (puede_crear_tarea(user) or puede_crear_en_tubo(user))
