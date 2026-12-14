"""Agenda colectiva / tubo de trabajo: lista filtrable, alta, edición, estados y reasignación."""
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from gestion.forms import CompromisoForm
from gestion.models import Compromiso, Delegacion, Funcionario, Tarea
from gestion.permissions import delegacion_id_de_usuario, usuario_tiene_acceso_sgr
from gestion.services import tubo as servicio
from gestion.services.gestiones import gestiones_visibles
from gestion.services.social import casos_visibles
from gestion.services.actividades import CLAVE_PRECARGA
from gestion.services.periodos import parametro


def _exigir_acceso(user):
    if not (usuario_tiene_acceso_sgr(user) or servicio.es_global(user)):
        raise PermissionDenied


def _int(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def filtrar(qs, params):
    """Aplica los filtros del query string; devuelve (queryset, filtros aplicados legibles)."""
    aplicados = {}
    if (delegacion := _int(params.get("delegacion"))):
        qs = qs.filter(delegacion_id=delegacion)
        aplicados["Delegación"] = Delegacion.objects.filter(pk=delegacion).first()
    if (responsable := _int(params.get("responsable"))):
        qs = qs.filter(responsable_id=responsable)
        aplicados["Responsable"] = Funcionario.objects.filter(pk=responsable).first()
    if (estado := params.get("estado")) in Compromiso.Estado.values:
        qs = qs.filter(estado=estado)
        aplicados["Estado"] = Compromiso.Estado(estado).label
    if (texto := (params.get("q") or "").strip()[:100]):
        # Búsqueda (D-082): N° exacto, o texto en solicitante, teléfono, actividad o territorio.
        busqueda = (Q(solicitante__icontains=texto) | Q(telefono_solicitante__icontains=texto)
                    | Q(actividad_solicitud_problema__icontains=texto) | Q(territorio__icontains=texto))
        if texto.isdigit():
            busqueda |= Q(numero=int(texto))
        qs = qs.filter(busqueda)
        aplicados["Búsqueda"] = texto
    if (territorio := (params.get("territorio") or "").strip()):
        qs = qs.filter(territorio__icontains=territorio)
        aplicados["Territorio"] = territorio
    if (desde := parse_date(params.get("desde") or "")):
        qs = qs.filter(fecha_compromiso__gte=desde)
        aplicados["Desde"] = desde
    if (hasta := parse_date(params.get("hasta") or "")):
        qs = qs.filter(fecha_compromiso__lte=hasta)
        aplicados["Hasta"] = hasta
    if params.get("situacion") == "vencidos":
        qs = qs.exclude(estado=Compromiso.Estado.REALIZADO).filter(fecha_compromiso__lt=timezone.localdate())
        aplicados["Situación"] = "Vencidos"
    return qs, aplicados


@login_required
@require_GET
def agenda(request):
    _exigir_acceso(request.user)
    visibles = servicio.compromisos_visibles(request.user)
    compromisos, aplicados = filtrar(visibles, request.GET)
    hoy = timezone.localdate()
    dias_alerta = parametro("dias_alerta_vencimiento", fecha=hoy)
    lista = list(compromisos.order_by("fecha_compromiso", "numero"))
    for c in lista:
        c.situacion = servicio.situacion(c, hoy, dias_alerta)
        c.situacion_txt = servicio.ETIQUETAS_SITUACION[c.situacion]
        c.editable = servicio.puede_editar(request.user, c)
    desde_tarea = dict(
        Tarea.objects.filter(compromiso__in=[c.pk for c in lista]).values_list("compromiso_id", "pk")
    )
    for c in lista:
        c.tarea_origen_id = desde_tarea.get(c.pk)
    grupos = [(fecha, list(items)) for fecha, items in groupby(lista, key=lambda c: c.fecha_compromiso)]
    filas, total = servicio.resumen_colectivo(compromisos)
    delegacion_id = delegacion_id_de_usuario(request.user)
    return render(request, "gestion/tubo.html", {
        "grupos": grupos,
        "cantidad": len(lista),
        "vencidos": sum(1 for c in lista if c.situacion == "vencido"),
        "resumen": filas,
        "total": total,
        "aplicados": aplicados,
        "filtros": request.GET.urlencode(),
        "f": request.GET,
        "estados": Compromiso.Estado.choices,
        "responsables": Funcionario.objects.filter(pk__in=visibles.values("responsable_id")).order_by("nombre"),
        "delegaciones": Delegacion.objects.filter(activo=True) if servicio.es_global(request.user) else None,
        "delegacion": Delegacion.objects.filter(pk=delegacion_id).first(),
        "puede_crear": servicio.puede_crear(request.user),
        "dias_alerta": dias_alerta,
    })


@login_required
def compromiso_crear(request):
    _exigir_acceso(request.user)
    if not servicio.puede_crear(request.user):
        raise PermissionDenied
    es_global = servicio.es_global(request.user)
    delegacion = None if es_global else Delegacion.objects.filter(pk=delegacion_id_de_usuario(request.user)).first()
    gestion = None
    if (gestion_id := _int(request.GET.get("gestion") or request.POST.get("gestion"))):
        gestion = gestiones_visibles(request.user).filter(pk=gestion_id, compromiso__isnull=True).first()
    inicial = {"fecha_solicitud": timezone.localdate()}
    precarga = request.session.get(CLAVE_PRECARGA) if request.GET.get("precarga") == "tarea" else None
    if precarga:
        # Viene de una tarea que superó el corto plazo (D-071): se abre con lo ya escrito.
        inicial.update(precarga)
    if gestion is not None:
        inicial.update({
            "fecha_solicitud": gestion.fecha,
            "actividad_solicitud_problema": f"{gestion.titulo}. {gestion.descripcion}".strip(". "),
            "solicitante": gestion.usuario_nombre,
            "telefono_solicitante": gestion.usuario_telefono,
            "organizacion": gestion.organizacion_id,
            "responsable": gestion.funcionario_id,
            "delegacion": gestion.funcionario.delegacion_id,
        })
        delegacion = gestion.funcionario.delegacion
    elif (caso_id := _int(request.GET.get("caso"))) and (
        caso := casos_visibles(request.user).filter(pk=caso_id, ingreso_a_tubo=True).first()
    ):
        inicial.update({
            "fecha_solicitud": caso.fecha_ingreso,
            "origen": Compromiso.Origen.EXTERNO,
            "actividad_solicitud_problema": f"Caso social N° {caso.pk}: {caso.tipo}"
            + (f" · {caso.subatencion.nombre}" if caso.subatencion_id else "")
            + (f". {caso.observaciones}" if caso.observaciones else ""),
            "solicitante": caso.usuario_nombre,
            "telefono_solicitante": caso.usuario_telefono,
            "responsable": caso.funcionario_id,
        })
        if not es_global:
            delegacion = caso.funcionario.delegacion
    elif not es_global and not precarga:
        try:
            inicial["responsable"] = request.user.perfil_sgr.pk
        except Funcionario.DoesNotExist:
            pass
    form = CompromisoForm(
        request.POST or None, initial=inicial, delegacion=delegacion,
        puede_elegir_delegacion=es_global and gestion is None,
    )
    if request.method == "POST" and form.is_valid():
        try:
            compromiso = servicio.crear(form.save(commit=False), request.user, gestion=gestion, request=request)
        except ValidationError as error:
            for texto in error.messages:
                form.add_error(None, texto)
        else:
            messages.success(request, f"Compromiso N° {compromiso.numero} ingresado al tubo.")
            request.session.pop(CLAVE_PRECARGA, None)
            dias = parametro("dias_max_corto_plazo", fecha=timezone.localdate())
            if (compromiso.fecha_compromiso - timezone.localdate()).days <= dias:
                messages.warning(request, (
                    f"Este compromiso vence en {dias} días o menos: podría registrarse como tarea de corto plazo. "
                    "Se ingresó igual al tubo."
                ))
            return redirect("gestion:compromiso_detalle", pk=compromiso.pk)
    return render(request, "gestion/compromiso_form.html", {
        "form": form, "titulo": "Nuevo compromiso", "boton": "Ingresar al tubo", "gestion": gestion,
        "desde_tarea": bool(precarga),
    })


@login_required
@require_GET
def compromiso_detalle(request, pk):
    _exigir_acceso(request.user)
    compromiso = get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk)
    situacion = servicio.situacion(compromiso)
    supervisor = servicio.es_supervisor_de(request.user, compromiso)
    return render(request, "gestion/compromiso_detalle.html", {
        "c": compromiso,
        "situacion": situacion,
        "situacion_txt": servicio.ETIQUETAS_SITUACION[situacion],
        "historial": compromiso.historial.select_related("autor"),
        "tareas_origen": compromiso.tareas_derivadas.all(),
        "gestiones": compromiso.gestiones.all(),
        "puede_editar": servicio.puede_editar(request.user, compromiso),
        "puede_reabrir": supervisor,
        "puede_reasignar": supervisor,
        "candidatos": Funcionario.objects.filter(delegacion=compromiso.delegacion, activo=True).exclude(pk=compromiso.responsable_id),
        "estados": [e for e in Compromiso.Estado.choices if e[0] != compromiso.estado],
        "volver": request.GET.get("volver", ""),
    })


@login_required
def compromiso_editar(request, pk):
    _exigir_acceso(request.user)
    compromiso = get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk)
    if not servicio.puede_editar(request.user, compromiso):
        raise PermissionDenied
    form = CompromisoForm(request.POST or None, instance=compromiso)
    if request.method == "POST" and form.is_valid():
        try:
            servicio.actualizar(form, form.cleaned_data.get("version"), request.user, request=request)
        except ValidationError as error:
            for texto in error.messages:
                form.add_error(None, texto)
        else:
            messages.success(request, "Compromiso actualizado.")
            return redirect("gestion:compromiso_detalle", pk=compromiso.pk)
    return render(request, "gestion/compromiso_form.html", {
        "form": form, "titulo": f"Editar compromiso N° {compromiso.numero}", "boton": "Guardar cambios", "c": compromiso,
    })


def _ejecutar(request, pk, accion):
    get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk)
    try:
        accion()
    except ValidationError as error:
        for texto in error.messages:
            messages.error(request, texto)
        return False
    return True


@login_required
@require_POST
def compromiso_estado(request, pk):
    _exigir_acceso(request.user)
    if _ejecutar(request, pk, lambda: servicio.cambiar_estado(
        pk, request.POST.get("estado", ""), request.user, request.POST.get("observacion", ""),
        version_enviada=_int(request.POST.get("version")), request=request,
    )):
        messages.success(request, "Estado del compromiso actualizado.")
    return redirect("gestion:compromiso_detalle", pk=pk)


@login_required
@require_POST
def compromiso_reasignar(request, pk):
    _exigir_acceso(request.user)
    if _ejecutar(request, pk, lambda: servicio.reasignar(
        pk, _int(request.POST.get("responsable")), request.user, request.POST.get("motivo", ""), request=request,
    )):
        messages.success(request, "Responsable reasignado.")
    return redirect("gestion:compromiso_detalle", pk=pk)
