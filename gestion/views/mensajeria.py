"""Mensajes del delegado (fase 7): redactar, bandeja del funcionario, enviados y acuses de lectura."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from gestion.forms import MensajeDelegadoForm
from gestion.models import Funcionario, LecturaMensaje, MensajeDelegado
from gestion.services import alertas as servicio_alertas
from gestion.services import mensajeria
from gestion.services.mensajeria import PLANTILLAS


def _perfil(user):
    return Funcionario.objects.filter(usuario=user, activo=True).first()


@login_required
def mensajes(request):
    perfil = _perfil(request.user)
    puede_enviar = mensajeria.puede_enviar(request.user)
    if perfil is None and not puede_enviar:
        raise PermissionDenied("Tu cuenta no recibe ni envía mensajes.")
    return render(request, "gestion/mensajes.html", {
        "recibidos": mensajeria.bandeja(perfil)[:100] if perfil else None,
        "enviados": mensajeria.enviados(request.user)[:100] if puede_enviar else None,
        "puede_enviar": puede_enviar,
    })


@login_required
@require_http_methods(["GET", "POST"])
def mensaje_nuevo(request):
    if not mensajeria.puede_enviar(request.user):
        raise PermissionDenied("Solo delegados y coordinación envían mensajes.")
    form = MensajeDelegadoForm(request.POST or None, user=request.user,
                               initial={"destino": request.GET.get("destino", "")})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        mensaje = mensajeria.enviar(
            request.user, asunto=d["asunto"], cuerpo=d["cuerpo"], prioridad=d["prioridad"],
            delegacion=d["delegacion"], destinatario=d["destinatario"], plantilla=d.get("plantilla") or "",
            request=request,
        )
        for lectura in mensaje.lecturas.select_related("funcionario__usuario"):
            if lectura.funcionario.usuario_id:
                servicio_alertas.olvidar_conteo(lectura.funcionario.usuario)
        n = mensaje.lecturas.count()
        messages.success(request, f"Mensaje enviado a {n} funcionario{'s' if n != 1 else ''}.")
        return redirect("gestion:mensaje_detalle", pk=mensaje.pk)
    return render(request, "gestion/mensaje_nuevo.html", {
        "form": form, "plantillas": {k: {"asunto": a, "cuerpo": c} for k, (a, c) in PLANTILLAS.items()},
    })


@login_required
def mensaje_detalle(request, pk):
    mensaje = get_object_or_404(MensajeDelegado.objects.select_related("autor", "delegacion", "destinatario"), pk=pk)
    perfil = _perfil(request.user)
    lectura = LecturaMensaje.objects.filter(mensaje=mensaje, funcionario=perfil).first() if perfil else None
    ver_acuses = mensajeria.puede_ver_acuses(request.user, mensaje)
    if lectura is None and not ver_acuses:
        raise Http404("Mensaje no encontrado.")
    if lectura is not None and lectura.leido_en is None:
        mensajeria.marcar_leido(lectura)
        servicio_alertas.olvidar_conteo(request.user)
    acuses = mensaje.lecturas.select_related("funcionario") if ver_acuses else None
    return render(request, "gestion/mensaje_detalle.html", {
        "mensaje": mensaje, "acuses": acuses, "lectura": lectura,
        "leidos": sum(1 for a in acuses if a.leido_en) if acuses is not None else None,
    })
