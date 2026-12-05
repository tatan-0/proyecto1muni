"""Alertas calculadas al cargar el dashboard, sin tareas en segundo plano (RF-037, HU-31)."""
from datetime import timedelta

from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from gestion.models import AlertaRevisada, Compromiso, Gestion
from gestion.permissions import funcionarios_visibles, puede_verificar, roles_de
from gestion.services import calculos
from gestion.services.ajustes import alerta_rrhh
from gestion.services.periodos import periodo_vigente
from gestion.services.tubo import compromisos_visibles

SUPERVISION = {"admin", "coordinador", "delegado", "verificador"}


def _alerta(tipo, clave, motivo, responsable, fecha, url, gravedad="warning"):
    return {
        "tipo": tipo, "clave": f"{tipo}:{clave}", "motivo": motivo, "responsable": responsable,
        "fecha": fecha, "url": url, "gravedad": gravedad,
    }


def alertas_para(user, hoy=None, incluir_revisadas=False):
    hoy = hoy or timezone.localdate()
    periodo = periodo_vigente(hoy)
    roles = roles_de(user)
    supervisa = bool(roles & SUPERVISION)
    dias_venc = periodo.dias_alerta_vencimiento if periodo else 3
    dias_sin = periodo.dias_alerta_sin_ingreso if periodo else 5
    alertas = []

    compromisos = compromisos_visibles(user).exclude(estado=Compromiso.Estado.REALIZADO)
    if not supervisa:
        compromisos = compromisos.filter(responsable__usuario=user)
    for c in compromisos.filter(fecha_compromiso__lt=hoy + timedelta(days=dias_venc)).select_related("responsable"):
        vencido = c.fecha_compromiso < hoy
        alertas.append(_alerta(
            "compromiso_vencido" if vencido else "compromiso_por_vencer", c.pk,
            f"Compromiso N° {c.numero} {'vencido' if vencido else 'próximo a vencer'}: {c.actividad_solicitud_problema[:60]}",
            c.responsable.nombre, c.fecha_compromiso, reverse("gestion:compromiso_detalle", args=[c.pk]),
            "error" if vencido else "warning",
        ))

    if puede_verificar(user):
        from gestion.services.gestiones import bandeja_validacion

        limite = timezone.now() - timedelta(days=dias_venc)
        for g in bandeja_validacion(user).filter(
            estado_validacion=Gestion.EstadoValidacion.PENDIENTE, creado_en__lt=limite
        ).select_related("funcionario")[:50]:
            alertas.append(_alerta(
                "validacion_atrasada", g.pk, f"Evidencia {g.codigo_evidencia} pendiente de validar hace más de {dias_venc} días",
                g.funcionario.nombre, g.creado_en.date(), reverse("gestion:gestion_detalle", args=[g.pk]),
            ))

    if supervisa and periodo is not None:
        equipo = list(funcionarios_visibles(user).filter(activo=True).select_related("cargo", "delegacion"))
        ultimos = dict(
            Gestion.objects.filter(funcionario__in=equipo).values("funcionario_id")
            .annotate(u=Max("creado_en")).values_list("funcionario_id", "u")
        )
        for f in equipo:
            resultado = calculos.resultado_funcionario(f, periodo, hoy=hoy)
            if not resultado["con_matriz"]:
                continue  # cargo sin matriz SGR: no tiene ítems que registrar ni avance que medir (D-050)
            ultimo = ultimos.get(f.pk)
            dias = (hoy - ultimo.date()).days if ultimo else None
            if dias is None or dias > dias_sin:
                alertas.append(_alerta(
                    "sin_ingresos", f"{f.pk}:{hoy:%Y%m%d}",
                    f"Sin ingresos hace más de {dias_sin} días" + ("" if dias is not None else " (nunca ha registrado)"),
                    f.nombre, ultimo.date() if ultimo else None, f"{reverse('gestion:ficha')}?funcionario={f.pk}",
                ))
            if resultado["semaforo"] == calculos.ROJO:
                alertas.append(_alerta(
                    "avance_bajo", f"{f.pk}:{periodo.pk}",
                    f"Avance {resultado['total']} % bajo lo esperado ({resultado['esperado']} %)",
                    f.nombre, hoy, f"{reverse('gestion:ficha')}?funcionario={f.pk}", "error",
                ))
            if alerta_rrhh(f, periodo):
                alertas.append(_alerta(
                    "informar_rrhh", f"{f.pk}:{periodo.pk}", "Reclamos en dos períodos seguidos: informar a RRHH",
                    f.nombre, hoy, f"{reverse('gestion:ficha')}?funcionario={f.pk}", "error",
                ))
    if not incluir_revisadas:
        alertas = filtrar_revisadas(user, alertas)
    return sorted(alertas, key=lambda a: (a["gravedad"] != "error", str(a["fecha"] or "")))


def filtrar_revisadas(user, alertas):
    revisadas = set(AlertaRevisada.objects.filter(usuario=user).values_list("clave", flat=True))
    return [a for a in alertas if a["clave"] not in revisadas]


def puede_marcar(user):
    """Marcan alertas como revisadas los roles de supervisión (no CONSULTA ni el funcionario)."""
    return bool(roles_de(user) & SUPERVISION)


def marcar_revisada(user, clave, hoy=None):
    """Solo se puede marcar una alerta que hoy existe para ese usuario (evita claves arbitrarias)."""
    if not puede_marcar(user):
        return False
    vigentes = {a["clave"] for a in alertas_para(user, hoy=hoy, incluir_revisadas=True)}
    if clave not in vigentes:
        return False
    AlertaRevisada.objects.get_or_create(usuario=user, clave=clave)
    return True
