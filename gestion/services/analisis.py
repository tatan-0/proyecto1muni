"""Análisis del funcionario y de la delegación, con conclusiones automáticas en texto (fase 8).

Las funciones `analizar_*` y `conclusiones_*` son puras: reciben datos ya calculados por `calculos`,
`resumen` y `series` y no consultan la base. `datos_*` reúnen esos datos con pocas consultas agregadas.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Min, Sum

from gestion.models import Gestion, PeriodoMedicion, ResultadoPeriodo, TipoCalculo
from gestion.services import calculos
from gestion.services.calculos import CERO, CIEN, _d, redondear
from gestion.services.mensajes import _n

SEMANAS_RITMO = 4


# --- Funcionario: funciones puras -------------------------------------------------------
def items_extremos(filas):
    """(más fuerte, más débil) por % de cumplimiento; None si no hay ítems."""
    if not filas:
        return None, None
    orden = sorted(filas, key=lambda f: (f["cumplimiento_pct"], f["indicador_periodo"].nombre))
    return orden[-1], orden[0]


def items_en_tope(filas, tope_item_pct):
    return [f for f in filas if _d(f["cumplimiento_pct"]) >= _d(tope_item_pct)]


def puntos_por_gestion(fila, tope_item_pct):
    """Puntos del total que suma una gestión aprobada más en el ítem (0 si está en el tope o no es de conteo)."""
    ip = fila["indicador_periodo"]
    meta = _d(fila["meta_ajustada"])
    if ip.tipo_calculo != TipoCalculo.CONTEO or not meta or _d(fila["cumplimiento_pct"]) >= _d(tope_item_pct):
        return CERO
    return redondear(_d(ip.ponderador) / meta)


def mejor_rendimiento(filas, tope_item_pct):
    """Ítem de conteo donde una gestión más aporta más puntos al total (ponderador ÷ meta), bajo el tope."""
    candidatos = [(puntos_por_gestion(f, tope_item_pct), f) for f in filas]
    candidatos = [c for c in candidatos if c[0] > 0]
    if not candidatos:
        return None
    puntos, fila = max(candidatos, key=lambda c: (c[0], c[1]["indicador_periodo"].nombre))
    return {"fila": fila, "puntos": puntos}


def ritmo_semanal(aprobadas_por_semana, faltantes, semanas_restantes):
    """Promedio de aprobadas por semana (últimas semanas) frente a las necesarias por semana para la meta."""
    promedio = (_d(sum(aprobadas_por_semana)) / len(aprobadas_por_semana)) if aprobadas_por_semana else CERO
    necesario = (_d(faltantes) / _d(semanas_restantes)) if semanas_restantes > 0 else _d(faltantes)
    return {"promedio": redondear(promedio), "necesario": redondear(necesario), "suficiente": promedio >= necesario}


def pct_rechazadas(rechazadas, validadas):
    """% de rechazadas o en corrección sobre las gestiones ya revisadas por el validador."""
    return redondear(_d(rechazadas) / _d(validadas) * CIEN) if validadas else CERO


def analizar_funcionario(resultado, tope_item_pct, *, aprobadas_por_semana, faltantes, semanas_restantes,
                         rechazadas, validadas, total_previo=None, nombre_previo=""):
    filas = resultado["filas"]
    fuerte, debil = items_extremos(filas)
    return {
        "fuerte": fuerte,
        "debil": debil,
        "en_tope": items_en_tope(filas, tope_item_pct),
        "mejor": mejor_rendimiento(filas, tope_item_pct),
        "ritmo": ritmo_semanal(aprobadas_por_semana, faltantes, semanas_restantes),
        "pct_rechazadas": pct_rechazadas(rechazadas, validadas),
        "rechazadas": rechazadas,
        "validadas": validadas,
        "previo": None if total_previo is None else {
            "total": redondear(total_previo), "nombre": nombre_previo,
            "diferencia": redondear(_d(resultado["total"]) - _d(total_previo)),
        },
        "total": resultado["total"],
        "esperado": resultado["esperado"],
    }


def conclusiones_funcionario(a, propio=True):
    """Párrafo de conclusiones a partir del análisis."""
    tu, tus, llevas = ("tu", "tus", "llevas") if propio else ("su", "sus", "lleva")
    frases = []
    if a["fuerte"] is not None and a["debil"] is not None and a["fuerte"] is not a["debil"]:
        frases.append(f"El ítem más avanzado es «{a['fuerte']['indicador_periodo'].nombre}» "
                      f"({_n(a['fuerte']['cumplimiento_pct'])} %) y el más rezagado «{a['debil']['indicador_periodo'].nombre}» "
                      f"({_n(a['debil']['cumplimiento_pct'])} %).")
    if a["en_tope"]:
        nombres = ", ".join(f"«{f['indicador_periodo'].nombre}»" for f in a["en_tope"])
        frases.append(f"{'Llegaste' if propio else 'Llegó'} al tope en {nombres}: más gestiones ahí ya no suman.")
    if a["mejor"]:
        frases.append(f"Donde más rinde cada gestión es «{a['mejor']['fila']['indicador_periodo'].nombre}»: "
                      f"cada una aprobada suma {_n(a['mejor']['puntos'], 2)} puntos al total.")
    r = a["ritmo"]
    if r["suficiente"]:
        frases.append(f"Al ritmo de las últimas semanas ({_n(r['promedio'])} aprobadas por semana) alcanza para "
                      f"las metas ({_n(r['necesario'])} necesarias por semana).")
    else:
        frases.append(f"El ritmo de las últimas semanas ({_n(r['promedio'])} aprobadas por semana) no alcanza: "
                      f"se necesitan {_n(r['necesario'])} por semana para completar las metas de conteo.")
    if a["validadas"]:
        if a["pct_rechazadas"] >= 20:
            frases.append(f"Ojo con la calidad del registro: {_n(a['pct_rechazadas'])} % de {tus} gestiones revisadas "
                          "fueron rechazadas o devueltas a corrección.")
        else:
            frases.append(f"Solo {_n(a['pct_rechazadas'])} % de {tus} gestiones revisadas fueron rechazadas o devueltas.")
    if a["previo"]:
        d = a["previo"]["diferencia"]
        cambio = "más" if d >= 0 else "menos"
        frases.append(f"Frente a {a['previo']['nombre']} ({_n(a['previo']['total'])} %), hoy {llevas} {_n(abs(d))} puntos {cambio}"
                      " (el período anterior se compara cerrado y este aún en curso).")
    return " ".join(frases)


# --- Delegación: funciones puras ---------------------------------------------------------
def funcionarios_en_riesgo(filas, proyecciones):
    """Funcionarios con matriz en ámbar o rojo, o cuya proyección al cierre no llega a 100 %."""
    riesgo = []
    for f in filas:
        if not f["con_matriz"]:
            continue
        p = proyecciones.get(f["funcionario"].pk)
        if f["semaforo"] in (calculos.AMBAR, calculos.ROJO) or (p is not None and p < CIEN):
            riesgo.append({"fila": f, "proyeccion": p})
    return sorted(riesgo, key=lambda r: (r["fila"]["total"], r["fila"]["funcionario"].nombre))


def items_debiles_equipo(filas, limite=3):
    """Ítems con menor cumplimiento promedio en el equipo (solo funcionarios con matriz)."""
    acum = defaultdict(list)
    for f in filas:
        for item in f["filas"]:
            acum[item["indicador_periodo"].nombre].append(_d(item["cumplimiento_pct"]))
    promedios = [(nombre, redondear(sum(v, CERO) / len(v)), len(v)) for nombre, v in acum.items()]
    return sorted(promedios, key=lambda x: (x[1], x[0]))[:limite]


def analizar_delegacion(resumen, *, proyecciones, pendientes_validar, dias_pendiente_mas_antigua, dias_sin_ingreso):
    filas = [f for f in resumen["filas"]]
    evaluados = [f for f in filas if f["con_matriz"]]
    sin_ingreso = [f for f in evaluados if f.get("dias_desde_ultimo") is None or f["dias_desde_ultimo"] > dias_sin_ingreso]
    umbral = _d(resumen["umbral_colectivo"])
    return {
        "riesgo": funcionarios_en_riesgo(filas, proyecciones),
        "items_debiles": items_debiles_equipo(evaluados),
        "pendientes_validar": pendientes_validar,
        "dias_pendiente_mas_antigua": dias_pendiente_mas_antigua,
        "tubo": {"pct": resumen["pct_tubo"], "umbral": umbral, "brecha": redondear(umbral - _d(resumen["pct_tubo"])),
                 "cumple": resumen["cumple_colectivo"]},
        "sin_ingreso": sin_ingreso,
        "dias_sin_ingreso": dias_sin_ingreso,
        "promedio": resumen["promedio"],
        "esperado": resumen["esperado"],
        "evaluados": len(evaluados),
        "verdes": resumen["semaforos"].get("VERDE", 0),
    }


def conclusiones_delegacion(a):
    frases = []
    if a["evaluados"]:
        frases.append(f"El equipo promedia {_n(a['promedio'])} % frente a {_n(a['esperado'])} % esperado a hoy; "
                      f"{a['verdes']} de {a['evaluados']} funcionarios están en verde.")
    if a["riesgo"]:
        nombres = ", ".join(r["fila"]["funcionario"].nombre for r in a["riesgo"][:3])
        extra = f" y {len(a['riesgo']) - 3} más" if len(a["riesgo"]) > 3 else ""
        frases.append(f"Requieren apoyo: {nombres}{extra}.")
    if a["items_debiles"]:
        nombre, prom, _ = a["items_debiles"][0]
        frases.append(f"El ítem más débil del equipo es «{nombre}» (promedio {_n(prom)} %).")
    t = a["tubo"]
    if t["cumple"]:
        frases.append(f"El tubo va en {_n(t['pct'])} % y cumple el {_n(t['umbral'], 0)} % colectivo.")
    else:
        frases.append(f"El tubo va en {_n(t['pct'])} %: faltan {_n(t['brecha'])} puntos para el {_n(t['umbral'], 0)} % colectivo.")
    if a["pendientes_validar"]:
        frases.append(f"Hay {a['pendientes_validar']} gestiones por validar"
                      + (f"; la más antigua espera hace {a['dias_pendiente_mas_antigua']} días" if a["dias_pendiente_mas_antigua"] else "")
                      + ": mientras no se validen no suman.")
    if a["sin_ingreso"]:
        frases.append(f"{len(a['sin_ingreso'])} funcionario{'s' if len(a['sin_ingreso']) != 1 else ''} lleva"
                      f"{'n' if len(a['sin_ingreso']) != 1 else ''} más de {a['dias_sin_ingreso']} días sin registrar.")
    return " ".join(frases)


# --- Reunión de datos (consultas agregadas) ----------------------------------------------
def _periodo_anterior(periodo):
    return (PeriodoMedicion.objects.filter(fecha_termino__lt=periodo.fecha_inicio, estado=PeriodoMedicion.Estado.CERRADO)
            .order_by("-fecha_termino").first())


def datos_funcionario(funcionario, periodo, hoy, resultado=None, propio=True):
    resultado = resultado or calculos.resultado_funcionario(funcionario, periodo, hoy=hoy)
    if not resultado["con_matriz"]:
        return None
    fin = min(hoy, periodo.fecha_termino)
    inicio_semanas = max(periodo.fecha_inicio, fin - timedelta(weeks=SEMANAS_RITMO) + timedelta(days=1))
    base = Gestion.objects.filter(funcionario=funcionario, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino)
    semanas = defaultdict(int)
    for fecha in base.que_suman().filter(fecha__gte=inicio_semanas, fecha__lte=fin).values_list("fecha", flat=True):
        semanas[(fin - fecha).days // 7] += 1
    n_semanas = max(1, min(SEMANAS_RITMO, ((fin - periodo.fecha_inicio).days // 7) + 1))
    aprobadas_por_semana = [semanas.get(i, 0) for i in range(n_semanas)]
    faltantes = sum(
        max(int(_d(f["meta_ajustada"]).to_integral_value(rounding="ROUND_CEILING")) - int(f["avance"]), 0)
        for f in resultado["filas"] if f["indicador_periodo"].tipo_calculo == TipoCalculo.CONTEO
    )
    semanas_restantes = Decimal(max((periodo.fecha_termino - hoy).days, 0)) / 7
    E = Gestion.EstadoValidacion
    estados = dict(base.values("estado_validacion").annotate(n=Count("id")).values_list("estado_validacion", "n"))
    rechazadas = estados.get(E.RECHAZADA, 0) + estados.get(E.CORRECCION, 0)
    validadas = rechazadas + estados.get(E.APROBADA, 0)
    previo = _periodo_anterior(periodo)
    total_previo = None
    if previo is not None:
        total_previo = ResultadoPeriodo.objects.filter(periodo=previo, funcionario=funcionario).aggregate(t=Sum("ponderado"))["t"]
    analisis = analizar_funcionario(
        resultado, periodo.tope_item_pct, aprobadas_por_semana=aprobadas_por_semana, faltantes=faltantes,
        semanas_restantes=semanas_restantes, rechazadas=rechazadas, validadas=validadas,
        total_previo=total_previo, nombre_previo=previo.nombre if previo else "",
    )
    analisis["conclusiones"] = conclusiones_funcionario(analisis, propio=propio)
    return analisis


def datos_delegacion(resumen, periodo, hoy):
    from django.utils import timezone

    from gestion.services.series import proyeccion_cierre

    funcionarios = [f["funcionario"] for f in resumen["filas"]]
    proyecciones = {
        f["funcionario"].pk: proyeccion_cierre(f["total"], f["dias_transcurridos"], f["dias_disponibles"])
        for f in resumen["filas"] if f["con_matriz"]
    }
    pendientes = Gestion.objects.filter(funcionario__in=funcionarios, estado_validacion=Gestion.EstadoValidacion.PENDIENTE)
    agg = pendientes.aggregate(n=Count("id"), antigua=Min("creado_en"))
    dias_antigua = (timezone.now() - agg["antigua"]).days if agg["antigua"] else 0
    analisis = analizar_delegacion(
        resumen, proyecciones=proyecciones, pendientes_validar=agg["n"], dias_pendiente_mas_antigua=dias_antigua,
        dias_sin_ingreso=periodo.dias_alerta_sin_ingreso,
    )
    analisis["conclusiones"] = conclusiones_delegacion(analisis)
    return analisis
