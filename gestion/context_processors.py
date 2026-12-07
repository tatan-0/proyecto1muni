from gestion.permissions import (
    es_solo_lectura, puede_registrar_gestiones, puede_verificar, roles_de, usuario_es_admin,
)


def sgr_roles(request):
    from django.utils.functional import SimpleLazyObject

    from gestion.services.alertas import contar_pendientes

    return {
        # Perezoso: solo se calcula si la plantilla lo usa (la campana del menú).
        "sgr_alertas_pendientes": SimpleLazyObject(lambda: contar_pendientes(request.user)),
        "sgr_es_admin": usuario_es_admin(request.user),
        "sgr_roles": roles_de(request.user),
        "sgr_solo_lectura": es_solo_lectura(request.user),
        "sgr_puede_verificar": puede_verificar(request.user),
        "sgr_registra_gestiones": puede_registrar_gestiones(request.user),
    }
