"""Ingreso de felicitaciones y reclamos (solo delegado o coordinador, regla 8)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from gestion.forms import AjusteDesempenoForm
from gestion.permissions import funcionarios_visibles
from gestion.services import ajustes as servicio
from gestion.services.periodos import periodo_para_fecha


@login_required
def ajuste_crear(request):
    if not servicio.puede_ingresar_ajustes(request.user):
        raise PermissionDenied
    funcionarios = funcionarios_visibles(request.user).filter(activo=True).exclude(usuario=request.user)
    form = AjusteDesempenoForm(
        request.POST or None, request.FILES or None, funcionarios=funcionarios,
        initial={"funcionario": request.GET.get("funcionario"), "fecha": timezone.localdate()},
    )
    if request.method == "POST" and form.is_valid():
        ajuste = form.save(commit=False)
        ajuste.periodo = periodo_para_fecha(ajuste.fecha)
        try:
            if ajuste.periodo is None:
                raise ValidationError("No hay un período de medición que contenga esa fecha.")
            servicio.registrar(ajuste, request.user, request=request)
        except ValidationError as error:
            for texto in error.messages:
                form.add_error(None, texto)
        else:
            messages.success(request, f"{ajuste.get_tipo_display()} registrada para {ajuste.funcionario}.")
            return redirect(f"{reverse('gestion:ficha')}?funcionario={ajuste.funcionario_id}")
    return render(request, "gestion/ajuste_form.html", {"form": form})
