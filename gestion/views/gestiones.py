"""Detalle, corrección, validación y búsqueda de gestiones (HU-01, HU-09 a HU-11)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from gestion.forms import GestionCorregirForm
from gestion.models import Gestion, RegistroAuditoria
from gestion.permissions import puede_verificar
from gestion.services import gestiones as servicio
from gestion.services import mensajes
from gestion.services.periodos import periodo_para_fecha


def _exigir_verificador(user):
    if not puede_verificar(user):
        raise PermissionDenied


def _puede_corregir(gestion, user):
    periodo = periodo_para_fecha(gestion.fecha)
    return (
        gestion.funcionario.usuario_id == user.pk
        and gestion.editable
        and not (periodo and periodo.cerrado)
        and gestion.tarea_id is None
    )


@login_required
@require_GET
def gestion_detalle(request, pk):
    gestion = get_object_or_404(servicio.gestiones_visibles(request.user), pk=pk)
    historial = RegistroAuditoria.objects.filter(entidad="gestion", entidad_id=str(gestion.pk)).select_related("usuario")
    return render(request, "gestion/gestion_detalle.html", {
        "gestion": gestion,
        "historial": historial,
        "puede_validar": not gestion.aprobada and servicio.bandeja_validacion(request.user).filter(pk=pk).exists(),
        "puede_corregir": _puede_corregir(gestion, request.user),
        "volver": request.GET.get("volver", ""),
        "mensaje_validacion": mensajes.mensaje_validacion(gestion),
    })


@login_required
def gestion_corregir(request, pk):
    gestion = get_object_or_404(servicio.gestiones_visibles(request.user), pk=pk)
    if not _puede_corregir(gestion, request.user):
        raise PermissionDenied
    form = GestionCorregirForm(
        request.POST or None, request.FILES or None, instance=gestion, funcionario=gestion.funcionario,
    )
    if request.method == "POST" and form.is_valid():
        try:
            servicio.corregir(form, form.cleaned_data["version"], request.user, request=request)
        except ValidationError as error:
            for texto in error.messages:
                form.add_error(None, texto)
        else:
            messages.success(request, "Gestión corregida y enviada nuevamente a validación.")
            return redirect("gestion:gestion_detalle", pk=gestion.pk)
    return render(request, "gestion/registrar_gestion.html", {
        "form": form, "funcionario": gestion.funcionario, "gestion": gestion,
    })


@login_required
@require_GET
def bandeja_validacion(request):
    _exigir_verificador(request.user)
    estado = request.GET.get("estado", Gestion.EstadoValidacion.PENDIENTE)
    gestiones = servicio.bandeja_validacion(request.user)
    if estado in Gestion.EstadoValidacion.values:
        gestiones = gestiones.filter(estado_validacion=estado)
    return render(request, "gestion/bandeja_validacion.html", {
        "gestiones": gestiones.order_by("fecha", "creado_en")[:200],
        "estado": estado,
        "estados": Gestion.EstadoValidacion.choices,
    })


@login_required
@require_POST
def validar_gestion(request, pk):
    _exigir_verificador(request.user)
    try:
        version = int(request.POST.get("version", ""))
    except ValueError:
        version = None
    try:
        gestion = servicio.validar(
            pk, request.user, request.POST.get("accion", ""), request.POST.get("observacion", ""),
            version_enviada=version, request=request,
        )
    except ValidationError as error:
        for texto in error.messages:
            messages.error(request, texto)
    else:
        messages.success(request, f"Gestión {gestion.codigo_evidencia}: {gestion.get_estado_validacion_display().lower()}.")
    destino = request.POST.get("siguiente", "")
    if destino == "detalle":
        return redirect("gestion:gestion_detalle", pk=pk)
    return redirect("gestion:bandeja_validacion")


@login_required
@require_GET
def buscar_gestion(request):
    codigo = request.GET.get("codigo", "").strip().upper()
    if codigo:
        gestion = servicio.gestiones_visibles(request.user).filter(codigo_evidencia__iexact=codigo).first()
        if gestion:
            return redirect("gestion:gestion_detalle", pk=gestion.pk)
        messages.warning(request, f"No se encontró una gestión con el código {codigo} dentro de tu ámbito.")
    return render(request, "gestion/buscar_gestion.html", {"codigo": codigo})


@login_required
@require_GET
def gestiones_lista(request):
    from gestion.models import Cargo, Delegacion, Indicador, PeriodoMedicion
    from gestion.permissions import funcionarios_visibles

    visibles = servicio.gestiones_visibles(request.user)
    gestiones, aplicados = servicio.filtrar(visibles, request.GET)
    equipo = funcionarios_visibles(request.user)
    return render(request, "gestion/gestiones_lista.html", {
        "gestiones": gestiones[:500],
        "total": gestiones.count(),
        "aplicados": aplicados,
        "f": request.GET,
        "filtros": request.GET.urlencode(),
        "funcionarios": equipo.order_by("nombre"),
        "delegaciones": Delegacion.objects.filter(pk__in=equipo.values("delegacion_id")),
        "cargos": Cargo.objects.filter(pk__in=equipo.values("cargo_id")),
        "indicadores": Indicador.objects.filter(cargo__in=equipo.values("cargo_id")).select_related("cargo"),
        "periodos": PeriodoMedicion.objects.all(),
        "estados": Gestion.EstadoValidacion.choices,
    })
