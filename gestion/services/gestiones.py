"""Registro, corrección y validación de gestiones (RF-009 a RF-014, RN-009, RN-010)."""
import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from gestion.models import Funcionario, Gestion, Tarea
from gestion.permissions import funcionarios_visibles, puede_verificar
from gestion.services.auditoria import auditar, instantanea
from gestion.services.periodos import exigir_fecha_editable

logger = logging.getLogger(__name__)

CAMPOS_AUDITADOS = (
    "funcionario", "indicador", "organizacion", "tipo", "accion", "fecha", "titulo", "descripcion",
    "usuario_nombre", "usuario_telefono", "usuario_es_delegado", "foto_evidencia",
    "estado_validacion", "observacion_validacion", "ingreso_a_tubo", "version",
)

ACCIONES_VALIDACION = {
    "aprobar": Gestion.EstadoValidacion.APROBADA,
    "rechazar": Gestion.EstadoValidacion.RECHAZADA,
    "correccion": Gestion.EstadoValidacion.CORRECCION,
}


def _foto(gestion):
    return instantanea(gestion, CAMPOS_AUDITADOS)


def gestiones_visibles(user):
    return Gestion.objects.filter(funcionario__in=funcionarios_visibles(user)).select_related(
        "funcionario__cargo", "funcionario__delegacion", "indicador", "organizacion", "validada_por",
    )


def bandeja_validacion(user):
    """Gestiones que el usuario puede validar: su ámbito, nunca las propias."""
    if not puede_verificar(user):
        return Gestion.objects.none()
    return gestiones_visibles(user).exclude(funcionario__usuario=user)


@transaction.atomic
def registrar(gestion, usuario, request=None):
    gestion.creado_por = usuario
    gestion.estado_validacion = Gestion.EstadoValidacion.PENDIENTE
    gestion.save()
    auditar(usuario, "crear", gestion, despues=_foto(gestion), request=request)
    return gestion


@transaction.atomic
def corregir(form, version_enviada, usuario, request=None):
    """Guarda la edición del funcionario si nadie la cambió antes (RNF-003 / CA-08)."""
    actual = Gestion.objects.select_for_update().get(pk=form.instance.pk)
    if actual.version != version_enviada:
        raise ValidationError(
            "Otra persona modificó esta gestión mientras la editabas. Revisa los datos actuales "
            "y vuelve a aplicar tus cambios."
        )
    if not actual.editable:
        raise ValidationError("Esta gestión ya fue aprobada y no se puede modificar.")
    antes = _foto(actual)
    gestion = form.save(commit=False)
    gestion.version = actual.version + 1
    gestion.estado_validacion = Gestion.EstadoValidacion.PENDIENTE
    gestion.save()
    auditar(usuario, "editar", gestion, antes=antes, despues=_foto(gestion), request=request)
    return gestion


@transaction.atomic
def validar(gestion_id, usuario, accion, observacion="", version_enviada=None, request=None):
    """Aprueba, rechaza o pide corrección. Observación obligatoria salvo al aprobar."""
    if accion not in ACCIONES_VALIDACION:
        raise ValidationError("Acción de validación no válida.")
    observacion = (observacion or "").strip()
    if accion != "aprobar" and not observacion:
        raise ValidationError("Explica al funcionario el motivo del rechazo o qué debe corregir.")
    if not bandeja_validacion(usuario).filter(pk=gestion_id).exists():
        raise PermissionDenied("No puedes validar esta gestión.")
    gestion = Gestion.objects.select_for_update().get(pk=gestion_id)
    if version_enviada is not None and gestion.version != version_enviada:
        raise ValidationError("La gestión cambió desde que la abriste. Revísala de nuevo antes de validar.")
    if gestion.aprobada:
        raise ValidationError("La gestión ya está aprobada.")
    exigir_fecha_editable(gestion.fecha)
    antes = _foto(gestion)
    gestion.estado_validacion = ACCIONES_VALIDACION[accion]
    gestion.validada_por = usuario
    gestion.validada_en = timezone.now()
    if observacion:
        gestion.observacion_validacion = observacion
    gestion.version += 1
    gestion.save()
    auditar(usuario, "validar", gestion, antes=antes, despues=_foto(gestion), detalle=accion, request=request)
    return gestion


def gestion_desde_tarea(tarea, usuario):
    """Una tarea aprobada con indicador genera una sola gestión APROBADA (sin doble conteo)."""
    if not tarea.indicador_id or not tarea.profesional_id:
        return None
    existente = Gestion.objects.filter(tarea=tarea).first()
    if existente:
        return existente
    try:
        funcionario = tarea.profesional.perfil_sgr
    except Funcionario.DoesNotExist:
        # Único caso esperado: el usuario no tiene perfil SGR (RelatedObjectDoesNotExist
        # hereda de Funcionario.DoesNotExist). Cualquier otro error se propaga (OBS-A10).
        logger.warning(
            "Tarea aprobada sin gestión: el profesional no tiene perfil SGR (tarea=%s, usuario=%s).",
            tarea.pk, tarea.profesional_id,
        )
        return None
    hoy = timezone.localdate()
    gestion = Gestion(
        funcionario=funcionario, indicador=tarea.indicador, tipo=Gestion.Tipo.ACTIVIDAD,
        accion=Gestion.Accion.REALIZACION, fecha=hoy, titulo=tarea.titulo[:180],
        descripcion=tarea.descripcion, creado_por=tarea.profesional, tarea=tarea,
        # El "usuario" de la gestión es quien pidió la actividad, no el responsable de cumplirla.
        usuario_nombre=tarea.solicitante_nombre[:160], usuario_telefono=tarea.solicitante_telefono,
        usuario_es_delegado=tarea.solicitante_es_delegado,
        estado_validacion=Gestion.EstadoValidacion.APROBADA, validada_por=usuario,
        validada_en=timezone.now(), observacion_validacion="Generada al aprobar la tarea.",
    )
    evidencia = tarea.evidencias.order_by("-subida_en").first()
    if evidencia:
        gestion.foto_evidencia.name = evidencia.imagen.name
    gestion.save()
    auditar(usuario, "crear", gestion, despues=_foto(gestion), detalle=f"Desde tarea {tarea.pk}")
    return gestion


@transaction.atomic
def revisar_tarea(tarea, usuario, accion, observaciones=""):
    """Revisión de tarea; al aprobar crea su gestión vinculada. Devuelve el mensaje para el usuario."""
    if accion not in ("aprobar", "rechazar", "antecedentes"):
        raise ValidationError("Acción no válida.")
    if accion != "aprobar" and not observaciones:
        raise ValidationError("Explica al profesional qué debe corregir o qué antecedentes faltan.")
    if accion == "aprobar":
        if tarea.indicador_id:
            exigir_fecha_editable(timezone.localdate())
        tarea.estado = Tarea.Estado.APROBADA
        tarea.cumplida = True
        tarea.validada_por = usuario
        tarea.validada_en = timezone.now()
        mensaje = "Tarea aprobada."
    elif accion == "rechazar":
        tarea.estado = Tarea.Estado.RECHAZADA
        tarea.cumplida = False
        mensaje = "Tarea rechazada y devuelta al profesional."
    else:
        tarea.estado = Tarea.Estado.MAS_ANTECEDENTES
        tarea.cumplida = False
        mensaje = "Se pidieron más antecedentes al profesional."
    tarea.observaciones_revision = observaciones
    tarea.save()
    if accion == "aprobar" and gestion_desde_tarea(tarea, usuario):
        mensaje += " Se registró su gestión aprobada en el indicador."
    return mensaje



def filtrar(qs, params):
    """RF-032: delegación, funcionario, cargo, período, ítem, estado y rango de fechas.

    Devuelve (queryset, filtros aplicados legibles). El queryset de entrada ya viene acotado al ámbito.
    """
    from django.utils.dateparse import parse_date

    from gestion.models import Cargo, Delegacion, Funcionario, Indicador, PeriodoMedicion

    def entero(nombre):
        try:
            return int(params.get(nombre))
        except (TypeError, ValueError):
            return None

    aplicados = {}
    if (valor := entero("delegacion")):
        qs = qs.filter(funcionario__delegacion_id=valor)
        aplicados["Delegación"] = Delegacion.objects.filter(pk=valor).first()
    if (valor := entero("funcionario")):
        qs = qs.filter(funcionario_id=valor)
        aplicados["Funcionario"] = Funcionario.objects.filter(pk=valor).first()
    if (valor := entero("cargo")):
        qs = qs.filter(funcionario__cargo_id=valor)
        aplicados["Cargo"] = Cargo.objects.filter(pk=valor).first()
    if (valor := entero("periodo")):
        periodo = PeriodoMedicion.objects.filter(pk=valor).first()
        if periodo:
            qs = qs.filter(fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino)
            aplicados["Período"] = periodo
    if (valor := entero("indicador")):
        qs = qs.filter(indicador_id=valor)
        aplicados["Ítem"] = Indicador.objects.filter(pk=valor).first()
    if (valor := params.get("estado")) in Gestion.EstadoValidacion.values:
        qs = qs.filter(estado_validacion=valor)
        aplicados["Estado"] = Gestion.EstadoValidacion(valor).label
    if (valor := parse_date(params.get("desde") or "")):
        qs = qs.filter(fecha__gte=valor)
        aplicados["Desde"] = valor
    if (valor := parse_date(params.get("hasta") or "")):
        qs = qs.filter(fecha__lte=valor)
        aplicados["Hasta"] = valor
    return qs, aplicados


# --- Máximo diario visible (regla 3) -----------------------------------------------------
LIBRE, CASI, LLENO = "libre", "casi", "lleno"


def cupo_diario(funcionario, fecha, excluir_pk=None):
    """Gestiones registradas por el funcionario en una fecha de realización frente al máximo diario.

    Es el mismo conteo que valida `GestionForm` (por fecha de realización, todas las gestiones del
    funcionario, cuenten o no para el avance). Estado: libre, casi (queda una) o lleno.
    """
    from gestion.services.periodos import parametro

    qs = Gestion.objects.filter(funcionario=funcionario, fecha=fecha)
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    registradas = qs.count()
    maximo = parametro("max_gestiones_diarias", fecha=fecha)
    restantes = max(maximo - registradas, 0)
    estado = LLENO if restantes == 0 else CASI if restantes == 1 else LIBRE
    return {"fecha": fecha, "registradas": registradas, "maximo": maximo, "restantes": restantes, "estado": estado}
