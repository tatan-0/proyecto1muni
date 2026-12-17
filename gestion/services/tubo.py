"""Agenda colectiva / tubo de trabajo (RF-016 a RF-021, HU-02, HU-12 a HU-15)."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from gestion.models import Compromiso, CompromisoHistorial, Funcionario
from gestion.permissions import delegacion_id_de_usuario, es_solo_lectura, roles_de
from gestion.services.auditoria import auditar, instantanea
from gestion.services.periodos import exigir_periodo_abierto, parametro, periodo_para_fecha

E = Compromiso.Estado
CAMPOS_AUDITADOS = (
    "numero", "fecha_solicitud", "actividad_solicitud_problema", "origen", "solicitante",
    "telefono_solicitante", "solicitante_correo", "territorio", "delegacion", "responsable", "fecha_compromiso", "area_apoyo",
    "observaciones_avance", "estado", "organizacion", "periodo", "version", "aprobacion", "motivo_rechazo",
)
A = Compromiso.Aprobacion
MAX_MOTIVO = 500


def _foto(c):
    return instantanea(c, CAMPOS_AUDITADOS)


# --- Ámbito y permisos --------------------------------------------------------------
def es_global(user):
    return bool(roles_de(user) & {"admin", "coordinador"})


def compromisos_visibles(user):
    """Toda la delegación ve su tubo; administración y coordinación ven todos."""
    qs = Compromiso.objects.select_related("responsable", "delegacion", "area_apoyo", "periodo")
    if not user.is_authenticated:
        return qs.none()
    if es_global(user):
        return qs
    delegacion_id = delegacion_id_de_usuario(user)
    return qs.filter(delegacion_id=delegacion_id) if delegacion_id else qs.none()


def es_supervisor_de(user, compromiso):
    """Delegado de esa delegación, coordinador o administrador."""
    if es_global(user):
        return True
    return "delegado" in roles_de(user) and delegacion_id_de_usuario(user) == compromiso.delegacion_id


def delegacion_que_aprueba(user):
    """Delegación cuyos compromisos aprueba esta cuenta (D-091), o None. Vale para todos los delegados."""
    if not getattr(user, "is_authenticated", False) or es_solo_lectura(user) or "delegado" not in roles_de(user):
        return None
    return delegacion_id_de_usuario(user)


def es_delegado_de(user, compromiso):
    """Solo el delegado de esa delegación (sin coordinación ni administración): D-091."""
    delegacion_id = delegacion_que_aprueba(user)
    return delegacion_id is not None and delegacion_id == compromiso.delegacion_id


def puede_aprobar(user, compromiso):
    return compromiso.aprobacion == A.POR_APROBAR and es_delegado_de(user, compromiso)


def puede_editar(user, compromiso):
    if es_solo_lectura(user) or compromiso.aprobacion == A.RECHAZADO:
        return False  # un compromiso rechazado no se trabaja (D-091)
    if es_supervisor_de(user, compromiso):
        return True
    return compromiso.responsable.usuario_id == user.pk


def puede_crear(user):
    return not es_solo_lectura(user) and (es_global(user) or delegacion_id_de_usuario(user) is not None)


# --- Plazos ---------------------------------------------------------------------------
def situacion(compromiso, hoy=None, dias_alerta=None):
    """rechazado · vencido · por_vencer · fuera_de_plazo · a_tiempo (realizado) · en_plazo."""
    if compromiso.aprobacion == A.RECHAZADO:
        return "rechazado"  # no se trabaja: no vence ni se atrasa (D-091)
    hoy = hoy or timezone.localdate()
    if dias_alerta is None:
        dias_alerta = parametro("dias_alerta_vencimiento", fecha=hoy)
    if compromiso.realizado:
        if compromiso.fecha_realizado and compromiso.fecha_realizado > compromiso.fecha_compromiso:
            return "fuera_de_plazo"
        return "a_tiempo"
    if compromiso.fecha_compromiso < hoy:
        return "vencido"
    if (compromiso.fecha_compromiso - hoy).days < dias_alerta:
        return "por_vencer"
    return "en_plazo"


ETIQUETAS_SITUACION = {
    "vencido": "Vencido",
    "por_vencer": "Próximo a vencer",
    "fuera_de_plazo": "Realizado fuera de plazo",
    "a_tiempo": "Realizado a tiempo",
    "en_plazo": "En plazo",
    "rechazado": "Rechazado por el delegado",
}


def delegados_de(compromiso):
    """Cuentas que pueden aprobarlo: delegados activos de su delegación (para avisarles, D-091)."""
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(is_active=True, groups__name="DELEGADO").filter(
        Q(perfil_sgr__delegacion_id=compromiso.delegacion_id) | Q(perfil_sector__sector_id=compromiso.delegacion_id)
    ).distinct()


# --- Operaciones ---------------------------------------------------------------------
def _exigir_abierto(compromiso):
    exigir_periodo_abierto(compromiso.periodo)


def _exigir_no_rechazado(compromiso):
    if compromiso.aprobacion == A.RECHAZADO:
        raise ValidationError("Este compromiso fue rechazado por el delegado: no admite cambios.")


@transaction.atomic
def crear(compromiso, usuario, gestion=None, request=None, observacion=None):
    if not puede_crear(usuario):
        raise PermissionDenied("No puedes ingresar compromisos.")
    compromiso.periodo = periodo_para_fecha(compromiso.fecha_solicitud)
    _exigir_abierto(compromiso)
    compromiso.creado_por = usuario
    compromiso.estado = E.INGRESADO
    compromiso.full_clean(exclude=["numero", "creado_por"])
    # Entra "Por aprobar" (D-091), salvo que lo ingrese el propio delegado de esa delegación.
    if es_delegado_de(usuario, compromiso):
        compromiso.aprobacion, compromiso.aprobacion_por, compromiso.aprobacion_en = A.APROBADO, usuario, timezone.now()
    else:
        compromiso.aprobacion = A.POR_APROBAR
    compromiso.save()
    if compromiso.aprobacion == A.POR_APROBAR:
        from gestion.services.alertas import olvidar_conteo

        for delegado in delegados_de(compromiso):
            transaction.on_commit(lambda d=delegado: olvidar_conteo(d))  # su campana se actualiza al tiro
    CompromisoHistorial.objects.create(
        compromiso=compromiso, estado_anterior="", estado_nuevo=E.INGRESADO, autor=usuario,
        observacion=observacion
        or "Ingreso al tubo" + (f" desde la gestión {gestion.codigo_evidencia}" if gestion else ""),
    )
    if gestion is not None:
        type(gestion).objects.filter(pk=gestion.pk).update(compromiso=compromiso)
    auditar(usuario, "crear", compromiso, despues=_foto(compromiso), request=request)
    return compromiso


@transaction.atomic
def actualizar(form, version_enviada, usuario, request=None):
    actual = Compromiso.objects.select_for_update().get(pk=form.instance.pk)
    _exigir_no_rechazado(actual)
    if not puede_editar(usuario, actual):
        raise PermissionDenied("No puedes editar este compromiso.")
    if actual.version != version_enviada:
        raise ValidationError(
            "Otra persona modificó este compromiso mientras lo editabas. Revisa los datos actuales."
        )
    _exigir_abierto(actual)
    antes = _foto(actual)
    compromiso = form.save(commit=False)
    compromiso.estado = actual.estado
    compromiso.responsable_id = actual.responsable_id
    compromiso.version = actual.version + 1
    compromiso.save()
    auditar(usuario, "editar", compromiso, antes=antes, despues=_foto(compromiso), request=request)
    return compromiso


@transaction.atomic
def cambiar_estado(compromiso_id, nuevo, usuario, observacion="", version_enviada=None, hoy=None, request=None):
    """Transiciones controladas; salir de REALIZADO exige DELEGADO o superior."""
    if nuevo not in E.values:
        raise ValidationError("Estado no válido.")
    compromiso = Compromiso.objects.select_for_update().select_related("responsable").get(pk=compromiso_id)
    _exigir_no_rechazado(compromiso)
    if compromiso.aprobacion == A.POR_APROBAR:
        raise ValidationError("Este compromiso espera la aprobación del delegado: aún no cambia de estado.")
    if not puede_editar(usuario, compromiso):
        raise PermissionDenied("No puedes cambiar el estado de este compromiso.")
    if version_enviada is not None and compromiso.version != version_enviada:
        raise ValidationError("El compromiso cambió desde que lo abriste. Revísalo de nuevo.")
    _exigir_abierto(compromiso)
    if nuevo == compromiso.estado:
        raise ValidationError("El compromiso ya está en ese estado.")
    if compromiso.realizado and not es_supervisor_de(usuario, compromiso):
        raise PermissionDenied("Solo el delegado o un rol superior puede reabrir un compromiso realizado.")
    antes = _foto(compromiso)
    anterior = compromiso.estado
    compromiso.estado = nuevo
    compromiso.fecha_realizado = (hoy or timezone.localdate()) if nuevo == E.REALIZADO else None
    if observacion.strip():
        compromiso.observaciones_avance = observacion.strip()
    compromiso.version += 1
    compromiso.save()
    CompromisoHistorial.objects.create(
        compromiso=compromiso, estado_anterior=anterior, estado_nuevo=nuevo, autor=usuario,
        observacion=observacion.strip(),
    )
    auditar(usuario, "cambiar_estado", compromiso, antes=antes, despues=_foto(compromiso), request=request)
    return compromiso


@transaction.atomic
def reasignar(compromiso_id, nuevo_responsable_id, usuario, motivo="", request=None):
    """HU-15: el delegado cambia el responsable; queda en el historial."""
    compromiso = Compromiso.objects.select_for_update().select_related("responsable").get(pk=compromiso_id)
    if not es_supervisor_de(usuario, compromiso):
        raise PermissionDenied("Solo el delegado o un rol superior puede reasignar.")
    _exigir_no_rechazado(compromiso)
    _exigir_abierto(compromiso)
    nuevo = Funcionario.objects.filter(
        pk=nuevo_responsable_id, delegacion_id=compromiso.delegacion_id, activo=True
    ).first()
    if nuevo is None:
        raise ValidationError("El nuevo responsable debe ser un funcionario activo de la delegación.")
    if nuevo.pk == compromiso.responsable_id:
        raise ValidationError("Ese funcionario ya es el responsable.")
    antes = _foto(compromiso)
    anterior = compromiso.responsable
    compromiso.responsable = nuevo
    compromiso.version += 1
    compromiso.save()
    CompromisoHistorial.objects.create(
        compromiso=compromiso, estado_anterior=compromiso.estado, estado_nuevo=compromiso.estado,
        autor=usuario, observacion=f"Reasignado de {anterior.nombre} a {nuevo.nombre}. {motivo}".strip(),
    )
    auditar(usuario, "reasignar", compromiso, antes=antes, despues=_foto(compromiso), detalle=motivo, request=request)
    return compromiso


@transaction.atomic
def decidir_aprobacion(compromiso_id, usuario, aprobar, motivo="", version_enviada=None, request=None):
    """D-091: el delegado de la delegación aprueba (pasa a Pendiente) o rechaza (con motivo) un compromiso nuevo."""
    compromiso = Compromiso.objects.select_for_update().get(pk=compromiso_id)
    if not es_delegado_de(usuario, compromiso):
        raise PermissionDenied("Solo el delegado de la delegación puede aprobar o rechazar este compromiso.")
    if compromiso.aprobacion != A.POR_APROBAR:
        raise ValidationError(f"Este compromiso ya fue {compromiso.get_aprobacion_display().lower()}.")
    if version_enviada is not None and compromiso.version != version_enviada:
        raise ValidationError("El compromiso cambió desde que lo abriste. Revísalo de nuevo.")
    _exigir_abierto(compromiso)
    motivo = (motivo or "").strip()
    if not aprobar and not motivo:
        raise ValidationError("Escribe el motivo del rechazo: lo verá el responsable.")
    if len(motivo) > MAX_MOTIVO:
        raise ValidationError(f"El motivo puede tener hasta {MAX_MOTIVO} caracteres.")
    antes = _foto(compromiso)
    anterior = compromiso.estado
    compromiso.aprobacion = A.APROBADO if aprobar else A.RECHAZADO
    compromiso.aprobacion_por, compromiso.aprobacion_en = usuario, timezone.now()
    if aprobar:
        compromiso.estado = E.PENDIENTE
        observacion = "Aprobado por el delegado." + (f" {motivo}" if motivo else "")
    else:
        compromiso.motivo_rechazo = motivo
        observacion = f"Rechazado por el delegado: {motivo}"
    compromiso.version += 1
    compromiso.save()
    CompromisoHistorial.objects.create(
        compromiso=compromiso, estado_anterior=anterior, estado_nuevo=compromiso.estado, autor=usuario,
        observacion=observacion,
    )
    from gestion.services.alertas import olvidar_conteo

    transaction.on_commit(lambda: olvidar_conteo(usuario))
    auditar(usuario, "aprobar" if aprobar else "rechazar", compromiso, antes=antes, despues=_foto(compromiso),
            detalle=motivo, request=request)
    return compromiso


# --- Resumen colectivo (RF-021) y medición (RF-020) -----------------------------------
def _conteos(qs):
    return qs.aggregate(
        total=Count("pk"),
        ingresados=Count("pk", filter=Q(estado=E.INGRESADO)),
        pendientes=Count("pk", filter=Q(estado=E.PENDIENTE)),
        en_proceso=Count("pk", filter=Q(estado=E.EN_PROCESO)),
        realizados=Count("pk", filter=Q(estado=E.REALIZADO)),
    )


def porcentaje(realizados, total):
    if not total:
        return Decimal("0.00")
    return (Decimal(realizados) * 100 / Decimal(total)).quantize(Decimal("0.01"))


def resumen_colectivo(qs):
    """Por colaborador y total; se calcula sobre el mismo queryset filtrado (CA-06).

    Los rechazados por el delegado no cuentan (D-091).
    """
    qs = qs.exclude(aprobacion=A.RECHAZADO)
    # Una consulta agrupada por responsable (antes: una por colaborador).
    por_responsable = {
        fila.pop("responsable_id"): fila
        for fila in qs.order_by().values("responsable_id").annotate(
            total=Count("pk"),
            ingresados=Count("pk", filter=Q(estado=E.INGRESADO)),
            pendientes=Count("pk", filter=Q(estado=E.PENDIENTE)),
            en_proceso=Count("pk", filter=Q(estado=E.EN_PROCESO)),
            realizados=Count("pk", filter=Q(estado=E.REALIZADO)),
        )
    }
    filas = []
    for responsable in Funcionario.objects.filter(pk__in=por_responsable).order_by("nombre"):
        conteo = por_responsable[responsable.pk]
        conteo["responsable"] = responsable
        conteo["pct_realizado"] = porcentaje(conteo["realizados"], conteo["total"])
        filas.append(conteo)
    total = _conteos(qs)
    total["pct_realizado"] = porcentaje(total["realizados"], total["total"])
    return filas, total


def porcentaje_tubo(funcionario, periodo):
    """% de compromisos REALIZADOS del funcionario en el período."""
    conteo = _conteos(Compromiso.objects.vigentes().filter(responsable=funcionario, periodo=periodo))
    return porcentaje(conteo["realizados"], conteo["total"])
