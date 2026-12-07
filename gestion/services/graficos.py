"""Estructura de datos común para los gráficos (Chart.js) y su tabla equivalente.

Cada gráfico se dibuja en el navegador con gestion/static/gestion/js/graficos.js, pero los mismos
números se muestran en una tabla (filas) para lectores de pantalla y para cuando JavaScript no carga.
"""
from decimal import Decimal


def _numero(valor):
    """Convierte Decimal/None a un número serializable en JSON."""
    if valor is None:
        return None
    if isinstance(valor, Decimal):
        return float(valor)
    return valor


def datos_grafico(etiquetas, series, **extra):
    """Arma el diccionario que consume graficos.js.

    series: lista de dicts {"nombre": str, "valores": [...], opcional "color", "punteada", "colores"}.
    extra: sufijo, max, referencias, esperado, centro, colores, horizontal…
    """
    etiquetas = [str(e) for e in etiquetas]
    series = [
        {**s, "valores": [_numero(v) for v in s["valores"]]}
        for s in series
    ]
    filas = [[etiqueta] + [s["valores"][i] if i < len(s["valores"]) else None for s in series]
             for i, etiqueta in enumerate(etiquetas)]
    datos = {"etiquetas": etiquetas, "series": series, "filas": filas,
             "columnas": [s["nombre"] for s in series]}
    for clave, valor in extra.items():
        if isinstance(valor, list):
            valor = [
                {k: _numero(x) for k, x in v.items()} if isinstance(v, dict) else _numero(v) for v in valor
            ]
        datos[clave] = _numero(valor)
    return datos


# --- Constructores de cada gráfico ------------------------------------------------
COLOR_SEMAFORO = {"VERDE": "VERDE", "AMBAR": "AMBAR", "ROJO": "ROJO", "SIN_MATRIZ": "SIN_MATRIZ"}


def _fecha_corta(fecha):
    return fecha.strftime("%d-%m")


def medidor_cumplimiento(resultado):
    """Dona semicircular: cumplimiento total frente al 100 %, con la marca de esperado a hoy."""
    return datos_grafico(
        ["Cumplimiento total", "Esperado a hoy"],
        [{"nombre": "Porcentaje", "valores": [resultado["total"], resultado["esperado"]]}],
        sufijo="%", max=100, esperado=resultado["esperado"], color=COLOR_SEMAFORO.get(resultado["semaforo"], "rojo"),
        centro=resultado["semaforo_txt"],
    )


def barras_items(resultado, tope_item_pct):
    """Cumplimiento por ítem (% de la meta ajustada), con líneas de meta (100 %) y tope (120 %)."""
    filas = resultado["filas"]
    colores = []
    for f in filas:
        c = f["cumplimiento_pct"]
        colores.append("mar" if c >= tope_item_pct else "VERDE" if c >= 100 else "AMBAR" if c >= resultado["esperado"] else "ROJO")
    return datos_grafico(
        [f["indicador_periodo"].nombre for f in filas],
        [{"nombre": "% de la meta", "valores": [f["cumplimiento_pct"] for f in filas], "colores": colores},
         ],
        sufijo="%", max=float(tope_item_pct) + 10,
        referencias=[{"valor": 100, "etiqueta": "Meta 100 %", "color": "tinta"},
                     {"valor": tope_item_pct, "etiqueta": f"Tope {tope_item_pct:.0f} %", "color": "mar"}],
    )


def linea_avance(serie):
    """Cumplimiento acumulado real, esperado (0 → 100 %) y proyección al cierre (punteada)."""
    return datos_grafico(
        [_fecha_corta(d) for d in serie["fechas"]],
        [{"nombre": "Mi cumplimiento", "valores": serie["real"], "color": "rojo"},
         {"nombre": "Esperado", "valores": serie["esperado"], "color": "gris", "punteada": True},
         {"nombre": "Proyección al cierre", "valores": serie["proyeccion"], "color": "oro", "punteada": True}],
        sufijo="%", max=100,
    )


def torta(pares, nombre="Gestiones", centro="gestiones", colores=None):
    return datos_grafico([p[0] for p in pares], [{"nombre": nombre, "valores": [p[1] for p in pares]}],
                         centro=centro, colores=colores or [])


def barras_ingresos(pares, maximo):
    """Gestiones por día (últimas semanas) con la línea del máximo diario."""
    return datos_grafico(
        [_fecha_corta(d) for d, _ in pares],
        [{"nombre": "Gestiones del día", "valores": [n for _, n in pares],
          "colores": ["ROJO" if n >= maximo else "mar" for _, n in pares]}],
        horizontal=False, max=maximo + 1,
        referencias=[{"valor": maximo, "etiqueta": f"Máximo diario ({maximo})", "color": "ROJO"}],
    )


def torta_semaforos(semaforos):
    return datos_grafico(
        ["Verde (en meta)", "Ámbar (en riesgo)", "Rojo (bajo lo esperado)"],
        [{"nombre": "Funcionarios", "valores": [semaforos.get("VERDE", 0), semaforos.get("AMBAR", 0), semaforos.get("ROJO", 0)]}],
        colores=["VERDE", "AMBAR", "ROJO"], centro="funcionarios",
    )


def barras_equipo(filas, umbral):
    """Cumplimiento por funcionario (ordenado) con la línea del umbral colectivo."""
    evaluados = sorted((f for f in filas if f["con_matriz"]), key=lambda f: f["total"], reverse=True)
    return datos_grafico(
        [f["funcionario"].nombre for f in evaluados],
        [{"nombre": "Cumplimiento total", "valores": [f["total"] for f in evaluados],
          "colores": [f["semaforo"] for f in evaluados]}],
        sufijo="%", max=110,
        referencias=[{"valor": umbral, "etiqueta": f"{umbral:.0f} % colectivo", "color": "tinta"}],
    )


def linea_equipo(serie):
    return datos_grafico(
        [_fecha_corta(d) for d in serie["fechas"]],
        [{"nombre": "Promedio del equipo", "valores": serie["real"], "color": "rojo"},
         {"nombre": "Esperado promedio", "valores": serie["esperado"], "color": "gris", "punteada": True}],
        sufijo="%", max=100,
    )


def barras_delegaciones(filas, umbral):
    """Comparación de delegaciones: promedio de cumplimiento y % del tubo realizado."""
    return datos_grafico(
        [f["delegacion"].nombre for f in filas],
        [{"nombre": "Promedio de cumplimiento", "valores": [f["promedio"] for f in filas], "color": "rojo"},
         {"nombre": "% del tubo realizado", "valores": [f["pct_tubo"] for f in filas], "color": "mar"}],
        sufijo="%", max=110, horizontal=False,
        referencias=[{"valor": umbral, "etiqueta": f"{umbral:.0f} % colectivo", "color": "tinta"}],
    )


# --- Conjuntos de gráficos por pantalla ---------------------------------------------
def graficos_funcionario(funcionario, periodo, hoy, resultado):
    """Los gráficos de "cómo voy avanzando" del funcionario (dashboard y ficha)."""
    from gestion.services import series
    from gestion.services.periodos import parametro

    if not resultado or not resultado["con_matriz"]:
        return None
    serie = series.serie_avance_diario(funcionario, periodo, hoy, resultado=resultado)
    distribucion = series.distribucion_gestiones(funcionario, periodo)
    maximo = parametro("max_gestiones_diarias", periodo=periodo)
    return {
        "medidor": medidor_cumplimiento(resultado),
        "items": barras_items(resultado, periodo.tope_item_pct),
        "linea": linea_avance(serie),
        "proyeccion_cierre": serie["proyeccion_cierre"],
        "torta_items": torta(distribucion["por_item"]),
        "torta_estados": torta(distribucion["por_estado"], colores=["VERDE", "gris", "ROJO", "AMBAR"]),
        "ingresos": barras_ingresos(series.ingresos_por_dia(funcionario, hoy), maximo),
        "maximo_diario": maximo,
    }


def graficos_delegacion(resumen, compromisos, periodo, hoy):
    """Gráficos del resumen de una delegación (delegado, coordinador y administrador)."""
    from gestion.services import series

    serie = series.serie_promedio_equipo(resumen["filas"], periodo, hoy)
    return {
        "semaforos": torta_semaforos(resumen["semaforos"]),
        "equipo": barras_equipo(resumen["filas"], resumen["umbral_colectivo"]),
        "tubo": torta(series.estado_tubo(compromisos), nombre="Compromisos", centro="compromisos",
                      colores=["gris", "AMBAR", "mar", "VERDE"]),
        "linea": linea_equipo(serie) if serie else None,
    }


def graficos_globales(por_delegacion, funcionarios, periodo):
    """Comparación de delegaciones y gestiones por cargo (coordinación y administración)."""
    from gestion.services import series

    return {
        "delegaciones": barras_delegaciones(por_delegacion, periodo.umbral_colectivo_pct),
        "por_cargo": torta(series.gestiones_por_cargo(funcionarios, periodo)),
    }
