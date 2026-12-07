"""Punto de entrada único "Nueva actividad" y paso de una tarea al tubo (D-071, D-072)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from gestion.forms import PasarAlTuboForm
from gestion.models import Tarea
from gestion.permissions import roles_de
from gestion.services import actividades as servicio


@login_required
@require_GET
def nueva_actividad(request):
    return render(request, "gestion/nueva_actividad.html", {
        "opciones": servicio.opciones(request.user),
        "roles": roles_de(request.user),
    })


@login_required
def pasar_al_tubo(request, pk):
    tarea = get_object_or_404(Tarea.objects.select_related("sector", "compromiso"), pk=pk)
    if tarea.profesional_id != request.user.pk or "profesional" not in roles_de(request.user):
        raise PermissionDenied
    if tarea.compromiso_id:
        messages.info(request, f"Esta tarea ya pasó al tubo como compromiso N° {tarea.compromiso.numero}.")
        return redirect("gestion:compromiso_detalle", pk=tarea.compromiso_id)
    if not tarea.derivable:
        messages.error(request, "Esta tarea ya está en revisión o aprobada: no se puede pasar al tubo.")
        return redirect("gestion:detalle_tarea", pk=tarea.pk)
    iniciales = servicio.datos_iniciales_tubo(tarea)
    datos = None
    if request.method == "POST":
        # Un campo que no llega en el POST conserva el dato de la tarea; uno enviado vacío se rechaza.
        datos = request.POST.copy()
        for campo, valor in iniciales.items():
            if campo not in datos:
                datos[campo] = valor
    form = PasarAlTuboForm(datos, initial=iniciales)
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            compromiso, creado = servicio.pasar_al_tubo(
                tarea.pk, request.user, datos["fecha_compromiso"], datos["solicitante"],
                datos["telefono_solicitante"], datos["territorio"], request=request,
            )
        except ValidationError as error:
            for texto in error.messages:
                form.add_error(None, texto)
        else:
            if creado:
                messages.success(request, f"La tarea pasó al tubo como compromiso N° {compromiso.numero}.")
            return redirect("gestion:compromiso_detalle", pk=compromiso.pk)
    return render(request, "gestion/pasar_al_tubo.html", {"form": form, "tarea": tarea})
