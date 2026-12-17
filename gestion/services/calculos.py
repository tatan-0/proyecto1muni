"""Cálculos de cumplimiento (RF-022 a RF-027, RN-003 a RN-011).

Las funciones puras (sin base de datos) reciben números y devuelven números; las funciones
que consultan datos solo arman esos números y llaman a las puras. Todo valor de negocio
(topes, umbrales) sale del período de medición.
"""
from collections import defaultdict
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


# --- Precarga: datos de varios funcionarios con una consulta por tipo (evita N+1) ------
class Precarga:
    """Lee de una vez, para N funcionarios y un período, todo lo que usa el cálculo de cumplimiento.

    Siempre se usa (también para un solo funcionario), así hay un único camino de cálculo: las
    fórmulas son las mismas funciones puras; solo cambia de dónde salen los números.
    Consultas: ítems del período, metas individuales, ausencias, gestiones que suman agrupadas,
    compromisos agrupados y felicitaciones/reclamos (6 en total, sin importar cuántos funcionarios).
    """

    def __init__(self, funcionarios, periodo):
        from django.db.models import Count, Q

        from gestion.models import AjusteDesempeno, Compromiso

        ids = [f.pk for f in funcionarios]
        self.periodo = periodo
        self.indicadores = defaultdict(list)
        for ip in periodo.indicadores.order_by("nombre"):
            self.indicadores[ip.cargo_id].append(ip)
        self.metas = {
            (f, i): m for f, i, m in MetaIndividual.objects.filter(funcionario_id__in=ids, periodo=periodo)
            .values_list("funcionario_id", "indicador_id", "meta")
        }
        self.ausencias = defaultdict(list)
        for a in Ausencia.objects.filter(
            funcionario_id__in=ids, fecha_hasta__gte=periodo.fecha_inicio, fecha_desde__lte=periodo.fecha_termino
        ):
            self.ausencias[a.funcionario_id].append(a)
        self.conteos = {
            (f, i): n for f, i, n in Gestion.objects.que_suman().filter(
                funcionario_id__in=ids, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino,
            ).values("funcionario_id", "indicador_id").annotate(n=Count("pk")).values_list("funcionario_id", "indicador_id", "n")
        }
        self.tubo = {
            r["responsable_id"]: (r["realizados"], r["total"])
            for r in Compromiso.objects.vigentes().filter(responsable_id__in=ids, periodo=periodo).values("responsable_id").annotate(
                total=Count("pk"), realizados=Count("pk", filter=Q(estado=Compromiso.Estado.REALIZADO))
            )
        }
        self.ajustes = defaultdict(list)
        for a in AjusteDesempeno.objects.filter(funcionario_id__in=ids, periodo=periodo).order_by("creado_en", "pk"):
            self.ajustes[a.funcionario_id].append(a)

    def cubre(self, desde, hasta):
        return self.periodo.fecha_inicio <= desde and hasta <= self.periodo.fecha_termino


# --- Funciones con datos --------------------------------------------------------
def dias_ausente(funcionario, desde, hasta, precarga=None):
    """Fechas hábiles en que el funcionario estuvo ausente dentro del rango."""
    if precarga is not None and precarga.cubre(desde, hasta):
        ausencias = [a for a in precarga.ausencias.get(funcionario.pk, []) if a.fecha_hasta >= desde and a.fecha_desde <= hasta]
    else:
        ausencias = Ausencia.objects.filter(funcionario=funcionario, fecha_hasta__gte=desde, fecha_desde__lte=hasta)
    dias = set()
    for ausencia in ausencias:
        dias |= fechas_habiles(max(ausencia.fecha_desde, desde), min(ausencia.fecha_hasta, hasta))
    return dias


def dias_computables(funcionario, periodo, precarga=None):
    """(días totales del período, días disponibles del funcionario descontadas sus ausencias)."""
    totales = dias_habiles(periodo.fecha_inicio, periodo.fecha_termino)
    ausente = len(dias_ausente(funcionario, periodo.fecha_inicio, periodo.fecha_termino, precarga))
    return totales, max(totales - ausente, 0)


def gestiones_que_suman(funcionario, indicador_periodo, periodo):
    return Gestion.objects.que_suman().filter(
        funcionario=funcionario,
        indicador_id=indicador_periodo.indicador_id,
        fecha__gte=periodo.fecha_inicio,
        fecha__lte=periodo.fecha_termino,
    )


def avance_item(funcionario, indicador_periodo, periodo, precarga=None):
    """Avance del ítem según su tipo de cálculo."""
    if indicador_periodo.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
        from gestion.services.tubo import porcentaje, porcentaje_tubo

        if precarga is not None:
            return porcentaje(*precarga.tubo.get(funcionario.pk, (0, 0)))
        return porcentaje_tubo(funcionario, periodo)
    if precarga is not None:
        cantidad = precarga.conteos.get((funcionario.pk, indicador_periodo.indicador_id), 0)
    else:
        cantidad = gestiones_que_suman(funcionario, indicador_periodo, periodo).count()
    if indicador_periodo.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO:
        return 1 if cantidad else 0
    return cantidad


def filas_funcionario(funcionario, periodo, hoy=None, precarga=None):
    """Una fila por ítem del cargo del funcionario en el período, con meta, avance y cumplimiento."""
    precarga = precarga or Precarga([funcionario], periodo)
    totales, disponibles = dias_computables(funcionario, periodo, precarga)
    metas_propias = {i: m for (f, i), m in precarga.metas.items() if f == funcionario.pk}
    filas = []
    for ip in precarga.indicadores.get(funcionario.cargo_id, []):
        meta_base = metas_propias.get(ip.indicador_id, ip.meta)
        if ip.tipo_calculo == TipoCalculo.CONTEO:
            meta = meta_ajustada(meta_base, totales, disponibles)
        elif ip.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
            meta = periodo.umbral_colectivo_pct
        else:
            meta = meta_base
        if ip.tipo_calculo == TipoCalculo.CUMPLIMIENTO_DIRECTO:
            meta = 1
        avance = avance_item(funcionario, ip, periodo, precarga)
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


def dias_al_dia(funcionario, periodo, hoy, precarga=None):
    """(transcurridos, totales) en días computables del funcionario, descontadas sus ausencias."""
    fin = min(hoy, periodo.fecha_termino)
    ausente_total = dias_ausente(funcionario, periodo.fecha_inicio, periodo.fecha_termino, precarga)
    totales = dias_habiles(periodo.fecha_inicio, periodo.fecha_termino) - len(ausente_total)
    if fin < periodo.fecha_inicio:
        return 0, max(totales, 0)
    transcurridos = dias_habiles(periodo.fecha_inicio, fin) - len({d for d in ausente_total if d <= fin})
    return max(transcurridos, 0), max(totales, 0)


def resultado_funcionario(funcionario, periodo, hoy=None, precarga=None):
    """Resultado completo de la ficha y del semáforo para un funcionario en un período.

    Con `precarga` (de `resultados_funcionarios`) no consulta la base; sin ella arma una para este funcionario.
    """
    from django.utils import timezone

    from gestion.models import AjusteDesempeno

    hoy = hoy or timezone.localdate()
    precarga = precarga or Precarga([funcionario], periodo)
    filas = filas_funcionario(funcionario, periodo, hoy=hoy, precarga=precarga)
    gestion = sum((f["ponderado"] for f in filas), CERO)
    ajustes = precarga.ajustes.get(funcionario.pk, [])
    felicitaciones = [a for a in ajustes if a.tipo == AjusteDesempeno.Tipo.FELICITACION]
    reclamos = [a for a in ajustes if a.tipo == AjusteDesempeno.Tipo.RECLAMO]
    felicitaciones_pct = sum((a.valor_pct for a in felicitaciones[: periodo.max_felicitaciones]), CERO)
    reclamos_pct = sum((a.valor_pct for a in reclamos), CERO)
    real, mostrado = cumplimiento_total(gestion, felicitaciones_pct, reclamos_pct, periodo.tope_total_pct)
    transcurridos, totales_disp = dias_al_dia(funcionario, periodo, hoy, precarga)
    dias_totales, disponibles = dias_computables(funcionario, periodo, precarga)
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


def resultados_funcionarios(funcionarios, periodo, hoy=None):
    """Resultados de muchos funcionarios con una sola precarga (6 consultas en total)."""
    funcionarios = list(funcionarios)
    precarga = Precarga(funcionarios, periodo)
    return [resultado_funcionario(f, periodo, hoy=hoy, precarga=precarga) for f in funcionarios]
