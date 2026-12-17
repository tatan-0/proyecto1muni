from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import EvidenciaForm, TareaForm
from ..models import Evidencia, Tarea
from ..permissions import roles_de, sector_id_de_usuario
from ..services import actividades as servicio_actividades
from ..services import alertas as servicio_alertas
from ..services import evidencias as servicio_evidencias
from ..services import gestiones as servicio_gestiones
from ..services.periodos import parametro


def tareas_visibles(user):
    """Cada rol ve solo lo que le corresponde (se combinan si tiene varios)."""
    roles = roles_de(user)
    if "admin" in roles or "coordinador" in roles:
        return Tarea.objects.all()
    condiciones = Q(pk__in=[])
    if "coordinador" in roles:
        condiciones |= Q(creada_por=user) | Q(delegado=user)
    if "delegado" in roles:
        condiciones |= Q(delegado=user)
    if "profesional" in roles:
        condiciones |= Q(profesional=user) | Q(creada_por=user)
        sector_id = sector_id_de_usuario(user)
        if sector_id:
            condiciones |= Q(
                profesional__isnull=True,
                sector_id=sector_id,
                estado=Tarea.Estado.PENDIENTE,
                cumplida=False,
            )
    return Tarea.objects.filter(condiciones).distinct()


def solo_roles(user, *roles):
    if not roles_de(user) & set(roles):
        raise PermissionDenied


@login_required
def mis_tareas(request):
    roles = roles_de(request.user)
    tareas = tareas_visibles(request.user).select_related("profesional", "compromiso")
    tareas_disponibles = Tarea.objects.none()
    es_solo_funcionario = "profesional" in roles and not roles.intersection(
        {"admin", "coordinador", "delegado"}
    )
    if es_solo_funcionario:
        tareas_disponibles = tareas.filter(profesional__isnull=True)
        tareas = tareas.filter(profesional=request.user)
    return render(request, "gestion/mis_tareas.html", {
        "roles": roles,
        "tareas": tareas,
        "tareas_disponibles": tareas_disponibles,
        "total": tareas.count(),
        "pendientes": tareas.filter(estado__in=Tarea.ESTADOS_PENDIENTES).count(),
        "por_revisar": tareas.filter(estado="en_revision").count(),
        "cumplidas": tareas.filter(cumplida=True).count(),
        "derivadas": tareas.filter(estado=Tarea.Estado.DERIVADA_TUBO).count(),
        "opciones_actividad": servicio_actividades.opciones(request.user),
    })


@login_required
def crear_tarea(request):
    solo_roles(request.user, "profesional")  # solo el funcionario crea tareas; coordinación y admin las ven (D-051)
    sector_funcionario_id = sector_id_de_usuario(request.user)
    if not sector_funcionario_id:
        messages.error(request, "Tu cuenta no tiene un sector asignado. Contacta a administración.")
        return redirect("gestion:mis_tareas")

    roles = roles_de(request.user)
    form = TareaForm(request.POST or None, request.FILES or None, funcionario=request.user)
    if request.method == "POST" and form.is_valid():
        antecedentes = form.cleaned_data.get("antecedentes") or []
        with transaction.atomic():
            tarea = form.save()  # profesional, creada_por y sector los fija el formulario (D-051)
            if antecedentes:
                # Respaldan la solicitud: no cambian el estado de la tarea (D-086).
                servicio_evidencias.adjuntar_a_tarea(tarea, antecedentes, request.user, Evidencia.Tipo.ANTECEDENTE)
        messages.success(request, "Tarea creada y asignada a tu cuenta." + (
            f" Se adjuntaron {len(antecedentes)} archivo(s) de antecedentes." if antecedentes else ""
        ))
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    url_tubo = reverse("gestion:compromiso_crear") if servicio_actividades.puede_crear_en_tubo(request.user) else ""
    supera_plazo = form.is_bound and form.has_error("fecha_limite", code="supera_corto_plazo")
    if supera_plazo and url_tubo:
        # Lo escrito se guarda en la sesión para precargar el tubo (sin teléfonos en la URL).
        request.session[servicio_actividades.CLAVE_PRECARGA] = servicio_actividades.precarga_desde_tarea(
            request.POST, request.user
        )
        url_tubo += "?precarga=tarea"
    calles = list(
        Tarea.objects.filter(sector_id=sector_funcionario_id).exclude(ubicacion="")
        .values_list("ubicacion", flat=True).distinct().order_by("ubicacion")[:300]
    )
    return render(request, "gestion/tarea_form.html", {
        "form": form, "roles": roles, "calles": calles, "url_tubo": url_tubo, "supera_plazo": supera_plazo,
        # Los archivos no viajan en la sesión al tubo (D-071, D-086): hay que volver a adjuntarlos allá.
        "adjuntos_no_traspasan": supera_plazo and bool(url_tubo) and bool(request.FILES.getlist("antecedentes")),
        "dias_max_corto_plazo": parametro("dias_max_corto_plazo", fecha=timezone.localdate()),
    })


@login_required
@require_POST
def tomar_tarea(request, pk):
    solo_roles(request.user, "profesional")
    sector_id = sector_id_de_usuario(request.user)
    if not sector_id:
        messages.error(request, "Tu cuenta no tiene un sector asignado. Contacta a administración.")
        return redirect("gestion:mis_tareas")

    asignada = Tarea.objects.filter(
        pk=pk,
        profesional__isnull=True,
        sector_id=sector_id,
        estado=Tarea.Estado.PENDIENTE,
        cumplida=False,
    ).update(profesional=request.user, estado=Tarea.Estado.EN_PROGRESO)

    if asignada:
        messages.success(request, "La tarea quedó asignada a tu cuenta.")
    else:
        messages.warning(request, "La tarea ya fue tomada o no está disponible para tu sector.")
    return redirect("gestion:mis_tareas")


@login_required
def detalle_tarea(request, pk):
    tarea = get_object_or_404(tareas_visibles(request.user), pk=pk)
    roles = roles_de(request.user)
    evidencias = tarea.evidencias.select_related("subida_por")
    return render(request, "gestion/tarea_detalle.html", {
        "roles": roles,
        "tarea": tarea,
        "evidencias": evidencias,
        "grupos_evidencia": servicio_evidencias.agrupar_tarea(evidencias),
        "puede_revisar": (
            bool(roles.intersection({"delegado", "coordinador", "admin"}))
            and tarea.delegado_id == request.user.pk
            and tarea.estado == Tarea.Estado.EN_REVISION
        ),
        "puede_derivar": (
            "profesional" in roles and tarea.profesional_id == request.user.pk and tarea.derivable
        ),
    })


@login_required
def subir_evidencia(request, pk):
    solo_roles(request.user, "profesional")
    tarea = get_object_or_404(Tarea, pk=pk, profesional=request.user)
    if tarea.cumplida or tarea.estado in (Tarea.Estado.EN_REVISION, Tarea.Estado.DERIVADA_TUBO):
        messages.info(request, "Esta tarea ya no admite más evidencia por ahora.")
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    form = EvidenciaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                servicio_evidencias.adjuntar_a_tarea(
                    tarea, form.cleaned_data["imagen"], request.user, Evidencia.Tipo.EJECUCION,
                    form.cleaned_data["descripcion"],
                )
                tarea.estado = "en_revision"
                tarea.save(update_fields=["estado"])
        except ValidationError as error:
            form.add_error("imagen", error)
        else:
            servicio_alertas.olvidar_conteo(tarea.delegado)  # la campana del revisor se actualiza al tiro (D-087)
            messages.success(request, "Evidencia enviada a la persona revisora.")
            return redirect("gestion:detalle_tarea", pk=tarea.pk)
    return render(request, "gestion/subir_evidencia.html",
                  {"form": form, "tarea": tarea, "roles": roles_de(request.user)})


@login_required
def revisar_tarea(request, pk):
    solo_roles(request.user, "delegado", "coordinador", "admin")
    tarea = get_object_or_404(Tarea, pk=pk, delegado=request.user, estado="en_revision")
    if request.method == "POST":
        try:
            mensaje = servicio_gestiones.revisar_tarea(
                tarea, request.user, request.POST.get("accion"),
                request.POST.get("observaciones", "").strip(),
            )
        except ValidationError as error:
            for texto in error.messages:
                messages.error(request, texto)
        else:
            servicio_alertas.olvidar_conteo(request.user)
            messages.success(request, mensaje)
            return redirect("gestion:detalle_tarea", pk=tarea.pk)
    return render(request, "gestion/revisar_tarea.html", {
        "roles": roles_de(request.user),
        "tarea": tarea,
        "evidencias": tarea.evidencias.all(),
        "grupos_evidencia": servicio_evidencias.agrupar_tarea(tarea.evidencias.select_related("subida_por")),
    })


@login_required
def panel_cumplimiento(request):
    solo_roles(request.user, "coordinador", "admin")
    todas = tareas_visibles(request.user).prefetch_related("evidencias")
    # Las derivadas al tubo se siguen allá: no cuentan como pendientes ni en el porcentaje (D-072).
    tareas = todas.exclude(estado=Tarea.Estado.DERIVADA_TUBO)
    total = tareas.count()
    porcentaje = round(100 * tareas.filter(cumplida=True).count() / total) if total else 0
    return render(request, "gestion/panel_cumplimiento.html", {
        "roles": roles_de(request.user),
        "total": total,
        "porcentaje": porcentaje,
        "cumplidas": tareas.filter(cumplida=True),
        "en_revision": tareas.filter(estado="en_revision"),
        "pendientes": tareas.filter(estado__in=Tarea.ESTADOS_PENDIENTES),
        "derivadas": todas.filter(estado=Tarea.Estado.DERIVADA_TUBO).select_related("compromiso"),
    })
