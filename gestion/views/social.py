"""Atención social: casos y sus gestiones (máximo 3). La lógica vive en services/social.py."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from gestion.forms import CasoSocialForm, GestionCasoForm
from gestion.models import Funcionario, GestionCaso, TipoAtencion
from gestion.permissions import usuario_tiene_acceso_sgr
from gestion.services import social as servicio


def _exigir_acceso(user):
    if not usuario_tiene_acceso_sgr(user):
        raise PermissionDenied


def _errores(form, error):
    for texto in error.messages:
        form.add_error(None, texto)


@login_required
def casos_lista(request):
    _exigir_acceso(request.user)
    casos = servicio.casos_visibles(request.user).prefetch_related("gestiones_caso")
    tipo = request.GET.get("tipo", "")
    if tipo.isdigit():
        casos = casos.filter(tipo_id=int(tipo))
    if request.GET.get("visita") == "1":
        casos = casos.filter(requiere_visita=True)
    texto = request.GET.get("q", "").strip()
    if texto:
        casos = casos.filter(usuario_nombre__icontains=texto)
    casos = list(casos[:300])
    for caso in casos:
        caso.identificador_visible = servicio.identificador_para(request.user, caso)
    return render(request, "gestion/casos_lista.html", {
        "casos": casos,
        "tipos": TipoAtencion.objects.filter(activo=True),
        "filtro_tipo": tipo,
        "filtro_visita": request.GET.get("visita") == "1",
        "filtro_q": texto,
        "puede_crear": servicio.puede_crear(request.user),
    })


@login_required
def caso_crear(request):
    _exigir_acceso(request.user)
    if not servicio.puede_crear(request.user):
        raise PermissionDenied
    funcionarios = servicio.funcionarios_asignables(request.user)
    inicial = {"fecha_ingreso": timezone.localdate()}
    try:
        inicial["funcionario"] = request.user.perfil_sgr.pk
    except Funcionario.DoesNotExist:
        pass
    form = CasoSocialForm(request.POST or None, initial=inicial, funcionarios=funcionarios)
    if request.method == "POST" and form.is_valid():
        try:
            caso = servicio.crear_caso(form.save(commit=False), request.user, request=request)
        except ValidationError as error:
            _errores(form, error)
        else:
            messages.success(request, f"Caso social N° {caso.pk} registrado.")
            if caso.ingreso_a_tubo:
                messages.info(request, "Completa los datos del compromiso para ingresarlo al tubo.")
                return redirect(f"{reverse('gestion:compromiso_crear')}?caso={caso.pk}")
            return redirect("gestion:caso_detalle", pk=caso.pk)
    return render(request, "gestion/caso_form.html", {"form": form, "caso": None})


@login_required
def caso_detalle(request, pk):
    _exigir_acceso(request.user)
    caso = get_object_or_404(servicio.casos_visibles(request.user), pk=pk)
    gestiones = caso.gestiones_caso.select_related("gestion__indicador")
    puede_editar = servicio.puede_editar(request.user, caso)
    return render(request, "gestion/caso_detalle.html", {
        "caso": caso,
        "gestiones": gestiones,
        "identificador": servicio.identificador_para(request.user, caso),
        "puede_editar": puede_editar,
        "puede_agregar": puede_editar and gestiones.count() < GestionCaso.MAXIMO_POR_CASO,
        "maximo": GestionCaso.MAXIMO_POR_CASO,
    })


@login_required
def caso_editar(request, pk):
    _exigir_acceso(request.user)
    caso = get_object_or_404(servicio.casos_visibles(request.user), pk=pk)
    if not servicio.puede_editar(request.user, caso):
        raise PermissionDenied
    form = CasoSocialForm(
        request.POST or None, instance=caso, funcionarios=servicio.funcionarios_asignables(request.user),
        mostrar_identificador=servicio.puede_ver_identificador(request.user, caso),
    )
    if request.method == "POST" and form.is_valid():
        try:
            servicio.actualizar_caso(form.save(commit=False), request.user, request=request)
        except ValidationError as error:
            _errores(form, error)
        else:
            messages.success(request, "Caso actualizado.")
            return redirect("gestion:caso_detalle", pk=caso.pk)
    return render(request, "gestion/caso_form.html", {"form": form, "caso": caso})


@login_required
def gestion_caso_crear(request, pk):
    _exigir_acceso(request.user)
    caso = get_object_or_404(servicio.casos_visibles(request.user), pk=pk)
    if not servicio.puede_editar(request.user, caso):
        raise PermissionDenied
    form = GestionCasoForm(request.POST or None, cargo=caso.funcionario.cargo)
    if request.method == "POST" and form.is_valid():
        try:
            gc = servicio.agregar_gestion(
                caso, form.save(commit=False), request.user, indicador=form.cleaned_data.get("indicador"),
                request=request,
            )
        except ValidationError as error:
            _errores(form, error)
        else:
            texto = f"Gestión {gc.orden} de {GestionCaso.MAXIMO_POR_CASO} registrada."
            if gc.gestion_id:
                texto += f" Se generó la gestión {gc.gestion.codigo_evidencia}, pendiente de validación."
            messages.success(request, texto)
            return redirect("gestion:caso_detalle", pk=caso.pk)
    return render(request, "gestion/gestion_caso_form.html", {"form": form, "caso": caso, "gestion_caso": None})


@login_required
def gestion_caso_editar(request, pk, orden):
    _exigir_acceso(request.user)
    caso = get_object_or_404(servicio.casos_visibles(request.user), pk=pk)
    gestion_caso = get_object_or_404(GestionCaso.objects.select_related("gestion"), caso=caso, orden=orden)
    if not servicio.puede_editar(request.user, caso):
        raise PermissionDenied
    form = GestionCasoForm(request.POST or None, instance=gestion_caso, cargo=caso.funcionario.cargo)
    if request.method == "POST" and form.is_valid():
        try:
            servicio.actualizar_gestion(
                form.save(commit=False), request.user, indicador=form.cleaned_data.get("indicador"), request=request,
            )
        except ValidationError as error:
            _errores(form, error)
        else:
            messages.success(request, f"Gestión {orden} del caso actualizada.")
            return redirect("gestion:caso_detalle", pk=caso.pk)
    return render(request, "gestion/gestion_caso_form.html", {
        "form": form, "caso": caso, "gestion_caso": gestion_caso,
    })
