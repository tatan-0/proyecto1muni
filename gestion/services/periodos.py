"""Períodos de medición: vigencia, versionado de indicadores, RN-001, cierre y reapertura (RN-013)."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from gestion.models import (
    Cargo, ExcepcionPonderacion, Indicador, IndicadorPeriodo, PeriodoMedicion, ResultadoPeriodo,
)
from gestion.permissions import usuario_es_admin
from gestion.services.auditoria import auditar, instantanea

CIEN = Decimal("100.00")


def periodo_para_fecha(fecha):
    if fecha is None:
        return None
    return PeriodoMedicion.objects.filter(fecha_inicio__lte=fecha, fecha_termino__gte=fecha).first()


def periodo_vigente(hoy=None):
    return periodo_para_fecha(hoy or timezone.localdate())


def parametro(nombre, fecha=None, periodo=None):
    """Valor de un parámetro del período de la fecha; sin período, el valor inicial del modelo."""
    periodo = periodo or periodo_para_fecha(fecha)
    if periodo is not None:
        return getattr(periodo, nombre)
    return PeriodoMedicion._meta.get_field(nombre).default


def exigir_fecha_editable(fecha, mensaje=None):
    """RN-013: nada se registra ni se edita con fecha dentro de un período cerrado."""
    periodo = periodo_para_fecha(fecha)
    if periodo is not None and periodo.cerrado:
        raise ValidationError(
            mensaje or f"El período «{periodo}» está cerrado: no admite registros ni cambios."
        )
    return periodo


def exigir_periodo_abierto(periodo):
    if periodo is not None and periodo.cerrado:
        raise ValidationError(f"El período «{periodo}» está cerrado: no admite registros ni cambios.")


def copiar_indicadores(periodo):
    """Copia al período los indicadores activos que aún no tenga. Devuelve cuántos agregó."""
    exigir_periodo_abierto(periodo)
    existentes = set(periodo.indicadores.values_list("indicador_id", flat=True))
    nuevos = [
        IndicadorPeriodo(
            periodo=periodo, indicador=ind, cargo_id=ind.cargo_id, nombre=ind.nombre,
            ponderador=ind.ponderador, meta=ind.meta_trimestral, tipo_calculo=ind.tipo_calculo,
        )
        for ind in Indicador.objects.filter(activo=True).exclude(pk__in=existentes)
    ]
    IndicadorPeriodo.objects.bulk_create(nuevos)
    return len(nuevos)


@transaction.atomic
def crear_periodo(periodo, usuario, request=None):
    """Guarda un período nuevo (ya validado), copia los indicadores y audita."""
    periodo.full_clean()
    periodo.save()
    copiados = copiar_indicadores(periodo)
    auditar(usuario, "crear", periodo, despues=instantanea(periodo),
            detalle=f"Se copiaron {copiados} indicadores activos.", request=request)
    return periodo


def estado_ponderaciones(periodo):
    """RN-001: por cargo, suma de ponderadores del período y si es válida (100 % o con excepción)."""
    sumas = (
        periodo.indicadores.values("cargo_id").annotate(total=Sum("ponderador")).order_by()
    )
    excepciones = {e.cargo_id: e for e in periodo.excepciones.all()}
    cargos = Cargo.objects.in_bulk([fila["cargo_id"] for fila in sumas])
    filas = []
    for fila in sumas:
        total = fila["total"] or Decimal("0")
        excepcion = excepciones.get(fila["cargo_id"])
        filas.append({
            "cargo": cargos[fila["cargo_id"]],
            "suma": total,
            "excepcion": excepcion,
            "valida": total == CIEN or excepcion is not None,
        })
    return sorted(filas, key=lambda f: f["cargo"].nombre)


@transaction.atomic
def registrar_excepcion(periodo, cargo, motivo, usuario, request=None):
    exigir_periodo_abierto(periodo)
    if not (motivo or "").strip():
        raise ValidationError("La excepción de ponderación requiere un motivo.")
    excepcion, _ = ExcepcionPonderacion.objects.update_or_create(
        periodo=periodo, cargo=cargo, defaults={"motivo": motivo.strip(), "creado_por": usuario},
    )
    auditar(usuario, "excepcion_ponderacion", excepcion, despues=instantanea(excepcion), request=request)
    return excepcion


@transaction.atomic
def cerrar_periodo(periodo, usuario, request=None, hoy=None):
    """Cierra el período: guarda el snapshot de resultados y lo deja inmutable (RN-013 / CA-10)."""
    from gestion.services.calculos import filas_funcionario
    from gestion.models import Funcionario

    periodo = PeriodoMedicion.objects.select_for_update().get(pk=periodo.pk)
    if periodo.cerrado:
        raise ValidationError("El período ya está cerrado.")
    invalidas = [f["cargo"].nombre for f in estado_ponderaciones(periodo) if not f["valida"]]
    if invalidas:
        raise ValidationError(
            "No se puede cerrar: los ponderadores de "
            + ", ".join(invalidas)
            + " no suman 100 % y no tienen una excepción con motivo."
        )
    antes = instantanea(periodo)
    hoy = hoy or periodo.fecha_termino
    cargos = periodo.indicadores.values_list("cargo_id", flat=True)
    generados = 0
    for funcionario in Funcionario.objects.filter(cargo_id__in=cargos).select_related("cargo"):
        for fila in filas_funcionario(funcionario, periodo, hoy=hoy):
            ResultadoPeriodo.objects.update_or_create(
                periodo=periodo, funcionario=funcionario, indicador_periodo=fila["indicador_periodo"],
                defaults={
                    "meta": fila["meta_ajustada"], "avance": fila["avance"],
                    "cumplimiento_pct": fila["cumplimiento_pct"], "ponderado": fila["ponderado"],
                },
            )
            generados += 1
    periodo.estado = PeriodoMedicion.Estado.CERRADO
    periodo.cerrado_en = timezone.now()
    periodo.cerrado_por = usuario
    periodo.save(update_fields=["estado", "cerrado_en", "cerrado_por"])
    auditar(usuario, "cerrar", periodo, antes=antes, despues=instantanea(periodo),
            detalle=f"Snapshot con {generados} resultados.", request=request)
    return periodo


@transaction.atomic
def reabrir_periodo(periodo, usuario, motivo, request=None):
    """Solo ADMINISTRADOR reabre; el motivo es obligatorio y queda en auditoría."""
    if not usuario_es_admin(usuario):
        raise PermissionDenied("Solo el administrador puede reabrir un período.")
    if not (motivo or "").strip():
        raise ValidationError("Indica el motivo de la reapertura.")
    periodo = PeriodoMedicion.objects.select_for_update().get(pk=periodo.pk)
    if not periodo.cerrado:
        raise ValidationError("El período ya está abierto.")
    antes = instantanea(periodo)
    periodo.estado = PeriodoMedicion.Estado.ABIERTO
    periodo.cerrado_en = None
    periodo.cerrado_por = None
    periodo.save(update_fields=["estado", "cerrado_en", "cerrado_por"])
    copiar_indicadores(periodo)
    auditar(usuario, "reabrir", periodo, antes=antes, despues=instantanea(periodo),
            detalle=motivo.strip(), request=request)
    return periodo


def buscar_periodos(qs, texto):
    """Filtra períodos por nombre, año de inicio o término, o estado ("abierto"/"cerrado") (D-085)."""
    texto = (texto or "").strip()[:80]
    if not texto:
        return qs
    filtro = Q(nombre__icontains=texto)
    if texto.isdigit() and len(texto) == 4:
        filtro |= Q(fecha_inicio__year=int(texto)) | Q(fecha_termino__year=int(texto))
    for valor, etiqueta in PeriodoMedicion.Estado.choices:
        if texto.lower() == etiqueta.lower():
            filtro |= Q(estado=valor)
    return qs.filter(filtro)

