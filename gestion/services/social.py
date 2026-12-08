"""Atención social: casos y hasta 3 gestiones por caso (RF-015, RN-012, HU-03, CA-04).

Regla de conteo (D-036): el caso por sí mismo no suma avance. Suma cada gestión del caso
que el gestor vincula a un ítem de su cargo: se crea una sola `Gestion` (relación 1:1) que
pasa por la bandeja de validación como cualquier otra. Así un caso con 3 gestiones aporta
como máximo 3 registros y nunca se cuenta dos veces.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from gestion.models import CasoSocial, Funcionario, Gestion, GestionCaso
from gestion.permissions import (
    delegacion_id_de_usuario,
    es_solo_lectura,
    funcionarios_visibles,
    roles_de,
)
from gestion.services.auditoria import auditar, instantanea
from gestion.services.gestiones import registrar as registrar_gestion
from gestion.services.periodos import exigir_fecha_editable

CAMPOS_CASO = (
    "funcionario", "fecha_ingreso", "tipo", "subatencion", "usuario_nombre",
    "requiere_visita", "ingreso_a_tubo",
)  # El identificador y el teléfono no se copian a la auditoría (privacidad).
CAMPOS_GESTION_CASO = ("caso", "tipo", "unidad", "fecha_programada_visita", "fecha_realizada", "gestion")


def _funcionario_de(user):
    try:
        return user.perfil_sgr
    except Funcionario.DoesNotExist:
        return None


def casos_visibles(user):
    return CasoSocial.objects.select_related(
        "funcionario__delegacion", "funcionario__usuario", "tipo", "subatencion"
    ).filter(funcionario__in=funcionarios_visibles(user))


def puede_crear(user):
    """Registra casos un funcionario con ficha SGR, o delegado/coordinador/admin en su ámbito."""
    if not user.is_authenticated or es_solo_lectura(user):
        return False
    return _funcionario_de(user) is not None or bool(roles_de(user) & {"admin", "coordinador", "delegado"})


def puede_editar(user, caso):
    """El gestor del caso, el delegado de su delegación o el administrador."""
    if not user.is_authenticated or es_solo_lectura(user):
        return False
    roles = roles_de(user)
    if "admin" in roles or caso.funcionario.usuario_id == user.pk:
        return True
    return "delegado" in roles and delegacion_id_de_usuario(user) == caso.funcionario.delegacion_id


def puede_ver_identificador(user, caso):
    """RF-015 / privacidad: solo gestor social, delegado de la delegación y administrador."""
    roles = roles_de(user)
    if "admin" in roles or caso.funcionario.usuario_id == user.pk:
        return True
    return "delegado" in roles and delegacion_id_de_usuario(user) == caso.funcionario.delegacion_id


def identificador_para(user, caso):
    if not caso.identificador_usuario:
        return ""
    return caso.identificador_usuario if puede_ver_identificador(user, caso) else caso.identificador_enmascarado


def funcionarios_asignables(user):
    """Gestores a los que se puede asignar un caso."""
    if bool(roles_de(user) & {"admin", "coordinador", "delegado"}):
        return funcionarios_visibles(user).filter(activo=True)
    return funcionarios_visibles(user).filter(usuario_id=user.pk, activo=True)


@transaction.atomic
def crear_caso(caso, usuario, request=None):
    if not puede_crear(usuario):
        raise PermissionDenied("No puedes registrar casos sociales.")
    if not funcionarios_asignables(usuario).filter(pk=caso.funcionario_id).exists():
        raise PermissionDenied("No puedes registrar casos para ese funcionario.")
    exigir_fecha_editable(caso.fecha_ingreso)
    caso.creado_por = usuario
    caso.full_clean(exclude=["creado_por"])
    caso.save()
    auditar(usuario, "crear", caso, despues=instantanea(caso, CAMPOS_CASO), request=request)
    return caso


@transaction.atomic
def actualizar_caso(caso, usuario, request=None):
    actual = CasoSocial.objects.select_for_update().get(pk=caso.pk)
    if not puede_editar(usuario, actual):
        raise PermissionDenied("No puedes editar este caso.")
    exigir_fecha_editable(actual.fecha_ingreso)
    exigir_fecha_editable(caso.fecha_ingreso)
    antes = instantanea(actual, CAMPOS_CASO)
    caso.full_clean(exclude=["creado_por"])
    caso.save()
    auditar(usuario, "editar", caso, antes=antes, despues=instantanea(caso, CAMPOS_CASO), request=request)
    return caso


def _generar_gestion(gestion_caso, indicador, usuario, request=None):
    """Crea la `Gestion` contabilizable (PENDIENTE de validación) de una gestión del caso."""
    caso = gestion_caso.caso
    if indicador.cargo_id != caso.funcionario.cargo_id:
        raise ValidationError("El ítem elegido no pertenece al cargo del gestor del caso.")
    if not gestion_caso.fecha_realizada:
        raise ValidationError("Solo una gestión realizada puede sumar avance: indica la fecha realizada.")
    exigir_fecha_editable(gestion_caso.fecha_realizada)
    detalle = f"Caso social N° {caso.pk} · {caso.tipo}"
    if caso.subatencion_id:
        detalle += f" · {caso.subatencion.nombre}"
    if gestion_caso.resultado:
        detalle += f". Resultado: {gestion_caso.resultado}"
    gestion = Gestion(
        funcionario=caso.funcionario,
        indicador=indicador,
        fecha=gestion_caso.fecha_realizada,
        titulo=f"{gestion_caso.get_tipo_display()} (caso {caso.pk}, gestión {gestion_caso.orden})"[:180],
        descripcion=detalle,
        usuario_nombre=caso.usuario_nombre,
        usuario_telefono=caso.usuario_telefono,
    )
    registrar_gestion(gestion, usuario, request=request)
    gestion_caso.gestion = gestion
    return gestion


@transaction.atomic
def agregar_gestion(caso, gestion_caso, usuario, indicador=None, request=None):
    """RN-012: máximo 3 gestiones por caso, numeradas 1..3."""
    caso = CasoSocial.objects.select_for_update().select_related("funcionario").get(pk=caso.pk)
    if not puede_editar(usuario, caso):
        raise PermissionDenied("No puedes registrar gestiones en este caso.")
    usadas = caso.gestiones_caso.count()
    if usadas >= GestionCaso.MAXIMO_POR_CASO:
        raise ValidationError(f"Un caso admite como máximo {GestionCaso.MAXIMO_POR_CASO} gestiones.")
    for fecha in (gestion_caso.fecha_programada_visita, gestion_caso.fecha_realizada):
        if fecha:
            exigir_fecha_editable(fecha)
    gestion_caso.caso = caso
    gestion_caso.orden = usadas + 1
    if indicador is not None:
        _generar_gestion(gestion_caso, indicador, usuario, request=request)
    gestion_caso.full_clean()
    gestion_caso.save()
    auditar(usuario, "crear", gestion_caso, despues=instantanea(gestion_caso, CAMPOS_GESTION_CASO), request=request)
    return gestion_caso


@transaction.atomic
def actualizar_gestion(gestion_caso, usuario, indicador=None, request=None):
    """Registra la realización de una visita programada o corrige datos.

    Si ya generó una `Gestion` aprobada, queda bloqueada (los registros aprobados son inmutables).
    """
    actual = GestionCaso.objects.select_for_update().select_related("caso__funcionario", "gestion").get(
        pk=gestion_caso.pk
    )
    if not puede_editar(usuario, actual.caso):
        raise PermissionDenied("No puedes editar esta gestión del caso.")
    if actual.gestion_id and actual.gestion.aprobada:
        raise ValidationError("La gestión asociada ya fue aprobada: no se puede modificar.")
    for fecha in (gestion_caso.fecha_programada_visita, gestion_caso.fecha_realizada):
        if fecha:
            exigir_fecha_editable(fecha)
    antes = instantanea(actual, CAMPOS_GESTION_CASO)
    if actual.gestion_id:
        gestion = actual.gestion
        if gestion_caso.fecha_realizada:
            gestion.fecha = gestion_caso.fecha_realizada
        if indicador is not None and indicador.cargo_id == actual.caso.funcionario.cargo_id:
            gestion.indicador = indicador
        gestion.estado_validacion = Gestion.EstadoValidacion.PENDIENTE
        gestion.version += 1
        gestion.save()
    elif indicador is not None:
        _generar_gestion(gestion_caso, indicador, usuario, request=request)
    gestion_caso.full_clean()
    gestion_caso.save()
    auditar(usuario, "editar", gestion_caso, antes=antes,
            despues=instantanea(gestion_caso, CAMPOS_GESTION_CASO), request=request)
    return gestion_caso
