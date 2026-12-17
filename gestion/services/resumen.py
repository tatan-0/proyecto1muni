"""Resumen de delegación, vista por cargos y rezagados (RF-028 a RF-031, HU-16 a HU-21)."""
from decimal import Decimal

from django.db.models import Count, Max

from gestion.models import Compromiso, Gestion
from gestion.periodos import dias_habiles
from gestion.services import calculos
from gestion.services.ajustes import alertas_rrhh
from gestion.services.tubo import porcentaje, resumen_colectivo

CERO = Decimal("0")


def ingresos(funcionarios, periodo, hoy):
    """RF-030: fecha del último ingreso, días desde entonces, N° de ingresos y promedio diario."""
    fin = min(hoy, periodo.fecha_termino)
    transcurridos = max(dias_habiles(periodo.fecha_inicio, fin), 0) if fin >= periodo.fecha_inicio else 0
    datos = {
        fila["funcionario_id"]: fila
        for fila in Gestion.objects.filter(
            funcionario__in=funcionarios, fecha__gte=periodo.fecha_inicio, fecha__lte=periodo.fecha_termino,
        ).values("funcionario_id").annotate(n=Count("pk"), ultimo=Max("creado_en"))
    }
    resultado = {}
    for f in funcionarios:
        fila = datos.get(f.pk)
        ultimo = fila["ultimo"].date() if fila else None
        n = fila["n"] if fila else 0
        resultado[f.pk] = {
            "ultimo_ingreso": ultimo,
            "dias_desde_ultimo": (hoy - ultimo).days if ultimo else None,
            "ingresos": n,
            "promedio_diario": calculos.redondear(Decimal(n) / transcurridos) if transcurridos else CERO,
        }
    return resultado


def resumen_delegacion(funcionarios, periodo, hoy, compromisos=None):
    """Filas por funcionario + promedio, % del tubo y cumplimiento colectivo frente al umbral (regla 10)."""
    funcionarios = list(funcionarios)
    datos_ingreso = ingresos(funcionarios, periodo, hoy)
    rrhh = alertas_rrhh(funcionarios, periodo)
    filas = calculos.resultados_funcionarios(funcionarios, periodo, hoy=hoy)
    for r in filas:
        r.update(datos_ingreso[r["funcionario"].pk])
        r["alerta_rrhh"] = r["funcionario"].pk in rrhh
    evaluados = [r for r in filas if r["con_matriz"]]  # sin matriz SGR no entran al promedio (D-050)
    promedio = (
        calculos.redondear(sum((r["total"] for r in evaluados), CERO) / len(evaluados)) if evaluados else CERO
    )
    compromisos = compromisos if compromisos is not None else Compromiso.objects.filter(
        responsable__in=funcionarios, periodo=periodo
    )
    _, total_tubo = resumen_colectivo(compromisos)
    pct_tubo = total_tubo["pct_realizado"]
    umbral = Decimal(periodo.umbral_colectivo_pct)
    return {
        "filas": filas,
        "promedio": promedio,
        "esperado": evaluados[0]["esperado"] if evaluados else CERO,
        "tubo": total_tubo,
        "pct_tubo": pct_tubo,
        "umbral_colectivo": umbral,
        "cumple_colectivo": pct_tubo >= umbral,
        "cumplimiento_colectivo": calculos.cumplimiento_item(pct_tubo, umbral, periodo.tope_item_pct),
        "total_ingresos": sum(r["ingresos"] for r in filas),
        "semaforos": {c: sum(1 for r in filas if r["semaforo"] == c) for c in ("VERDE", "AMBAR", "ROJO")},
    }


def vista_por_cargos(funcionarios, periodo, hoy):
    """RF-031: por cargo, sus funcionarios, ítems con meta total y logrado total."""
    por_cargo = {}
    for r in calculos.resultados_funcionarios(funcionarios, periodo, hoy=hoy):
        f = r["funcionario"]
        bloque = por_cargo.setdefault(f.cargo_id, {"cargo": f.cargo, "funcionarios": [], "items": {}})
        bloque["funcionarios"].append(r)
        for fila in r["filas"]:
            ip = fila["indicador_periodo"]
            item = bloque["items"].setdefault(ip.pk, {"indicador": ip, "meta": CERO, "logrado": CERO, "n": 0})
            item["meta"] += Decimal(fila["meta_ajustada"])
            item["logrado"] += Decimal(fila["avance"])
            item["n"] += 1
    bloques = []
    for bloque in sorted(por_cargo.values(), key=lambda b: b["cargo"].nombre):
        items = list(bloque["items"].values())
        for item in items:
            if item["indicador"].tipo_calculo == "PORCENTAJE_TUBO":  # promedio, no suma de porcentajes
                item["meta"] = calculos.redondear(item["meta"] / item["n"])
                item["logrado"] = calculos.redondear(item["logrado"] / item["n"])
            item["pct"] = calculos.cumplimiento_item(item["logrado"], item["meta"], 10**6)
        totales = [r["total"] for r in bloque["funcionarios"] if r["con_matriz"]]
        bloques.append({
            "cargo": bloque["cargo"],
            "funcionarios": bloque["funcionarios"],
            "items": sorted(items, key=lambda i: i["indicador"].nombre),
            "promedio": calculos.redondear(sum(totales, CERO) / len(totales)) if totales else CERO,
        })
    return bloques


def rezagados(funcionarios, periodo, hoy, incluir_ambar=False):
    """HU-21: funcionarios bajo el umbral (ROJO), opcionalmente también los ÁMBAR."""
    colores = {"ROJO", "AMBAR"} if incluir_ambar else {"ROJO"}
    filas = calculos.resultados_funcionarios(funcionarios, periodo, hoy=hoy)
    return sorted((r for r in filas if r["semaforo"] in colores), key=lambda r: r["total"])


def porcentaje_tubo_delegacion(delegacion, periodo):
    qs = Compromiso.objects.vigentes().filter(delegacion=delegacion, periodo=periodo)
    return porcentaje(qs.filter(estado=Compromiso.Estado.REALIZADO).count(), qs.count())
