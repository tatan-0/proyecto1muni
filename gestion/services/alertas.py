"""Alertas calculadas al cargar el dashboard, sin tareas en segundo plano (RF-037, HU-31)."""
from datetime import timedelta

from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone

from gestion.models import AlertaRevisada, Compromiso, Funcionario, Gestion
from gestion.periodos import fechas_habiles
from gestion.permissions import funcionarios_visibles, puede_registrar_gestiones, puede_verificar, roles_de
from gestion.services import calculos
from gestion.services.ajustes import alertas_rrhh
from gestion.services.periodos import periodo_vigente
from gestion.services.tubo import compromisos_visibles

SUPERVISION = {"admin", "coordinador", "delegado", "verificador"}
DECISIONES_PENDIENTES = {"tarea_por_revisar", "compromiso_por_aprobar"}


def _alerta(tipo, clave, motivo, responsable, fecha, url, gravedad="warning"):
    return {
        "tipo": tipo, "clave": f"{tipo}:{clave}", "motivo": motivo, "responsable": responsable,
        "fecha": fecha, "url": url, "gravedad": gravedad,
    }


def alertas_para(user, hoy=None, incluir_revisadas=False):
    hoy = hoy or timezone.localdate()
    periodo = periodo_vigente(hoy)
    roles = roles_de(user)
    supervisa = bool(roles & SUPERVISION)
    dias_venc = periodo.dias_alerta_vencimiento if periodo else 3
    dias_sin = periodo.dias_alerta_sin_ingreso if periodo else 5
    alertas = []

    compromisos = compromisos_visibles(user).vigentes().exclude(estado=Compromiso.Estado.REALIZADO)
    if not supervisa:
        compromisos = compromisos.filter(responsable__usuario=user)
    for c in compromisos.filter(fecha_compromiso__lt=hoy + timedelta(days=dias_venc)).select_related("responsable"):
        vencido = c.fecha_compromiso < hoy
        alertas.append(_alerta(
            "compromiso_vencido" if vencido else "compromiso_por_vencer", c.pk,
            f"Compromiso N° {c.numero} {'vencido' if vencido else 'próximo a vencer'}: {c.actividad_solicitud_problema[:60]}",
            c.responsable.nombre, c.fecha_compromiso, reverse("gestion:compromiso_detalle", args=[c.pk]),
            "error" if vencido else "warning",
        ))

    if periodo is not None and puede_registrar_gestiones(user):
        perfil = Funcionario.objects.filter(usuario=user, activo=True).select_related("cargo").first()
        if perfil is not None:
            alertas.extend(alertas_funcionario(perfil, periodo, hoy))
    perfil_msj = Funcionario.objects.filter(usuario=user, activo=True).first() if user.is_authenticated else None
    if perfil_msj is not None:
        alertas.extend(alertas_mensajes(perfil_msj))
    alertas.extend(alertas_revision_tareas(user, hoy, dias_venc))
    alertas.extend(alertas_aprobacion_tubo(user, hoy, dias_venc))

    if puede_verificar(user):
        from gestion.services.gestiones import bandeja_validacion

        limite = timezone.now() - timedelta(days=dias_venc)
        for g in bandeja_validacion(user).filter(
            estado_validacion=Gestion.EstadoValidacion.PENDIENTE, creado_en__lt=limite
        ).select_related("funcionario")[:50]:
            alertas.append(_alerta(
                "validacion_atrasada", g.pk, f"Evidencia {g.codigo_evidencia} pendiente de validar hace más de {dias_venc} días",
                g.funcionario.nombre, g.creado_en.date(), reverse("gestion:gestion_detalle", args=[g.pk]),
            ))

    if supervisa and periodo is not None:
        equipo = list(funcionarios_visibles(user).filter(activo=True).select_related("cargo", "delegacion"))
        ultimos = dict(
            Gestion.objects.filter(funcionario__in=equipo).values("funcionario_id")
            .annotate(u=Max("creado_en")).values_list("funcionario_id", "u")
        )
        rrhh = alertas_rrhh(equipo, periodo)
        for resultado in calculos.resultados_funcionarios(equipo, periodo, hoy=hoy):
            f = resultado["funcionario"]
            if not resultado["con_matriz"]:
                continue  # cargo sin matriz SGR: no tiene ítems que registrar ni avance que medir (D-050)
            ultimo = ultimos.get(f.pk)
            dias = (hoy - ultimo.date()).days if ultimo else None
            if dias is None or dias > dias_sin:
                alertas.append(_alerta(
                    "sin_ingresos", f"{f.pk}:{hoy:%Y%m%d}",
                    f"Sin ingresos hace más de {dias_sin} días" + ("" if dias is not None else " (nunca ha registrado)"),
                    f.nombre, ultimo.date() if ultimo else None, f"{reverse('gestion:ficha')}?funcionario={f.pk}",
                ))
            if resultado["semaforo"] == calculos.ROJO:
                alertas.append(_alerta(
                    "avance_bajo", f"{f.pk}:{periodo.pk}",
                    f"Avance {resultado['total']} % bajo lo esperado ({resultado['esperado']} %)",
                    f.nombre, hoy, f"{reverse('gestion:ficha')}?funcionario={f.pk}", "error",
                ))
            if f.pk in rrhh:
                alertas.append(_alerta(
                    "informar_rrhh", f"{f.pk}:{periodo.pk}", "Reclamos en dos períodos seguidos: informar a RRHH",
                    f.nombre, hoy, f"{reverse('gestion:ficha')}?funcionario={f.pk}", "error",
                ))
    if not incluir_revisadas:
        alertas = filtrar_revisadas(user, alertas)
        _recordar_conteo(user, hoy, len(alertas))  # la campana del menú no vuelve a calcularlas
    # Lo que espera una decisión de esta persona va primero: si no, queda bajo el tope de la lista (D-087, D-091).
    return sorted(alertas, key=lambda a: (
        a["tipo"] not in DECISIONES_PENDIENTES, a["gravedad"] != "error", str(a["fecha"] or ""),
    ))


def dias_habiles_sin_ingreso(funcionario, periodo, hoy):
    """Días hábiles seguidos, hacia atrás desde ayer, sin gestiones registradas (por fecha de realización).

    No cuentan los días de ausencia del funcionario ni los anteriores al inicio del período.
    Devuelve (días, última fecha con gestión o None).
    """
    desde = max(periodo.fecha_inicio, hoy - timedelta(days=60))
    ayer = hoy - timedelta(days=1)
    if ayer < desde:
        return 0, None
    habiles = sorted(fechas_habiles(desde, ayer), reverse=True)
    ausentes = calculos.dias_ausente(funcionario, desde, ayer)
    con_gestion = set(
        Gestion.objects.filter(funcionario=funcionario, fecha__gte=desde, fecha__lte=ayer).values_list("fecha", flat=True)
    )
    dias = 0
    for dia in habiles:
        if dia in ausentes:
            continue
        if dia in con_gestion:
            return dias, dia
        dias += 1
    return dias, max(con_gestion) if con_gestion else None


def alertas_funcionario(funcionario, periodo, hoy):
    """Alertas propias del funcionario: sin ingreso, cierre semanal (regla 4), proyección y fin de período."""
    from gestion.services import mensajes, panel as servicio_panel, series

    resultado = calculos.resultado_funcionario(funcionario, periodo, hoy=hoy)
    if not resultado["con_matriz"]:
        return []
    url_panel = reverse("gestion:dashboard")
    url_registrar = reverse("gestion:registrar_gestion")
    alertas = []

    if hoy.weekday() < 5 and periodo.contiene(hoy):
        dias, ultima = dias_habiles_sin_ingreso(funcionario, periodo, hoy)
        if dias:
            grave = dias >= periodo.dias_habiles_sin_ingreso
            motivo = ("Ayer (día hábil) no registraste gestiones." if dias == 1 else
                      f"Llevas {dias} días hábiles sin registrar gestiones.")
            motivo += f" Tu último registro es del {ultima:%d-%m-%Y}." if ultima else " Aún no registras gestiones en el período."
            alertas.append(_alerta("mi_sin_ingreso", f"{funcionario.pk}:{hoy:%Y%m%d}", motivo, funcionario.nombre,
                                   ultima, url_registrar, "error" if grave else "warning"))

    if hoy.weekday() == 0:
        lunes = hoy - timedelta(days=7)
        viernes = lunes + timedelta(days=4)
        n = Gestion.objects.filter(funcionario=funcionario, fecha__gte=lunes, fecha__lte=viernes).count()
        alertas.append(_alerta(
            "cierre_semanal", f"{funcionario.pk}:{hoy:%Y%m%d}",
            f"Hoy lunes es el último día para registrar gestiones de la semana del {lunes:%d-%m} al {viernes:%d-%m} "
            f"(regla 4). Registraste {n} {'gestión' if n == 1 else 'gestiones'} esa semana.",
            funcionario.nombre, hoy, url_registrar,
        ))

    proyeccion = series.proyeccion_cierre(resultado["total"], resultado["dias_transcurridos"], resultado["dias_disponibles"])
    restantes = servicio_panel.dias_restantes(resultado["dias_transcurridos"], resultado["dias_disponibles"])
    if (proyeccion is not None and proyeccion < calculos.CIEN
            and resultado["dias_transcurridos"] >= periodo.dias_minimos_proyeccion and restantes):
        m = mensajes.mensaje_proyeccion(resultado["total"], proyeccion, restantes)
        alertas.append(_alerta("proyeccion_baja", f"{funcionario.pk}:{periodo.pk}:{hoy:%Y%m%d}", m["texto"],
                               funcionario.nombre, hoy, url_panel, "error" if m["nivel"] == mensajes.ALERTA else "warning"))

    if 0 < restantes <= periodo.dias_aviso_fin_periodo and resultado["total"] < calculos.CIEN:
        alertas.append(_alerta(
            "fin_periodo", f"{funcionario.pk}:{periodo.pk}:{hoy:%Y%m%d}",
            f"Quedan {restantes} {'día hábil' if restantes == 1 else 'días hábiles'} para el cierre del período "
            f"({periodo.fecha_termino:%d-%m-%Y}) y llevas {mensajes._n(resultado['total'])} %. Revisa en tus metas qué ítems faltan.",
            funcionario.nombre, periodo.fecha_termino, url_panel,
        ))
    return alertas


def alertas_mensajes(funcionario):
    """Un aviso por mensaje del delegado sin leer; prioridad alta = urgente."""
    from gestion.models import LecturaMensaje, MensajeDelegado

    return [
        _alerta(
            "mensaje_nuevo", l.mensaje_id,
            f"Mensaje nuevo de {l.mensaje.autor.get_full_name() or l.mensaje.autor.get_username()}: {l.mensaje.asunto}",
            funcionario.nombre, l.mensaje.creado_en.date(), reverse("gestion:mensaje_detalle", args=[l.mensaje_id]),
            "error" if l.mensaje.prioridad == MensajeDelegado.Prioridad.ALTA else "warning",
        )
        for l in LecturaMensaje.objects.filter(funcionario=funcionario, leido_en__isnull=True).select_related("mensaje__autor")[:20]
    ]


def alertas_revision_tareas(user, hoy, dias_atraso):
    """Un aviso por tarea que espera la revisión de esta persona (D-087).

    La clave lleva la hora del último envío de evidencia: si la tarea se devuelve y el funcionario la
    reenvía, el aviso vuelve a aparecer aunque el anterior se haya marcado como revisado.
    """
    from gestion.models import Evidencia, Tarea

    if not getattr(user, "is_authenticated", False):
        return []
    tareas = (
        Tarea.objects.filter(delegado=user, estado=Tarea.Estado.EN_REVISION)
        .select_related("profesional")
        .annotate(enviada_en=Max("evidencias__subida_en", filter=Q(evidencias__tipo=Evidencia.Tipo.EJECUCION)))
        .order_by("enviada_en")[:50]
    )
    alertas = []
    for t in tareas:
        enviada = timezone.localtime(t.enviada_en).date() if t.enviada_en else None
        atrasada = enviada is not None and (hoy - enviada).days > dias_atraso
        quien = t.profesional.get_full_name() or t.profesional.get_username() if t.profesional_id else "—"
        alertas.append(_alerta(
            "tarea_por_revisar", f"{t.pk}:{t.enviada_en:%Y%m%d%H%M%S%f}" if t.enviada_en else t.pk,
            f"Tarea por revisar: «{t.titulo[:60]}»" + (f" (espera hace más de {dias_atraso} días)" if atrasada else ""),
            quien, enviada, reverse("gestion:revisar_tarea", args=[t.pk]), "error" if atrasada else "warning",
        ))
    return alertas


def alertas_aprobacion_tubo(user, hoy, dias_atraso):
    """Un aviso por compromiso nuevo que espera la aprobación de este delegado (D-091)."""
    from gestion.permissions import delegacion_id_de_usuario, es_solo_lectura

    if not getattr(user, "is_authenticated", False) or "delegado" not in roles_de(user) or es_solo_lectura(user):
        return []
    delegacion_id = delegacion_id_de_usuario(user)
    if not delegacion_id:
        return []
    alertas = []
    for c in (Compromiso.objects.filter(delegacion_id=delegacion_id, aprobacion=Compromiso.Aprobacion.POR_APROBAR)
              .select_related("responsable").order_by("creado_en")[:50]):
        ingresado = timezone.localtime(c.creado_en).date()
        atrasado = (hoy - ingresado).days > dias_atraso
        alertas.append(_alerta(
            "compromiso_por_aprobar", c.pk,
            f"Compromiso por aprobar: N° {c.numero} · {c.actividad_solicitud_problema[:60]}"
            + (f" (espera hace más de {dias_atraso} días)" if atrasado else ""),
            c.responsable.nombre, ingresado, reverse("gestion:compromiso_detalle", args=[c.pk]),
            "error" if atrasado else "warning",
        ))
    return alertas


def _clave_campana(user, hoy):
    return f"sgr:campana:{user.pk}:{hoy:%Y%m%d}"


def _recordar_conteo(user, hoy, n):
    from django.core.cache import cache

    if getattr(user, "is_authenticated", False):
        cache.set(_clave_campana(user, hoy), n, 120)


def contar_pendientes(user, hoy=None):
    """Número para la campana del menú. Se guarda 2 minutos en caché para no recalcular en cada página."""
    from django.core.cache import cache

    if not user.is_authenticated:
        return 0
    hoy = hoy or timezone.localdate()
    n = cache.get(_clave_campana(user, hoy))
    if n is None:
        n = len(alertas_para(user, hoy=hoy))  # alertas_para deja el conteo en caché
    return n


def olvidar_conteo(user, hoy=None):
    from django.core.cache import cache

    hoy = hoy or timezone.localdate()
    cache.delete(_clave_campana(user, hoy))


def filtrar_revisadas(user, alertas):
    revisadas = set(AlertaRevisada.objects.filter(usuario=user).values_list("clave", flat=True))
    return [a for a in alertas if a["clave"] not in revisadas]


def puede_marcar(user):
    """Marcan alertas como revisadas los roles de supervisión (no CONSULTA ni el funcionario)."""
    return bool(roles_de(user) & SUPERVISION)


def marcar_revisada(user, clave, hoy=None):
    """Solo se puede marcar una alerta que hoy existe para ese usuario (evita claves arbitrarias)."""
    if not puede_marcar(user):
        return False
    vigentes = {a["clave"] for a in alertas_para(user, hoy=hoy, incluir_revisadas=True)}
    if clave not in vigentes:
        return False
    AlertaRevisada.objects.get_or_create(usuario=user, clave=clave)
    olvidar_conteo(user, hoy)
    return True
