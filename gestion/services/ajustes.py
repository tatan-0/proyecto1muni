"""Felicitaciones y reclamos (regla 8; RF-024, RF-025, RN-005, RN-006)."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from gestion.models import AjusteDesempeno, PeriodoMedicion
from gestion.permissions import delegacion_id_de_usuario, roles_de
from gestion.services.auditoria import auditar, instantanea
from gestion.services.periodos import exigir_periodo_abierto

T = AjusteDesempeno.Tipo


def puede_ingresar_ajustes(user, funcionario=None):
    """Solo el DELEGADO (de la delegación del funcionario) o el COORDINADOR."""
    roles = roles_de(user)
    if "coordinador" in roles:
        return True
    if "delegado" in roles:
        return funcionario is None or delegacion_id_de_usuario(user) == funcionario.delegacion_id
    return False


@transaction.atomic
def registrar(ajuste, usuario, request=None):
    funcionario, periodo = ajuste.funcionario, ajuste.periodo
    if not puede_ingresar_ajustes(usuario, funcionario):
        raise PermissionDenied("Solo el delegado de la delegación o el coordinador ingresan felicitaciones y reclamos.")
    if funcionario.usuario_id == usuario.pk:
        raise ValidationError("Nadie puede ingresar felicitaciones o reclamos sobre sí mismo.")
    PeriodoMedicion.objects.select_for_update().get(pk=periodo.pk)
    exigir_periodo_abierto(periodo)
    if not (ajuste.descripcion or "").strip():
        raise ValidationError("Describe el respaldo formal de la felicitación o el reclamo.")
    if not periodo.contiene(ajuste.fecha):
        raise ValidationError("La fecha del respaldo debe estar dentro del período.")
    if ajuste.tipo == T.FELICITACION:
        existentes = AjusteDesempeno.objects.filter(funcionario=funcionario, periodo=periodo, tipo=T.FELICITACION).count()
        if existentes >= periodo.max_felicitaciones:
            raise ValidationError(
                f"Ya se registraron {periodo.max_felicitaciones} felicitaciones en el período: es el máximo."
            )
        ajuste.valor_pct = Decimal(periodo.valor_felicitacion_pct)
    elif ajuste.tipo == T.RECLAMO:
        if not ajuste.por_mala_atencion:
            raise ValidationError("Solo cuentan los reclamos escritos por mala atención del funcionario.")
        ajuste.valor_pct = Decimal(funcionario.cargo.valor_reclamo_pct)
    else:
        raise ValidationError("Tipo de ajuste no válido.")
    ajuste.ingresado_por = usuario
    ajuste.save()
    auditar(usuario, "crear", ajuste, despues=instantanea(ajuste), request=request)
    return ajuste


def periodo_anterior(periodo):
    return PeriodoMedicion.objects.filter(fecha_termino__lt=periodo.fecha_inicio).order_by("-fecha_termino").first()


def alerta_rrhh(funcionario, periodo):
    """Reclamos en dos períodos seguidos → «Informar a RRHH»."""
    anterior = periodo_anterior(periodo)
    if anterior is None:
        return False
    con_reclamo = AjusteDesempeno.objects.filter(funcionario=funcionario, tipo=T.RECLAMO)
    return con_reclamo.filter(periodo=periodo).exists() and con_reclamo.filter(periodo=anterior).exists()


def alertas_rrhh(funcionarios, periodo):
    """Ids de los funcionarios con reclamos en este período y en el anterior (misma regla que `alerta_rrhh`).

    Dos consultas para cualquier número de funcionarios.
    """
    anterior = periodo_anterior(periodo)
    if anterior is None:
        return set()
    ids = [f.pk for f in funcionarios]
    base = AjusteDesempeno.objects.filter(funcionario_id__in=ids, tipo=T.RECLAMO)
    ahora = set(base.filter(periodo=periodo).values_list("funcionario_id", flat=True))
    return ahora & set(base.filter(periodo=anterior).values_list("funcionario_id", flat=True))
