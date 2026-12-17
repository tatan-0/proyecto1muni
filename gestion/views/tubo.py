"""Agenda colectiva / tubo de trabajo: lista filtrable, alta, edición, estados y reasignación."""
from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from gestion.forms import CompromisoForm, EvidenciaCompromisoForm
from gestion.models import Compromiso, Delegacion, Funcionario, Tarea
from gestion.permissions import delegacion_id_de_usuario, roles_de, usuario_tiene_acceso_sgr
from gestion.services import evidencias as servicio_evidencias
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
        qs = qs.vigentes().exclude(estado=Compromiso.Estado.REALIZADO).filter(fecha_compromiso__lt=timezone.localdate())
        aplicados["Situación"] = "Vencidos"
    if (aprobacion := params.get("aprobacion")) in Compromiso.Aprobacion.values:
        qs = qs.filter(aprobacion=aprobacion)
        aplicados["Aprobación"] = Compromiso.Aprobacion(aprobacion).label
    return qs, aplicados


@login_required
@require_GET
def agenda(request):
    _exigir_acceso(request.user)
    visibles = servicio.compromisos_visibles(request.user)
    compromisos, aplicados = filtrar(visibles, request.GET)
    hoy = timezone.localdate()
    dias_alerta = parametro("dias_alerta_vencimiento", fecha=hoy)
    # El contador de evidencias va en la misma consulta (D-086): sin N+1.
    lista = list(compromisos.annotate(n_evidencias=Count("evidencias")).order_by("fecha_compromiso", "numero"))
    aprueba_en = servicio.delegacion_que_aprueba(request.user)  # una vez, no por fila (D-092)
    for c in lista:
        c.puede_aprobar = aprueba_en is not None and c.por_aprobar and c.delegacion_id == aprueba_en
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
        # El delegado ve cuántos esperan su decisión, aunque haya otros filtros puestos (D-091).
        "por_aprobar": (
            visibles.filter(delegacion_id=aprueba_en, aprobacion=Compromiso.Aprobacion.POR_APROBAR).count()
            if aprueba_en is not None else None
        ),
        "aprobacion_max": servicio.MAX_MOTIVO,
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
        request.POST or None, request.FILES or None, initial=inicial, delegacion=delegacion,
        puede_elegir_delegacion=es_global and gestion is None,
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():  # el compromiso y sus antecedentes, todo o nada (D-086)
                compromiso = servicio.crear(form.save(commit=False), request.user, gestion=gestion, request=request)
                if form.cleaned_data.get("antecedentes"):
                    servicio_evidencias.adjuntar_a_compromiso(
                        compromiso, form.cleaned_data["antecedentes"], request.user, request=request,
                        momento="antecedentes al ingresar",
                    )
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


def _detalle(request, compromiso, form_evidencia=None, status=200):
    situacion = servicio.situacion(compromiso)
    supervisor = servicio.es_supervisor_de(request.user, compromiso)
    puede_editar = servicio.puede_editar(request.user, compromiso)
    tareas_origen = list(compromiso.tareas_derivadas.prefetch_related("evidencias__subida_por"))
    return render(request, "gestion/compromiso_detalle.html", {
        "c": compromiso,
        "situacion": situacion,
        "situacion_txt": servicio.ETIQUETAS_SITUACION[situacion],
        "historial": compromiso.historial.select_related("autor"),
        "tareas_origen": tareas_origen,
        "evidencias_tareas_origen": sum(len(t.evidencias.all()) for t in tareas_origen),
        "gestiones": compromiso.gestiones.all(),
        "puede_editar": puede_editar,
        "grupos_evidencia": [{"titulo": "Archivos del compromiso",
                              "items": list(compromiso.evidencias.select_related("subida_por"))}],
        "form_evidencia": form_evidencia or (EvidenciaCompromisoForm() if puede_editar else None),
        "puede_reabrir": supervisor and not compromiso.rechazado,
        "puede_reasignar": supervisor and not compromiso.rechazado,
        "puede_aprobar": servicio.puede_aprobar(request.user, compromiso),
        "aprobacion_max": servicio.MAX_MOTIVO,
        "candidatos": Funcionario.objects.filter(delegacion=compromiso.delegacion, activo=True).exclude(pk=compromiso.responsable_id),
        "estados": [e for e in Compromiso.Estado.choices if e[0] != compromiso.estado],
        "volver": request.GET.get("volver", ""),
    }, status=status)


@login_required
@require_GET
def compromiso_detalle(request, pk):
    _exigir_acceso(request.user)
    return _detalle(request, get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk))


@login_required
@require_POST
def compromiso_evidencia(request, pk):
    """Agrega fotos, PDF o TXT a un compromiso (D-086). Sube quien puede editarlo; nadie borra desde aquí."""
    _exigir_acceso(request.user)
    compromiso = get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk)
    if not servicio.puede_editar(request.user, compromiso):
        raise PermissionDenied
    form = EvidenciaCompromisoForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            guardadas = servicio_evidencias.adjuntar_a_compromiso(
                compromiso, form.cleaned_data["archivos"], request.user, form.cleaned_data["descripcion"],
                request=request,
            )
        except ValidationError as error:
            form.add_error("archivos", error)
        else:
            messages.success(request, f"Se adjuntaron {len(guardadas)} archivo(s) al compromiso N° {compromiso.numero}.")
            return redirect("gestion:compromiso_detalle", pk=compromiso.pk)
    return _detalle(request, compromiso, form_evidencia=form)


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
def compromiso_aprobacion(request, pk):
    """D-091: el delegado aprueba o rechaza un compromiso nuevo; la respuesta es un aviso ✔ o ✖."""
    _exigir_acceso(request.user)
    compromiso = get_object_or_404(servicio.compromisos_visibles(request.user), pk=pk)
    accion = request.POST.get("accion")
    if accion not in ("aprobar", "rechazar"):
        messages.error(request, "Acción no válida.")
        return redirect("gestion:compromiso_detalle", pk=pk)
    try:
        servicio.decidir_aprobacion(
            compromiso.pk, request.user, accion == "aprobar", request.POST.get("motivo", ""),
            version_enviada=_int(request.POST.get("version")), request=request,
        )
    except ValidationError as error:
        for texto in error.messages:
            messages.error(request, texto)
    else:
        if accion == "aprobar":
            messages.success(request, f"Compromiso N° {compromiso.numero} aprobado: pasó a Pendiente.",
                             extra_tags="sgr-veredicto aprobado")
        else:
            messages.success(request, f"Compromiso N° {compromiso.numero} rechazado. El responsable verá el motivo.",
                             extra_tags="sgr-veredicto rechazado")
    # Desde la lista se vuelve a la lista, con sus filtros (D-092); solo rutas de este mismo sitio.
    volver = request.POST.get("volver", "")
    if volver and url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return redirect(volver)
    return redirect("gestion:compromiso_detalle", pk=pk)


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
