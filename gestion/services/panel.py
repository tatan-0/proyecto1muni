"""Panel "Mis metas del período" del funcionario.

Reutiliza `calculos.resultado_funcionario` (no repite fórmulas) y solo agrega lo que la pantalla
necesita: gestiones pendientes de validar por ítem, el estado de cada ítem y las posiciones de la
barra de progreso (avance, pendiente, meta 100 % y esperado a hoy).
"""
from django.db.models import Count

from gestion.models import Gestion, TipoCalculo
from gestion.services import calculos
from gestion.services.calculos import CERO, CIEN, _d, redondear

CUMPLIDA, TOPE, EN_CAMINO, ATRASADO, SIN_AVANCE = "CUMPLIDA", "TOPE", "EN_CAMINO", "ATRASADO", "SIN_AVANCE"
ETIQUETAS_ESTADO = {
    CUMPLIDA: "Cumplida",
    TOPE: "Tope alcanzado",
    EN_CAMINO: "En camino",
    ATRASADO: "Atrasado",
    SIN_AVANCE: "Sin avance",
}


# --- Funciones puras ------------------------------------------------------------
def estado_item(cumplimiento_pct, avance, esperado_pct, tope_pct):
    """Estado de un ítem para el funcionario.

    Tope alcanzado (≥ tope, ya no suma) · Cumplida (≥ 100 %) · Sin avance (0) ·
    En camino (cumplimiento ≥ esperado a hoy) · Atrasado (bajo lo esperado a hoy).
    """
    cumplimiento = _d(cumplimiento_pct)
    if cumplimiento >= _d(tope_pct):
        return TOPE
    if cumplimiento >= CIEN:
        return CUMPLIDA
    if not avance:
        return SIN_AVANCE
    if cumplimiento >= _d(esperado_pct):
        return EN_CAMINO
    return ATRASADO


def posicion_barra(valor_pct, escala_pct):
    """% del ancho de la barra (0–100) para un valor sobre una escala que llega al tope."""
    if not escala_pct:
        return CERO
    return redondear(min(max(_d(valor_pct), CERO), _d(escala_pct)) / _d(escala_pct) * CIEN)


def dias_restantes(dias_transcurridos, dias_disponibles):
    """Días hábiles computables que le quedan al funcionario en el período."""
    return max(int(dias_disponibles) - int(dias_transcurridos), 0)


# --- Funciones con datos --------------------------------------------------------
def pendientes_por_item(funcionario, periodo):
    """{indicador_id: gestiones pendientes de validar} en el período, en una sola consulta."""
    return dict(
        Gestion.objects.filter(
            funcionario=funcionario,
            estado_validacion=Gestion.EstadoValidacion.PENDIENTE,
            fecha__gte=periodo.fecha_inicio,
            fecha__lte=periodo.fecha_termino,
            indicador__isnull=False,
        )
        .values("indicador_id")
        .annotate(n=Count("id"))
        .values_list("indicador_id", "n")
    )


def panel_metas(funcionario, periodo, hoy, resultado=None):
    """Datos de "Mis metas del período": resumen superior y una tarjeta por ítem."""
    resultado = resultado or calculos.resultado_funcionario(funcionario, periodo, hoy=hoy)
    tope = _d(periodo.tope_item_pct)
    esperado = resultado["esperado"]
    pendientes = pendientes_por_item(funcionario, periodo) if resultado["con_matriz"] else {}
    tarjetas = []
    for fila in resultado["filas"]:
        ip = fila["indicador_periodo"]
        meta = _d(fila["meta_ajustada"])
        avance = _d(fila["avance"])
        cumplimiento = fila["cumplimiento_pct"]
        pendiente = pendientes.get(ip.indicador_id, 0) if ip.tipo_calculo == TipoCalculo.CONTEO else 0
        pendiente_pct = (_d(pendiente) / meta * CIEN) if meta else CERO
        avance_pct_real = (avance / meta * CIEN) if meta else CERO
        estado = estado_item(cumplimiento, avance, esperado, tope)
        tarjetas.append({
            "indicador_periodo": ip,
            "nombre": ip.nombre,
            "tipo": ip.tipo_calculo,
            "es_porcentaje": ip.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO,
            "es_directo": ip.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO,
            "ponderador": ip.ponderador,
            "meta_base": fila["meta_base"],
            "meta_ajustada": fila["meta_ajustada"],
            "ajustada_por_ausencia": ip.tipo_calculo == TipoCalculo.CONTEO and fila["meta_ajustada"] != fila["meta_base"],
            "avance": fila["avance"],
            "pendiente": pendiente,
            "cumplimiento_pct": cumplimiento,
            "ponderado": fila["ponderado"],
            "estado": estado,
            "estado_txt": ETIQUETAS_ESTADO[estado],
            "barra_avance": posicion_barra(avance_pct_real, tope),
            "barra_pendiente": redondear(
                max(posicion_barra(avance_pct_real + pendiente_pct, tope) - posicion_barra(avance_pct_real, tope), CERO)
            ),
            "marca_meta": posicion_barra(CIEN, tope),
            "marca_esperado": posicion_barra(esperado, tope),
        })
    from gestion.services import mensajes, series

    datos = {
        "resultado": resultado,
        "tarjetas": tarjetas,
        "esperado": esperado,
        "tope_item_pct": tope,
        "dias_restantes": dias_restantes(resultado["dias_transcurridos"], resultado["dias_disponibles"]),
        "dias_transcurridos": resultado["dias_transcurridos"],
        "dias_disponibles": resultado["dias_disponibles"],
        "fecha_termino": periodo.fecha_termino,
        "pendientes_total": sum(t["pendiente"] for t in tarjetas),
        "proyeccion_cierre": series.proyeccion_cierre(
            resultado["total"], resultado["dias_transcurridos"], resultado["dias_disponibles"]
        ),
    }
    datos["mensajes"] = (
        mensajes.mensajes_panel(datos, datos["proyeccion_cierre"], periodo.umbral_ambar_pct) if resultado["con_matriz"] else []
    )
    return datos
