"""Series para los gráficos de "cómo voy avanzando" (fase 3 del panel del funcionario).

Todas reutilizan las fórmulas de `calculos` (meta ajustada, cumplimiento con tope, ponderado,
esperado al día). Las consultas se agregan por fecha con `values().annotate()`: nunca se consulta
día por día.
"""
from bisect import bisect_left
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count

from gestion.models import AjusteDesempeno, Compromiso, Gestion, TipoCalculo
from gestion.periodos import fechas_habiles
from gestion.services import calculos
from gestion.services.calculos import CERO, CIEN, _d, redondear


# --- Funciones puras ------------------------------------------------------------
def proyeccion_cierre(total_actual, dias_transcurridos, dias_totales):
    """Cumplimiento proyectado al cierre con el ritmo actual (D-058).

    proyección = cumplimiento actual ÷ días computables transcurridos × días computables totales.
    Sin días transcurridos no hay ritmo: devuelve None.
    """
    if not dias_transcurridos or not dias_totales:
        return None
    return redondear(_d(total_actual) / _d(dias_transcurridos) * _d(dias_totales))


def necesario_por_dia(faltante, dias_restantes):
    """Cantidad que hay que lograr por día hábil restante para cubrir lo que falta."""
    if faltante <= 0:
        return CERO
    if not dias_restantes:
        return None
    return redondear(_d(faltante) / _d(dias_restantes))


# --- Funciones con datos --------------------------------------------------------
def _dias_del_periodo(periodo):
    return sorted(fechas_habiles(periodo.fecha_inicio, periodo.fecha_termino))


def _dia_habil_de(dias, fecha):
    """Día hábil del eje en que se acumula un evento: el mismo o el siguiente hábil.

    Una gestión de sábado, domingo o feriado suma igual que en el cálculo del período, así que se
    acumula en el próximo día hábil; lo anterior al período va al primer día y lo posterior al último.
    """
    i = bisect_left(dias, fecha)
    return dias[min(i, len(dias) - 1)]


def serie_avance_diario(funcionario, periodo, hoy, resultado=None):
    """Cumplimiento real acumulado por día hábil, el esperado y la proyección al cierre.

    Devuelve {"fechas", "real" (None después de hoy), "esperado", "proyeccion" (None antes de hoy),
    "proyeccion_cierre"}. El último valor real coincide con el cumplimiento total de hoy.
    """
    resultado = resultado or calculos.resultado_funcionario(funcionario, periodo, hoy=hoy)
    dias = _dias_del_periodo(periodo)
    ausentes = calculos.dias_ausente(funcionario, periodo.fecha_inicio, periodo.fecha_termino)
    computables = [d for d in dias if d not in ausentes]
    total_computables = len(computables)
    tope = periodo.tope_item_pct
    if not dias:
        return {"fechas": [], "real": [], "esperado": [], "proyeccion": [], "proyeccion_cierre": None}

    # Una consulta: gestiones que suman, agrupadas por fecha e indicador.
    por_dia = defaultdict(lambda: defaultdict(int))
    for fila in (
        Gestion.objects.que_suman()
        .filter(funcionario=funcionario, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino)
        .values("fecha", "indicador_id").annotate(n=Count("id"))
    ):
        por_dia[_dia_habil_de(dias, fila["fecha"])][fila["indicador_id"]] += fila["n"]
    # Una consulta: compromisos del funcionario en el período (para el ítem % del tubo).
    compromisos = list(
        Compromiso.objects.vigentes().filter(responsable=funcionario, periodo=periodo).values_list("estado", "fecha_realizado")
    )
    total_tubo = len(compromisos)
    realizados_por_dia = defaultdict(int)
    for estado, fecha in compromisos:
        if estado == Compromiso.Estado.REALIZADO:
            realizados_por_dia[_dia_habil_de(dias, fecha or periodo.fecha_inicio)] += 1
    # Una consulta: felicitaciones y reclamos por fecha.
    # Como en calculos.resultado_funcionario, solo cuentan las primeras felicitaciones por creado_en.
    filas_ajuste = list(
        AjusteDesempeno.objects.filter(funcionario=funcionario, periodo=periodo)
        .values_list("pk", "fecha", "tipo", "valor_pct", "creado_en")
    )
    validas = {pk for pk, _, tipo, _, _ in sorted(
        (a for a in filas_ajuste if a[2] == AjusteDesempeno.Tipo.FELICITACION), key=lambda a: a[4]
    )[: periodo.max_felicitaciones]}
    ajustes = sorted(
        ((_dia_habil_de(dias, fecha), tipo, valor, pk) for pk, fecha, tipo, valor, _ in filas_ajuste),
        key=lambda a: a[0],
    )

    acumulado = defaultdict(int)
    realizados = 0
    fel_pct = rec_pct = CERO
    idx_ajuste = 0
    contador_computables = 0
    real, esperado, fechas = [], [], []
    for dia in dias:
        for indicador_id, n in por_dia.get(dia, {}).items():
            acumulado[indicador_id] += n
        realizados += realizados_por_dia.get(dia, 0)
        while idx_ajuste < len(ajustes) and ajustes[idx_ajuste][0] <= dia:
            _, tipo, valor, pk = ajustes[idx_ajuste]
            if tipo == AjusteDesempeno.Tipo.FELICITACION:
                if pk in validas:
                    fel_pct += _d(valor)
            else:
                rec_pct += _d(valor)
            idx_ajuste += 1
        if dia not in ausentes:
            contador_computables += 1
        fechas.append(dia)
        esperado.append(calculos.esperado_al_dia(contador_computables, total_computables))
        if dia > hoy:
            real.append(None)
            continue
        gestion = CERO
        for f in resultado["filas"]:
            ip = f["indicador_periodo"]
            if ip.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
                avance = redondear(_d(realizados) / _d(total_tubo) * CIEN) if total_tubo else CERO
            elif ip.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO:
                avance = 1 if acumulado.get(ip.indicador_id) else 0
            else:
                avance = acumulado.get(ip.indicador_id, 0)
            cumplimiento = calculos.cumplimiento_item(avance, f["meta_ajustada"], tope)
            gestion += calculos.ponderado_item(ip.ponderador, cumplimiento)
        _, mostrado = calculos.cumplimiento_total(gestion, fel_pct, rec_pct, periodo.tope_total_pct)
        real.append(mostrado)

    proyeccion_final = proyeccion_cierre(resultado["total"], resultado["dias_transcurridos"], resultado["dias_disponibles"])
    proyeccion = [None] * len(fechas)
    pasados = [i for i, d in enumerate(fechas) if d <= hoy]
    if proyeccion_final is not None and pasados and pasados[-1] < len(fechas) - 1:
        i0 = pasados[-1]
        inicio = real[i0]
        pasos = len(fechas) - 1 - i0
        for k in range(pasos + 1):
            proyeccion[i0 + k] = redondear(_d(inicio) + (_d(proyeccion_final) - _d(inicio)) * _d(k) / _d(pasos))
    return {"fechas": fechas, "real": real, "esperado": esperado, "proyeccion": proyeccion,
            "proyeccion_cierre": proyeccion_final}


def distribucion_gestiones(funcionarios, periodo):
    """Gestiones del período por ítem y por estado de validación (para tortas).

    `funcionarios` puede ser un funcionario o un queryset/lista de funcionarios.
    Estados: aprobadas que suman, pendientes, rechazadas o en corrección, y no contabilizables
    (coordinación, sin nombre o teléfono, usuario delegado u otra gestión), que nunca suman.
    """
    ids = [funcionarios.pk] if hasattr(funcionarios, "pk") else list(funcionarios.values_list("pk", flat=True)) \
        if hasattr(funcionarios, "values_list") else [f.pk for f in funcionarios]
    base = Gestion.objects.filter(funcionario_id__in=ids, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino)
    por_item = list(
        base.filter(indicador__isnull=False).values("indicador__nombre").annotate(n=Count("id")).order_by("-n", "indicador__nombre")
    )
    sin_item = base.filter(indicador__isnull=True).count()
    contabilizables = base.contabilizables()
    por_estado = dict(contabilizables.values("estado_validacion").annotate(n=Count("id")).values_list("estado_validacion", "n"))
    no_contabilizables = base.count() - sum(por_estado.values())
    E = Gestion.EstadoValidacion
    return {
        "por_item": [(f["indicador__nombre"], f["n"]) for f in por_item] + ([("Sin ítem", sin_item)] if sin_item else []),
        "por_estado": [
            ("Aprobadas (suman)", por_estado.get(E.APROBADA, 0)),
            ("Pendientes de validar", por_estado.get(E.PENDIENTE, 0)),
            ("Rechazadas o en corrección", por_estado.get(E.RECHAZADA, 0) + por_estado.get(E.CORRECCION, 0)),
            ("No contabilizables", no_contabilizables),
        ],
    }


def ingresos_por_dia(funcionario, hoy, dias=21):
    """Gestiones registradas por fecha de realización en los últimos `dias` días hábiles (regla 3)."""
    inicio = hoy - timedelta(days=dias * 7 // 5 + 7)
    habiles = sorted(d for d in fechas_habiles(inicio, hoy))[-dias:]
    conteo = dict(
        Gestion.objects.filter(funcionario=funcionario, fecha__gte=habiles[0] if habiles else hoy, fecha__lte=hoy)
        .values("fecha").annotate(n=Count("id")).values_list("fecha", "n")
    )
    return [(d, conteo.get(d, 0)) for d in habiles]


def estado_tubo(compromisos):
    """Compromisos por estado (ingresado, pendiente, en proceso y realizado), en una consulta."""
    conteo = dict(compromisos.values("estado").annotate(n=Count("id")).values_list("estado", "n"))
    return [(etiqueta, conteo.get(valor, 0)) for valor, etiqueta in Compromiso.Estado.choices]


def gestiones_por_cargo(funcionarios, periodo):
    """Gestiones del período agrupadas por cargo del funcionario."""
    return [
        (f["funcionario__cargo__nombre"] or "Sin cargo", f["n"])
        for f in Gestion.objects.filter(
            funcionario__in=funcionarios, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino
        ).values("funcionario__cargo__nombre").annotate(n=Count("id")).order_by("-n")
    ]


def serie_promedio_equipo(resultados, periodo, hoy):
    """Cumplimiento promedio del equipo día a día (solo funcionarios con matriz) y el esperado promedio."""
    series = [serie_avance_diario(r["funcionario"], periodo, hoy, resultado=r) for r in resultados if r["con_matriz"]]
    if not series:
        return None
    fechas = series[0]["fechas"]
    real, esperado = [], []
    for i in range(len(fechas)):
        valores = [s["real"][i] for s in series if s["real"][i] is not None]
        real.append(redondear(sum(valores, CERO) / len(valores)) if valores else None)
        esperado.append(redondear(sum((s["esperado"][i] for s in series), CERO) / len(series)))
    return {"fechas": fechas, "real": real, "esperado": esperado}
