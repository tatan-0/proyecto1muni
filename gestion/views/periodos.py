"""Administración de períodos de medición (RF-005, RF-038, RN-001, RN-013)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from gestion.forms import PeriodoMedicionForm
from gestion.models import Cargo, PeriodoMedicion
from gestion.permissions import roles_de, usuario_es_admin
from gestion.services import periodos as servicio
from gestion.services.auditoria import auditar, instantanea


def _solo_admin_o_coordinador(user):
    if not roles_de(user) & {"admin", "coordinador"}:
        raise PermissionDenied


def _errores(request, error):
    for mensaje in getattr(error, "messages", [str(error)]):
        messages.error(request, mensaje)


@login_required
def periodos_lista(request):
    _solo_admin_o_coordinador(request.user)
    q = request.GET.get("q", "").strip()[:80]
    return render(request, "gestion/periodos_lista.html", {
        "periodos": servicio.buscar_periodos(PeriodoMedicion.objects.all(), q),
        "q": q,
        "vigente": servicio.periodo_vigente(),
    })


@login_required
def periodo_crear(request):
    _solo_admin_o_coordinador(request.user)
    form = PeriodoMedicionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        periodo = servicio.crear_periodo(form.save(commit=False), request.user, request=request)
        messages.success(request, f"Período «{periodo}» creado con los indicadores activos de cada cargo.")
        return redirect("gestion:periodo_detalle", pk=periodo.pk)
    return render(request, "gestion/periodo_form.html", {
        "form": form, "titulo": "Nuevo período de medición", "boton": "Crear período",
    })


@login_required
def periodo_editar(request, pk):
    if not usuario_es_admin(request.user):
        raise PermissionDenied
    periodo = get_object_or_404(PeriodoMedicion, pk=pk)
    if periodo.cerrado:
        messages.error(request, "Un período cerrado no se puede editar; primero hay que reabrirlo.")
        return redirect("gestion:periodo_detalle", pk=periodo.pk)
    antes = instantanea(periodo)
    form = PeriodoMedicionForm(request.POST or None, instance=periodo)
    if request.method == "POST" and form.is_valid():
        periodo = form.save()
        auditar(request.user, "editar", periodo, antes=antes, despues=instantanea(periodo), request=request)
        messages.success(request, "Parámetros del período actualizados.")
        return redirect("gestion:periodo_detalle", pk=periodo.pk)
    return render(request, "gestion/periodo_form.html", {
        "form": form, "titulo": f"Editar {periodo}", "boton": "Guardar cambios", "periodo": periodo,
    })


@login_required
def periodo_detalle(request, pk):
    _solo_admin_o_coordinador(request.user)
    periodo = get_object_or_404(PeriodoMedicion, pk=pk)
    ponderaciones = servicio.estado_ponderaciones(periodo)
    return render(request, "gestion/periodo_detalle.html", {
        "periodo": periodo,
        "indicadores": periodo.indicadores.select_related("cargo", "indicador"),
        "ponderaciones": ponderaciones,
        "cargos_sin_excepcion": [f["cargo"] for f in ponderaciones if not f["valida"]],
        "parametros": [
            (PeriodoMedicion._meta.get_field(nombre).verbose_name, getattr(periodo, nombre))
            for nombre in PeriodoMedicion.PARAMETROS
        ],
        "es_admin": usuario_es_admin(request.user),
        "resultados": periodo.resultados.count(),
    })


@login_required
@require_POST
def periodo_cerrar(request, pk):
    _solo_admin_o_coordinador(request.user)
    periodo = get_object_or_404(PeriodoMedicion, pk=pk)
    try:
        servicio.cerrar_periodo(periodo, request.user, request=request)
    except ValidationError as error:
        _errores(request, error)
    else:
        messages.success(request, f"Período «{periodo}» cerrado. Se guardó el snapshot de resultados.")
    return redirect("gestion:periodo_detalle", pk=periodo.pk)


@login_required
@require_POST
def periodo_reabrir(request, pk):
    if not usuario_es_admin(request.user):
        raise PermissionDenied
    periodo = get_object_or_404(PeriodoMedicion, pk=pk)
    try:
        servicio.reabrir_periodo(periodo, request.user, request.POST.get("motivo", ""), request=request)
    except ValidationError as error:
        _errores(request, error)
    else:
        messages.success(request, f"Período «{periodo}» reabierto. La reapertura quedó en auditoría.")
    return redirect("gestion:periodo_detalle", pk=periodo.pk)


@login_required
@require_POST
def periodo_excepcion(request, pk):
    _solo_admin_o_coordinador(request.user)
    periodo = get_object_or_404(PeriodoMedicion, pk=pk)
    cargo = get_object_or_404(Cargo, pk=request.POST.get("cargo"))
    try:
        servicio.registrar_excepcion(periodo, cargo, request.POST.get("motivo", ""), request.user, request=request)
    except ValidationError as error:
        _errores(request, error)
    else:
        messages.success(request, f"Excepción de ponderación registrada para {cargo}.")
    return redirect("gestion:periodo_detalle", pk=periodo.pk)
