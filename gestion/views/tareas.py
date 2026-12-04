from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import EvidenciaForm, TareaForm
from ..models import Funcionario, PerfilUsuario, Tarea
from ..permissions import roles_de, sector_id_de_usuario


def tareas_visibles(user):
    """Cada rol ve solo lo que le corresponde (se combinan si tiene varios)."""
    roles = roles_de(user)
    if "admin" in roles:
        return Tarea.objects.all()
    condiciones = Q(pk__in=[])
    if "coordinador" in roles:
        condiciones |= Q(creada_por=user) | Q(delegado=user)
    if "delegado" in roles:
        condiciones |= Q(delegado=user)
    if "profesional" in roles:
        condiciones |= Q(profesional=user)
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
    tareas = tareas_visibles(request.user)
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
        "pendientes": tareas.filter(
            estado__in=["pendiente", "en_progreso", "rechazada", "mas_antecedentes"]
        ).count(),
        "por_revisar": tareas.filter(estado="en_revision").count(),
        "cumplidas": tareas.filter(cumplida=True).count(),
    })


@login_required
def crear_tarea(request):
    roles = roles_de(request.user)
    es_funcionario = "profesional" in roles and not roles.intersection({"coordinador", "admin"})
    solo_roles(request.user, "coordinador", "admin", "profesional")
    sector_funcionario_id = sector_id_de_usuario(request.user) if es_funcionario else None
    if es_funcionario and not sector_funcionario_id:
        messages.error(request, "Tu cuenta no tiene un sector asignado. Contacta a administración.")
        return redirect("gestion:mis_tareas")

    form = TareaForm(request.POST or None, funcionario=request.user if es_funcionario else None)
    if request.method == "POST" and form.is_valid():
        tarea = form.save(commit=False)
        tarea.creada_por = request.user
        if es_funcionario:
            tarea.sector_id = sector_funcionario_id
            tarea.profesional = request.user
        tarea.save()
        if es_funcionario:
            messages.success(request, "Tarea creada y asignada a tu cuenta.")
        elif tarea.profesional_id:
            messages.success(request, "Tarea creada y asignada al funcionario seleccionado.")
        else:
            messages.success(request, "Tarea publicada como disponible para funcionarios del sector.")
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    calles = {}
    for sector_id, calle in (
        Tarea.objects.exclude(ubicacion="").exclude(sector__isnull=True)
        .values_list("sector_id", "ubicacion").distinct().order_by("ubicacion")
    ):
        calles.setdefault(str(sector_id), []).append(calle)
    por_sector = {}
    usuarios_con_sector = set()
    for usuario_id, sector_id in PerfilUsuario.objects.exclude(sector__isnull=True).values_list("usuario_id", "sector_id"):
        por_sector.setdefault(str(sector_id), []).append(usuario_id)
        usuarios_con_sector.add(usuario_id)
    for usuario_id, sector_id in Funcionario.objects.exclude(delegacion__isnull=True).values_list("usuario_id", "delegacion_id"):
        if usuario_id not in usuarios_con_sector:
            por_sector.setdefault(str(sector_id), []).append(usuario_id)
    return render(request, "gestion/tarea_form.html", {
        "form": form, "roles": roles, "es_funcionario": es_funcionario, "calles_por_sector": calles,
        "profesionales_por_sector": por_sector,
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
    return render(request, "gestion/tarea_detalle.html", {
        "roles": roles,
        "tarea": tarea,
        "evidencias": tarea.evidencias.all(),
        "puede_revisar": (
            bool(roles.intersection({"delegado", "coordinador", "admin"}))
            and tarea.delegado_id == request.user.pk
            and tarea.estado == Tarea.Estado.EN_REVISION
        ),
    })


@login_required
def subir_evidencia(request, pk):
    solo_roles(request.user, "profesional")
    tarea = get_object_or_404(Tarea, pk=pk, profesional=request.user)
    if tarea.cumplida or tarea.estado == "en_revision":
        messages.info(request, "Esta tarea ya no admite más evidencia por ahora.")
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    form = EvidenciaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        ev = form.save(commit=False)
        ev.tarea, ev.subida_por, ev.tipo = tarea, request.user, "ejecucion"
        ev.save()
        tarea.estado = "en_revision"
        tarea.save(update_fields=["estado"])
        messages.success(request, "Evidencia enviada a la persona revisora.")
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    return render(request, "gestion/subir_evidencia.html",
                  {"form": form, "tarea": tarea, "roles": roles_de(request.user)})


@login_required
def revisar_tarea(request, pk):
    solo_roles(request.user, "delegado", "coordinador", "admin")
    tarea = get_object_or_404(Tarea, pk=pk, delegado=request.user, estado="en_revision")
    if request.method == "POST":
        accion = request.POST.get("accion")
        observaciones = request.POST.get("observaciones", "").strip()
        if accion not in ("aprobar", "rechazar", "antecedentes"):
            messages.error(request, "Acción no válida.")
        elif accion != "aprobar" and not observaciones:
            messages.error(request, "Explica al profesional qué debe corregir o qué antecedentes faltan.")
        else:
            if accion == "aprobar":
                tarea.estado = Tarea.Estado.APROBADA
                tarea.cumplida = True
                tarea.validada_por = request.user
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
            messages.success(request, mensaje)
            return redirect("gestion:detalle_tarea", pk=tarea.pk)
    return render(request, "gestion/revisar_tarea.html", {
        "roles": roles_de(request.user),
        "tarea": tarea,
        "evidencias": tarea.evidencias.all(),
    })


@login_required
def panel_cumplimiento(request):
    solo_roles(request.user, "coordinador", "admin")
    tareas = tareas_visibles(request.user).prefetch_related("evidencias")
    total = tareas.count()
    porcentaje = round(100 * tareas.filter(cumplida=True).count() / total) if total else 0
    return render(request, "gestion/panel_cumplimiento.html", {
        "roles": roles_de(request.user),
        "total": total,
        "porcentaje": porcentaje,
        "cumplidas": tareas.filter(cumplida=True),
        "en_revision": tareas.filter(estado="en_revision"),
        "pendientes": tareas.filter(
            estado__in=["pendiente", "en_progreso", "rechazada", "mas_antecedentes"]
        ),
    })
