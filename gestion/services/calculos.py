"""Cálculos de cumplimiento (RF-022 a RF-027, RN-003 a RN-011).

Las funciones puras (sin base de datos) reciben números y devuelven números; las funciones
que consultan datos solo arman esos números y llaman a las puras. Todo valor de negocio
(topes, umbrales) sale del período de medición.
"""
from decimal import ROUND_HALF_UP, Decimal

from gestion.models import Ausencia, Gestion, MetaIndividual, TipoCalculo
from gestion.periodos import dias_habiles, fechas_habiles

CERO = Decimal("0")
CIEN = Decimal("100")
DOS_DECIMALES = Decimal("0.01")


def _d(valor):
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def redondear(valor):
    return _d(valor).quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)


# --- Funciones puras ------------------------------------------------------------
def meta_ajustada(meta, dias_totales, dias_disponibles):
    """Meta × días disponibles ÷ días totales, redondeada al entero más cercano (regla 9)."""
    if not dias_totales:
        return int(meta)
    valor = _d(meta) * _d(dias_disponibles) / _d(dias_totales)
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cumplimiento_item(avance, meta, tope_pct):
    """% de cumplimiento = avance ÷ meta × 100, con tope por ítem (regla 7). Sin meta: 0 %."""
    if not meta:
        return CERO
    return redondear(min(_d(avance) / _d(meta) * CIEN, _d(tope_pct)))


def ponderado_item(ponderador, cumplimiento_pct):
    """Aporte del ítem al cumplimiento de gestión = ponderador × cumplimiento ÷ 100."""
    return redondear(_d(ponderador) * _d(cumplimiento_pct) / CIEN)


# --- Funciones con datos --------------------------------------------------------
def dias_ausente(funcionario, desde, hasta):
    """Fechas hábiles en que el funcionario estuvo ausente dentro del rango."""
    dias = set()
    for ausencia in Ausencia.objects.filter(
        funcionario=funcionario, fecha_hasta__gte=desde, fecha_desde__lte=hasta
    ):
        dias |= fechas_habiles(max(ausencia.fecha_desde, desde), min(ausencia.fecha_hasta, hasta))
    return dias


def dias_computables(funcionario, periodo):
    """(días totales del período, días disponibles del funcionario descontadas sus ausencias)."""
    totales = dias_habiles(periodo.fecha_inicio, periodo.fecha_termino)
    ausente = len(dias_ausente(funcionario, periodo.fecha_inicio, periodo.fecha_termino))
    return totales, max(totales - ausente, 0)


def gestiones_que_suman(funcionario, indicador_periodo, periodo):
    return Gestion.objects.que_suman().filter(
        funcionario=funcionario,
        indicador_id=indicador_periodo.indicador_id,
        fecha__gte=periodo.fecha_inicio,
        fecha__lte=periodo.fecha_termino,
    )


def avance_item(funcionario, indicador_periodo, periodo):
    """Avance del ítem según su tipo de cálculo."""
    if indicador_periodo.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
        from gestion.services.tubo import porcentaje_tubo

        return porcentaje_tubo(funcionario, periodo)
    cantidad = gestiones_que_suman(funcionario, indicador_periodo, periodo).count()
    if indicador_periodo.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO:
        return 1 if cantidad else 0
    return cantidad


def filas_funcionario(funcionario, periodo, hoy=None):
    """Una fila por ítem del cargo del funcionario en el período, con meta, avance y cumplimiento."""
    totales, disponibles = dias_computables(funcionario, periodo)
    metas_propias = dict(
        MetaIndividual.objects.filter(funcionario=funcionario, periodo=periodo)
        .values_list("indicador_id", "meta")
    )
    filas = []
    for ip in periodo.indicadores.filter(cargo_id=funcionario.cargo_id).order_by("nombre"):
        meta_base = metas_propias.get(ip.indicador_id, ip.meta)
        if ip.tipo_calculo == TipoCalculo.CONTEO:
            meta = meta_ajustada(meta_base, totales, disponibles)
        elif ip.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
            meta = periodo.umbral_colectivo_pct
        else:
            meta = meta_base
        if ip.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO:
            meta = 1
        avance = avance_item(funcionario, ip, periodo)
        cumplimiento = cumplimiento_item(avance, meta, periodo.tope_item_pct)
        filas.append({
            "indicador_periodo": ip,
            "meta_base": meta_base,
            "meta_propia": ip.indicador_id in metas_propias,
            "meta_ajustada": meta,
            "avance": avance,
            "cumplimiento_pct": cumplimiento,
            "ponderado": ponderado_item(ip.ponderador, cumplimiento),
        })
    return filas


# --- Total, meta esperada y semáforo (RN-003 a RN-008) -------------------------------
VERDE, AMBAR, ROJO = "VERDE", "AMBAR", "ROJO"
SIN_MATRIZ = "SIN_MATRIZ"  # cargo sin indicadores en el período: no se evalúa (D-050)
ETIQUETAS_SEMAFORO = {VERDE: "En meta", AMBAR: "En riesgo", ROJO: "Bajo lo esperado", SIN_MATRIZ: "Sin matriz SGR"}


def cumplimiento_total(gestion, felicitaciones_pct, reclamos_pct, tope_total_pct):
    """(valor real, valor a mostrar): gestión + felicitaciones − reclamos; se muestra entre 0 y el tope."""
    real = redondear(_d(gestion) + _d(felicitaciones_pct) - _d(reclamos_pct))
    mostrado = min(max(real, CERO), _d(tope_total_pct))
    return real, redondear(mostrado)


def esperado_al_dia(dias_transcurridos, dias_totales):
    """Meta esperada al día = días computables transcurridos ÷ totales × 100, sin pasar de 100 (RN-007)."""
    if not dias_totales:
        return CIEN
    return redondear(min(_d(dias_transcurridos) / _d(dias_totales) * CIEN, CIEN))


def semaforo(avance, esperado, umbral_ambar_pct):
    """VERDE si avance ≥ esperado; ÁMBAR si avance ≥ umbral% del esperado; ROJO si es menor (RN-008)."""
    avance, esperado = _d(avance), _d(esperado)
    if avance >= esperado:
        return VERDE
    if avance >= esperado * _d(umbral_ambar_pct) / CIEN:
        return AMBAR
    return ROJO


def dias_al_dia(funcionario, periodo, hoy):
    """(transcurridos, totales) en días computables del funcionario, descontadas sus ausencias."""
    fin = min(hoy, periodo.fecha_termino)
    ausente_total = dias_ausente(funcionario, periodo.fecha_inicio, periodo.fecha_termino)
    totales = dias_habiles(periodo.fecha_inicio, periodo.fecha_termino) - len(ausente_total)
    if fin < periodo.fecha_inicio:
        return 0, max(totales, 0)
    transcurridos = dias_habiles(periodo.fecha_inicio, fin) - len({d for d in ausente_total if d <= fin})
    return max(transcurridos, 0), max(totales, 0)


def resultado_funcionario(funcionario, periodo, hoy=None):
    """Resultado completo de la ficha y del semáforo para un funcionario en un período."""
    from django.utils import timezone

    from gestion.models import AjusteDesempeno

    hoy = hoy or timezone.localdate()
    filas = filas_funcionario(funcionario, periodo, hoy=hoy)
    gestion = sum((f["ponderado"] for f in filas), CERO)
    ajustes = AjusteDesempeno.objects.filter(funcionario=funcionario, periodo=periodo)
    felicitaciones = list(ajustes.filter(tipo=AjusteDesempeno.Tipo.FELICITACION).order_by("creado_en"))
    reclamos = list(ajustes.filter(tipo=AjusteDesempeno.Tipo.RECLAMO))
    felicitaciones_pct = sum((a.valor_pct for a in felicitaciones[: periodo.max_felicitaciones]), CERO)
    reclamos_pct = sum((a.valor_pct for a in reclamos), CERO)
    real, mostrado = cumplimiento_total(gestion, felicitaciones_pct, reclamos_pct, periodo.tope_total_pct)
    transcurridos, totales_disp = dias_al_dia(funcionario, periodo, hoy)
    dias_totales, disponibles = dias_computables(funcionario, periodo)
    esperado = esperado_al_dia(transcurridos, totales_disp)
    con_matriz = bool(filas)
    color = semaforo(mostrado, esperado, periodo.umbral_ambar_pct) if con_matriz else SIN_MATRIZ
    return {
        "funcionario": funcionario,
        "periodo": periodo,
        "filas": filas,
        "cumplimiento_gestion": redondear(gestion),
        "felicitaciones": felicitaciones,
        "felicitaciones_pct": redondear(felicitaciones_pct),
        "reclamos": reclamos,
        "reclamos_pct": redondear(reclamos_pct),
        "total_real": real,
        "total": mostrado,
        "dias_totales": dias_totales,
        "dias_ausencia": dias_totales - disponibles,
        "dias_disponibles": disponibles,
        "dias_transcurridos": transcurridos,
        "esperado": esperado,
        "con_matriz": con_matriz,
        "semaforo": color,
        "semaforo_txt": ETIQUETAS_SEMAFORO[color],
    }
