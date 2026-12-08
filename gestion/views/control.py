"""Fase 8: auditoría (solo lectura), alertas, comentarios y exportación CSV/XLSX."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from gestion.models import Compromiso, Delegacion, RegistroAuditoria
from gestion.permissions import funcionarios_visibles, roles_de, usuario_tiene_acceso_sgr
from gestion.services import alertas as servicio_alertas
from gestion.services import calculos
from gestion.services import comentarios as servicio_comentarios
from gestion.services import exportacion
from gestion.services import gestiones as servicio_gestiones
from gestion.services import resumen as servicio_resumen
from gestion.services import social as servicio_social
from gestion.services import tubo as servicio_tubo
from gestion.services.auditoria import auditar
from gestion.views.dashboard import _int_or_none, _periodo_seleccionado

User = get_user_model()


def _exigir_sgr(user):
    if not usuario_tiene_acceso_sgr(user):
        raise PermissionDenied


def _volver(request, defecto):
    destino = request.POST.get("volver") or request.META.get("HTTP_REFERER") or defecto
    if url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return destino
    return defecto


# --- Auditoría -----------------------------------------------------------------------------
@login_required
@require_GET
def auditoria(request):
    """RF-036: consulta de solo lectura para administración y coordinación."""
    if not roles_de(request.user) & {"admin", "coordinador"}:
        raise PermissionDenied
    registros = RegistroAuditoria.objects.select_related("usuario")
    f = request.GET
    if (usuario_id := _int_or_none(f.get("usuario"))):
        registros = registros.filter(usuario_id=usuario_id)
    if f.get("entidad"):
        registros = registros.filter(entidad=f["entidad"])
    if f.get("accion"):
        registros = registros.filter(accion=f["accion"])
    if f.get("entidad_id"):
        registros = registros.filter(entidad_id=f["entidad_id"].strip())
    if (desde := parse_date(f.get("desde") or "")):
        registros = registros.filter(fecha__date__gte=desde)
    if (hasta := parse_date(f.get("hasta") or "")):
        registros = registros.filter(fecha__date__lte=hasta)
    pagina = Paginator(registros, 50).get_page(f.get("pagina"))
    params = f.copy()
    params.pop("pagina", None)
    return render(request, "gestion/auditoria.html", {
        "pagina": pagina,
        "f": f,
        "params": params.urlencode(),
        "usuarios": User.objects.filter(auditorias__isnull=False).distinct().order_by("username"),
        "entidades": RegistroAuditoria.objects.order_by("entidad").values_list("entidad", flat=True).distinct(),
        "acciones": RegistroAuditoria.objects.order_by("accion").values_list("accion", flat=True).distinct(),
    })


# --- Alertas -------------------------------------------------------------------------------
@login_required
@require_GET
def alertas(request):
    _exigir_sgr(request.user)
    ver_revisadas = request.GET.get("revisadas") == "1"
    return render(request, "gestion/alertas.html", {
        "alertas": servicio_alertas.alertas_para(request.user, incluir_revisadas=ver_revisadas),
        "ver_revisadas": ver_revisadas,
        "puede_marcar_alertas": servicio_alertas.puede_marcar(request.user) and not ver_revisadas,
    })


@login_required
@require_POST
def alerta_revisada(request):
    _exigir_sgr(request.user)
    if not servicio_alertas.puede_marcar(request.user):
        raise PermissionDenied
    if servicio_alertas.marcar_revisada(request.user, request.POST.get("clave", "")):
        messages.success(request, "Alerta marcada como revisada.")
    else:
        messages.error(request, "Esa alerta ya no está vigente.")
    return redirect(_volver(request, "/"))


# --- Comentarios ---------------------------------------------------------------------------
def _comentar(request, objeto, destino):
    try:
        servicio_comentarios.comentar(objeto, request.user, request.POST.get("texto"), request=request)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Comentario agregado.")
    return redirect(destino)


@login_required
@require_POST
def comentar_gestion(request, pk):
    gestion = get_object_or_404(servicio_gestiones.gestiones_visibles(request.user), pk=pk)
    if not servicio_comentarios.puede_comentar(request.user, gestion):
        raise PermissionDenied
    return _comentar(request, gestion, reverse("gestion:gestion_detalle", args=[gestion.pk]))


@login_required
@require_POST
def comentar_compromiso(request, pk):
    compromiso = get_object_or_404(servicio_tubo.compromisos_visibles(request.user), pk=pk)
    if not servicio_comentarios.puede_comentar(request.user, compromiso):
        raise PermissionDenied
    return _comentar(request, compromiso, reverse("gestion:compromiso_detalle", args=[compromiso.pk]))


# --- Exportación ---------------------------------------------------------------------------
def _tabla(request, que):
    user = request.user
    hoy = timezone.localdate()
    if que == "ficha":
        if (funcionario_id := _int_or_none(request.GET.get("funcionario"))):
            funcionario = get_object_or_404(funcionarios_visibles(user), pk=funcionario_id)
        else:
            funcionario = funcionarios_visibles(user).filter(usuario=user).first()
        periodo, hoy = _periodo_seleccionado(request)
        if funcionario is None or periodo is None:
            raise Http404("No hay datos para exportar.")
        return exportacion.tabla_ficha(
            calculos.resultado_funcionario(funcionario, periodo, hoy=hoy), {"Período": periodo, "Calculado al": hoy}
        )
    if que == "resumen":
        periodo, hoy = _periodo_seleccionado(request)
        if periodo is None:
            raise Http404("No hay período para exportar.")
        staff = funcionarios_visibles(user).filter(activo=True).select_related("cargo", "delegacion")
        delegaciones = Delegacion.objects.filter(activo=True, pk__in=staff.values("delegacion_id"))
        delegacion_id = _int_or_none(request.GET.get("delegacion"))
        if delegacion_id is None and delegaciones.count() == 1:
            delegacion_id = delegaciones.first().pk
        filtros = {"Período": periodo, "Calculado al": hoy}
        if delegacion_id:
            delegacion = get_object_or_404(delegaciones, pk=delegacion_id)
            filtros["Delegación"] = delegacion
            r = servicio_resumen.resumen_delegacion(
                staff.filter(delegacion=delegacion), periodo, hoy,
                compromisos=Compromiso.objects.filter(delegacion=delegacion, periodo=periodo),
            )
            return exportacion.tabla_resumen(r, periodo, filtros)
        filas = [
            {"delegacion": d, **servicio_resumen.resumen_delegacion(
                staff.filter(delegacion=d), periodo, hoy,
                compromisos=Compromiso.objects.filter(delegacion=d, periodo=periodo))}
            for d in delegaciones
        ]
        return exportacion.tabla_resumen_delegaciones(filas, periodo, filtros)
    if que == "tubo":
        from gestion.views.tubo import filtrar

        compromisos, aplicados = filtrar(servicio_tubo.compromisos_visibles(user), request.GET)
        return exportacion.tabla_tubo(compromisos.order_by("fecha_compromiso", "numero"), _legibles(aplicados), hoy)
    if que == "gestiones":
        gestiones, aplicados = servicio_gestiones.filtrar(servicio_gestiones.gestiones_visibles(user), request.GET)
        return exportacion.tabla_gestiones(gestiones, _legibles(aplicados))
    if que == "casos":
        return exportacion.tabla_casos(servicio_social.casos_visibles(user), user, {})
    raise Http404


def _legibles(aplicados):
    return {k: v for k, v in (aplicados or {}).items() if v not in (None, "")}


@login_required
@require_GET
def exportar(request, que):
    _exigir_sgr(request.user)
    formato = request.GET.get("formato", "xlsx")
    if formato not in exportacion.FORMATOS:
        raise Http404
    tabla = _tabla(request, que)
    auditar(request.user, "exportar", entidad=que, entidad_id="", detalle=f"{formato} · {len(tabla.filas)} filas",
            request=request)
    return exportacion.respuesta(tabla, request.user, formato)
