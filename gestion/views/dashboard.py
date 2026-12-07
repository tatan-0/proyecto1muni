from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseForbidden, JsonResponse
from django.utils.dateparse import parse_date
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from gestion.forms import AusenciaForm, GestionForm
from gestion.models import (
    Ausencia, Compromiso, Delegacion, Funcionario, Gestion, Indicador, PeriodoMedicion, Tarea,
)
from gestion.services import analisis as servicio_analisis
from gestion.services import calculos
from gestion.services import graficos as servicio_graficos
from gestion.services import mensajes as servicio_mensajes
from gestion.services import panel as servicio_panel
from gestion.services import gestiones as servicio_gestiones
from gestion.services import alertas as alertas_servicio
from gestion.services import resumen as servicio_resumen
from gestion.services import tubo as servicio_tubo
from gestion.services.ajustes import alerta_rrhh, puede_ingresar_ajustes
from gestion.services.auditoria import auditar, instantanea
from gestion.services.periodos import periodo_vigente
from gestion.permissions import (
    es_solo_lectura, funcionarios_visibles, puede_verificar, roles_de, usuario_es_admin,
    usuario_tiene_acceso_sgr,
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


def _periodo_seleccionado(request):
    """Período pedido en ?periodo= o el vigente; si no hay, el más reciente. Devuelve (periodo, hoy de cálculo)."""
    hoy = timezone.localdate()
    periodo = None
    if (periodo_id := _int_or_none(request.GET.get("periodo"))):
        periodo = PeriodoMedicion.objects.filter(pk=periodo_id).first()
    periodo = periodo or periodo_vigente(hoy) or PeriodoMedicion.objects.filter(fecha_inicio__lte=hoy).first()
    if periodo is None:
        return None, hoy
    return periodo, min(hoy, periodo.fecha_termino)


def _es_global(user):
    return bool(roles_de(user) & {"admin", "coordinador"})


@sgr_required
def dashboard(request):
    user = request.user
    roles = roles_de(user)
    es_global = _es_global(user)
    visible_staff = funcionarios_visibles(user).filter(activo=True)
    delegaciones = Delegacion.objects.filter(activo=True)
    if not es_global:
        delegaciones = delegaciones.filter(pk__in=visible_staff.values("delegacion_id"))
    periodo, hoy = _periodo_seleccionado(request)
    contexto = {
        "es_administrador": usuario_es_admin(user),
        "es_global": es_global,
        "periodo": periodo,
        "hoy": hoy,
        "delegaciones": delegaciones,
        "funcionarios": visible_staff,
        "cantidad_funcionarios": visible_staff.count(),
        "cantidad_delegaciones": delegaciones.count(),
        "cantidad_indicadores": Indicador.objects.filter(activo=True, cargo__funcionarios__in=visible_staff).distinct().count(),
        "fecha_consulta": timezone.localdate(),
        "alertas": alertas_servicio.alertas_para(user, hoy=timezone.localdate()),
        "puede_marcar_alertas": alertas_servicio.puede_marcar(user),
    }
    perfil = _profile(user)
    if perfil is not None and "profesional" in roles:
        contexto["mi_resultado"] = calculos.resultado_funcionario(perfil, periodo, hoy=hoy) if periodo else None
        contexto["mi_perfil"] = perfil
        contexto["panel"] = (
            servicio_panel.panel_metas(perfil, periodo, hoy, resultado=contexto["mi_resultado"]) if periodo else None
        )
        contexto["graficos"] = (
            servicio_graficos.graficos_funcionario(perfil, periodo, hoy, contexto["mi_resultado"]) if periodo else None
        )
        contexto["analisis"] = (
            servicio_analisis.datos_funcionario(perfil, periodo, hoy, contexto["mi_resultado"]) if periodo else None
        )
        contexto["por_corregir"] = Gestion.objects.filter(
            funcionario=perfil, estado_validacion__in=(Gestion.EstadoValidacion.RECHAZADA, Gestion.EstadoValidacion.CORRECCION)
        )
        contexto["mis_compromisos"] = Compromiso.objects.filter(responsable=perfil).exclude(estado=Compromiso.Estado.REALIZADO).order_by("fecha_compromiso")[:10]
        contexto["mis_tareas_pendientes"] = Tarea.objects.filter(
            profesional=user, estado__in=("pendiente", "en_progreso", "rechazada", "mas_antecedentes")
        ).count()
    if puede_verificar(user):
        contexto["pendientes_validar"] = servicio_gestiones.bandeja_validacion(user).filter(
            estado_validacion=Gestion.EstadoValidacion.PENDIENTE
        ).count()
    if roles & {"delegado", "verificador", "consulta", "admin", "coordinador"}:
        contexto["vencidos"] = (
            servicio_tubo.compromisos_visibles(user).exclude(estado=Compromiso.Estado.REALIZADO)
            .filter(fecha_compromiso__lt=timezone.localdate()).select_related("responsable").order_by("fecha_compromiso")
        )
        if periodo and not es_global:
            contexto["rezagados"] = servicio_resumen.rezagados(visible_staff.select_related("cargo", "delegacion"), periodo, hoy)
    if es_global and periodo:
        filas = []
        for delegacion in delegaciones:
            equipo = visible_staff.filter(delegacion=delegacion).select_related("cargo", "delegacion")
            if not equipo.exists():
                continue
            r = servicio_resumen.resumen_delegacion(equipo, periodo, hoy)
            filas.append({"delegacion": delegacion, **{k: r[k] for k in ("promedio", "pct_tubo", "cumple_colectivo", "semaforos")},
                          "funcionarios": len(r["filas"])})
        contexto["por_delegacion"] = filas
        contexto["graficos_globales"] = servicio_graficos.graficos_globales(filas, visible_staff, periodo) if filas else None
    hora = timezone.localtime().hour
    saludo = "Buenos días" if 5 <= hora < 12 else "Buenas tardes" if 12 <= hora < 20 else "Buenas noches"
    nombre = user.first_name or user.get_username()
    contexto["saludo"] = f"{saludo}, {nombre}. Esto es lo que requiere tu atención hoy."
    return render(request, "gestion/dashboard.html", contexto)


@sgr_required
def ficha(request):
    funcionarios = funcionarios_visibles(request.user).filter(activo=True)
    selected_id = _int_or_none(request.GET.get("funcionario"))
    funcionario = funcionarios.filter(pk=selected_id).first() if selected_id else None
    if funcionario is None:
        funcionario = funcionarios.filter(usuario=request.user).first() or funcionarios.first()
    periodo, hoy = _periodo_seleccionado(request)
    resultado = None
    panel = None
    graficos = None
    analisis = None
    actividades = Gestion.objects.none()
    compromisos = Compromiso.objects.none()
    if funcionario:
        actividades = Gestion.objects.filter(funcionario=funcionario).select_related(
            "indicador__cargo", "organizacion", "funcionario"
        )
        compromisos = Compromiso.objects.filter(responsable=funcionario).select_related("area_apoyo")
        if periodo:
            resultado = calculos.resultado_funcionario(funcionario, periodo, hoy=hoy)
            panel = servicio_panel.panel_metas(funcionario, periodo, hoy, resultado=resultado)
            graficos = servicio_graficos.graficos_funcionario(funcionario, periodo, hoy, resultado)
            analisis = servicio_analisis.datos_funcionario(
                funcionario, periodo, hoy, resultado, propio=funcionario.usuario_id == request.user.pk
            )
            actividades = actividades.filter(fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino)
            compromisos = compromisos.filter(periodo=periodo)
    return render(
        request,
        "gestion/ficha_funcionario.html",
        {
            "funcionario": funcionario,
            "funcionarios": funcionarios,
            "periodo": periodo,
            "periodos": PeriodoMedicion.objects.all(),
            "resultado": resultado,
            "panel": panel,
            "graficos": graficos,
            "analisis": analisis,
            "es_propia": bool(funcionario) and funcionario.usuario_id == request.user.pk,
            "alerta_rrhh": bool(funcionario and periodo and alerta_rrhh(funcionario, periodo)),
            "actividades": actividades,
            "compromisos": compromisos,
            "puede_ingresar_ajustes": bool(funcionario) and puede_ingresar_ajustes(request.user, funcionario)
            and funcionario.usuario_id != request.user.pk,
            "hoy": hoy,
        },
    )


@sgr_required
def resumen(request):
    staff = funcionarios_visibles(request.user).filter(activo=True).select_related("cargo", "delegacion")
    delegaciones = Delegacion.objects.filter(activo=True, pk__in=staff.values("delegacion_id"))
    periodo, hoy = _periodo_seleccionado(request)
    delegacion_id = _int_or_none(request.GET.get("delegacion"))
    if delegacion_id is None and delegaciones.count() == 1:
        delegacion_id = delegaciones.first().pk
    delegacion = delegaciones.filter(pk=delegacion_id).first() if delegacion_id else None
    contexto = {
        "periodo": periodo,
        "periodos": PeriodoMedicion.objects.all(),
        "delegaciones": delegaciones,
        "delegacion": delegacion,
        "cantidad_delegaciones": delegaciones.count(),
        "cantidad_funcionarios": staff.count(),
        "filtros": request.GET.urlencode(),
        "hoy": hoy,
    }
    if periodo and delegacion:
        equipo = staff.filter(delegacion=delegacion)
        compromisos = Compromiso.objects.filter(delegacion=delegacion, periodo=periodo)
        contexto["resumen"] = servicio_resumen.resumen_delegacion(equipo, periodo, hoy, compromisos=compromisos)
        tubo = contexto["resumen"]["tubo"]
        contexto["mensaje_tubo"] = servicio_mensajes.mensaje_tubo(tubo["realizados"], tubo["total"], periodo.umbral_colectivo_pct)
        contexto["analisis_delegacion"] = servicio_analisis.datos_delegacion(contexto["resumen"], periodo, hoy)
        contexto["graficos_delegacion"] = servicio_graficos.graficos_delegacion(contexto["resumen"], compromisos, periodo, hoy)
    elif periodo:
        filas = []
        for d in delegaciones:
            r = servicio_resumen.resumen_delegacion(staff.filter(delegacion=d), periodo, hoy,
                                                    compromisos=Compromiso.objects.filter(delegacion=d, periodo=periodo))
            filas.append({"delegacion": d, **r})
        contexto["por_delegacion"] = filas
        contexto["graficos_globales"] = servicio_graficos.graficos_globales(filas, staff, periodo) if filas else None
    return render(request, "gestion/resumen.html", contexto)


@sgr_required
def resumen_cargos(request):
    if not _es_global(request.user):
        return HttpResponseForbidden("La vista global por cargos es para coordinación y administración.")
    periodo, hoy = _periodo_seleccionado(request)
    staff = funcionarios_visibles(request.user).filter(activo=True).select_related("cargo", "delegacion")
    if (delegacion_id := _int_or_none(request.GET.get("delegacion"))):
        staff = staff.filter(delegacion_id=delegacion_id)
    return render(request, "gestion/resumen_cargos.html", {
        "periodo": periodo,
        "periodos": PeriodoMedicion.objects.all(),
        "bloques": servicio_resumen.vista_por_cargos(staff, periodo, hoy) if periodo else [],
        "delegaciones": Delegacion.objects.filter(activo=True),
        "delegacion_id": delegacion_id,
    })


@sgr_required
def rezagados(request):
    if not (roles_de(request.user) & {"admin", "coordinador", "delegado", "verificador", "consulta"}):
        return HttpResponseForbidden("Esta vista es para delegación, verificación y coordinación.")
    periodo, hoy = _periodo_seleccionado(request)
    incluir_ambar = request.GET.get("ambar") == "1"
    staff = funcionarios_visibles(request.user).filter(activo=True).select_related("cargo", "delegacion")
    return render(request, "gestion/rezagados.html", {
        "periodo": periodo,
        "filas": servicio_resumen.rezagados(staff, periodo, hoy, incluir_ambar) if periodo else [],
        "incluir_ambar": incluir_ambar,
    })


@sgr_access_required
def semaforo(request):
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
            auditar(request.user, "crear", ausencia, despues=instantanea(ausencia), request=request)
            messages.success(request, "Ausencia ingresada; las metas y el objetivo al día fueron recalculados.")
            return redirect("gestion:semaforo")
    if is_delegate and profile:
        ausencia_form = ausencia_form or AusenciaForm(delegacion=profile.delegacion)

    staff = funcionarios_visibles(request.user).filter(activo=True)
    delegaciones = Delegacion.objects.filter(activo=True, pk__in=staff.values("delegacion_id"))
    delegacion_id = _int_or_none(request.GET.get("delegacion"))
    if delegacion_id:
        staff = staff.filter(delegacion_id=delegacion_id)
    personas = list(staff.select_related("cargo", "delegacion").order_by("delegacion__nombre", "nombre"))
    resultados = []
    if periodo is not None:
        resultados = [calculos.resultado_funcionario(p, periodo, hoy=today) for p in personas]
    conteo = {color: sum(1 for r in resultados if r["semaforo"] == color) for color in ("VERDE", "AMBAR", "ROJO")}
    absences = Ausencia.objects.none()
    if periodo is not None:
        absences = (
            Ausencia.objects.filter(
                funcionario__in=staff, fecha_hasta__gte=periodo.fecha_inicio, fecha_desde__lte=periodo.fecha_termino,
            ).select_related("funcionario").order_by("-fecha_desde")
        )
    return render(request, "gestion/semaforo.html", {
        "periodo": periodo,
        "hoy": today,
        "resultados": resultados,
        "conteo": conteo,
        "delegaciones": delegaciones if delegaciones.count() > 1 else None,
        "delegacion_id": delegacion_id,
        "ausencia_form": ausencia_form,
        "puede_ingresar_ausencia": is_delegate and profile is not None,
        "puede_ingresar_ajustes": puede_ingresar_ajustes(request.user),
        "ausencias": absences,
        "cantidad_funcionarios": len(personas),
    })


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
        form = GestionForm(funcionario=funcionario, initial={"fecha": timezone.localdate()})
    fecha = form["fecha"].value()
    fecha = parse_date(fecha) if isinstance(fecha, str) else fecha
    cupo = servicio_gestiones.cupo_diario(funcionario, fecha or timezone.localdate())
    return render(request, "gestion/registrar_gestion.html", {
        "form": form, "funcionario": funcionario, "cupo": cupo, "hoy": timezone.localdate(),
        "cupo_url": reverse("gestion:cupo_diario"),
    })


@login_required
@require_GET
def cupo_diario(request):
    """JSON con las gestiones del propio funcionario en una fecha frente al máximo diario (regla 3).

    Solo cuenta las del usuario que consulta: no recibe funcionario por parámetro.
    """
    try:
        funcionario = request.user.perfil_sgr
    except Funcionario.DoesNotExist:
        return JsonResponse({"error": "Tu cuenta no tiene un perfil de funcionario."}, status=403)
    if not funcionario.activo:
        return JsonResponse({"error": "El perfil de funcionario está inactivo."}, status=403)
    fecha = parse_date(request.GET.get("fecha") or "") if request.GET.get("fecha") else timezone.localdate()
    if fecha is None:
        return JsonResponse({"error": "Fecha inválida; usa el formato AAAA-MM-DD."}, status=400)
    cupo = servicio_gestiones.cupo_diario(funcionario, fecha)
    return JsonResponse({**cupo, "fecha": cupo["fecha"].isoformat()})
