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
