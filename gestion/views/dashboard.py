from decimal import Decimal
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from gestion.forms import AusenciaForm, GestionForm
from gestion.models import (
    Ausencia, Delegacion, Funcionario, Gestion, Indicador, Servicio,
)
from gestion.services import calculos
from gestion.services import gestiones as servicio_gestiones
from gestion.services.periodos import periodo_vigente
from gestion.permissions import (
    es_solo_lectura, funcionarios_visibles, roles_de, usuario_es_admin, usuario_tiene_acceso_sgr,
)


def sgr_access_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not usuario_tiene_acceso_sgr(request.user):
            if roles_de(request.user):
                return redirect("gestion:mis_tareas")
            return HttpResponseForbidden("Tu cuenta no tiene un perfil habilitado para el SGR.")
        return view_func(request, *args, **kwargs)

    return login_required(wrapped)


def sgr_required(view_func):
    return require_GET(sgr_access_required(view_func))


@sgr_required
def dashboard(request):
    visible_staff = funcionarios_visibles(request.user).filter(activo=True)
    is_admin = usuario_es_admin(request.user)
    if is_admin:
        delegaciones = Delegacion.objects.filter(activo=True)
    else:
        delegation_ids = visible_staff.values_list("delegacion_id", flat=True).distinct()
        delegaciones = Delegacion.objects.filter(activo=True, pk__in=delegation_ids)

    selected_id = _int_or_none(request.GET.get("delegacion"))
    selected_delegation = delegaciones.filter(pk=selected_id).first() if selected_id else None
    if selected_delegation is None and delegaciones.count() == 1:
        selected_delegation = delegaciones.first()

    staff = visible_staff.filter(delegacion=selected_delegation) if selected_delegation else visible_staff
    active_indicators = Indicador.objects.filter(activo=True, cargo__funcionarios__in=staff).distinct()
    cargo_ids = staff.values_list("cargo_id", flat=True).distinct()
    return render(
        request,
        "gestion/dashboard.html",
        {
            "es_administrador": is_admin,
            "delegaciones": delegaciones,
            "delegacion_actual": selected_delegation,
            "funcionarios": staff,
            "cantidad_funcionarios": staff.count(),
            "cantidad_delegaciones": 1 if selected_delegation else delegaciones.count(),
            "cantidad_indicadores": active_indicators.count(),
            "cantidad_servicios": Servicio.objects.filter(activo=True).count(),
            "ponderador_total": sum(
                (Indicador.porcentaje_ponderadores(cargo_id) for cargo_id in cargo_ids),
                start=Decimal("0.00"),
            ),
            "fecha_consulta": timezone.localdate(),
        },
    )


@sgr_required
def ficha(request):
    funcionarios = funcionarios_visibles(request.user).filter(activo=True)
    selected_id = _int_or_none(request.GET.get("funcionario"))
    funcionario = funcionarios.filter(pk=selected_id).first() if selected_id else None
    if funcionario is None:
        funcionario = funcionarios.first()
    indicadores = (
        Indicador.objects.filter(cargo=funcionario.cargo, activo=True)
        if funcionario
        else Indicador.objects.none()
    )
    actividades = (
        Gestion.objects.filter(funcionario=funcionario).select_related("indicador__cargo", "organizacion")
        if funcionario
        else Gestion.objects.none()
    )
    return render(
        request,
        "gestion/ficha_funcionario.html",
        {
            "funcionario": funcionario,
            "funcionarios": funcionarios,
            "indicadores": indicadores,
            "ponderador_total": Indicador.porcentaje_ponderadores(funcionario.cargo_id) if funcionario else Decimal("0.00"),
            "actividades": actividades,
        },
    )


@sgr_access_required
def semaforo(request):
    staff = funcionarios_visibles(request.user).filter(activo=True)
    today = timezone.localdate()
    periodo = periodo_vigente(today)
    is_delegate = request.user.groups.filter(name="DELEGADO").exists()
    profile = _profile(request.user)
    ausencia_form = None

    if request.method == "POST":
        if not is_delegate or profile is None:
            return HttpResponseForbidden("Solo el delegado puede ingresar ausencias para su delegación.")
        ausencia_form = AusenciaForm(request.POST, delegacion=profile.delegacion)
        if ausencia_form.is_valid():
            ausencia = ausencia_form.save(commit=False)
            ausencia.ingresado_por = request.user
            ausencia.full_clean()
            ausencia.save()
            messages.success(request, "Ausencia ingresada; las metas del período fueron ajustadas.")
            return redirect("gestion:semaforo")

    if is_delegate and profile:
        staff = staff.filter(delegacion=profile.delegacion)
        ausencia_form = ausencia_form or AusenciaForm(delegacion=profile.delegacion)
    else:
        staff = staff.none() if not usuario_es_admin(request.user) else staff

    personas = list(staff.select_related("cargo", "usuario"))
    rows, filas_funcionario, absences = [], [], Ausencia.objects.none()
    if periodo is not None:
        por_indicador = {}
        for persona in personas:
            for fila in calculos.filas_funcionario(persona, periodo, hoy=today):
                filas_funcionario.append({
                    "funcionario": persona,
                    "indicador": fila["indicador_periodo"],
                    "meta": fila["meta_ajustada"],
                    "propia": fila["meta_propia"],
                    "avance": fila["avance"],
                    "porcentaje": fila["cumplimiento_pct"],
                })
                acumulado = por_indicador.setdefault(
                    fila["indicador_periodo"].pk,
                    {"indicador": fila["indicador_periodo"], "meta_ajustada": 0, "acciones": 0},
                )
                acumulado["meta_ajustada"] += fila["meta_ajustada"]
                acumulado["acciones"] += fila["avance"]
        for acumulado in por_indicador.values():
            avance = calculos.cumplimiento_item(
                acumulado["acciones"], acumulado["meta_ajustada"], periodo.tope_item_pct
            )
            acumulado["avance"] = avance
            acumulado["puntaje"] = calculos.ponderado_item(acumulado["indicador"].ponderador, avance)
            rows.append(acumulado)
        rows.sort(key=lambda r: (r["indicador"].cargo.nombre, r["indicador"].nombre))
        absences = (
            Ausencia.objects.filter(
                funcionario__in=staff,
                fecha_hasta__gte=periodo.fecha_inicio,
                fecha_desde__lte=periodo.fecha_termino,
            )
            .select_related("funcionario")
            .order_by("-fecha_desde")
        )

    return render(
        request,
        "gestion/semaforo.html",
        {
            "periodo": periodo,
            "filas": rows,
            "cantidad_indicadores": len(rows),
            "total_acciones_validas": sum(row["acciones"] for row in rows),
            "cantidad_funcionarios": len(personas),
            "ausencia_form": ausencia_form,
            "puede_ingresar_ausencia": is_delegate and profile is not None,
            "ausencias": absences,
            "trimestre_desde": periodo.fecha_inicio if periodo else None,
            "trimestre_hasta": periodo.fecha_termino if periodo else None,
            "filas_funcionario": filas_funcionario,
        },
    )


@sgr_required
def resumen(request):
    staff = funcionarios_visibles(request.user).filter(activo=True)
    delegation_ids = staff.values_list("delegacion_id", flat=True).distinct()
    delegaciones = Delegacion.objects.filter(activo=True, pk__in=delegation_ids)
    rows = []
    for delegation in delegaciones:
        delegation_staff = staff.filter(delegacion=delegation)
        rows.append(
            {
                "delegacion": delegation,
                "cantidad_funcionarios": delegation_staff.count(),
                "cantidad_indicadores": Indicador.objects.filter(
                    activo=True, cargo__funcionarios__in=delegation_staff
                ).distinct().count(),
            }
        )
    cargo_ids = staff.values_list("cargo_id", flat=True).distinct()
    return render(
        request,
        "gestion/resumen.html",
        {
            "filas": rows,
            "cantidad_delegaciones": len(rows),
            "cantidad_funcionarios": staff.count(),
            "cantidad_indicadores": Indicador.objects.filter(activo=True, cargo_id__in=cargo_ids).distinct().count(),
            "cantidad_servicios": Servicio.objects.filter(activo=True).count(),
        },
    )


def _profile(user):
    try:
        return user.perfil_sgr
    except Funcionario.DoesNotExist:
        return None


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@sgr_access_required
def registrar_gestion(request):
    if es_solo_lectura(request.user):
        return HttpResponseForbidden("Tu perfil de consulta es de solo lectura.")
    try:
        funcionario = request.user.perfil_sgr
    except Funcionario.DoesNotExist:
        return HttpResponseForbidden("Tu cuenta no tiene un perfil de funcionario activo.")
    if not funcionario.activo:
        return HttpResponseForbidden("El perfil de funcionario está inactivo.")

    if request.method == "POST":
        form = GestionForm(request.POST, request.FILES, funcionario=funcionario)
        if form.is_valid():
            gestion = servicio_gestiones.registrar(form.save(commit=False), request.user, request=request)
            messages.success(
                request,
                f"Gestión registrada con el código {gestion.codigo_evidencia}. Sumará avance cuando "
                "sea aprobada por la persona verificadora.",
            )
            if gestion.ingreso_a_tubo:
                messages.info(request, "Completa los datos del compromiso para ingresarlo al tubo.")
                return redirect(f"{reverse('gestion:compromiso_crear')}?gestion={gestion.pk}")
            return redirect("gestion:gestion_detalle", pk=gestion.pk)
    else:
        form = GestionForm(funcionario=funcionario)
    return render(request, "gestion/registrar_gestion.html", {"form": form, "funcionario": funcionario})
