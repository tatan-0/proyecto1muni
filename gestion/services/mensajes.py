"""Mensajes explícitos, con números, para el funcionario y el delegado (fase 4).

Funciones puras: reciben datos ya calculados por `calculos`, `panel` y `series`, y devuelven texto.
No recalculan fórmulas; solo restan, dividen y redondean para decir "cuánto falta".
Cada mensaje es un dict {"nivel": "ok" | "info" | "aviso" | "alerta", "texto": str}.
"""
import math
from decimal import Decimal

from gestion.services.calculos import CIEN, _d

OK, INFO, AVISO, ALERTA = "ok", "info", "aviso", "alerta"


def _m(nivel, texto):
    return {"nivel": nivel, "texto": texto}


def _n(valor, decimales=1):
    """Número en formato chileno: coma decimal, sin decimales sobrantes."""
    v = round(float(valor), decimales)
    if v == int(v):
        return f"{int(v):,}".replace(",", ".")
    texto = f"{v:,.{decimales}f}".rstrip("0")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _plural(n, singular, plural=None):
    return singular if n == 1 else (plural or singular + "s")


def _techo(valor):
    return int(math.ceil(float(valor) - 1e-9))


# --- Por ítem ------------------------------------------------------------------------
def mensaje_item(tarjeta, esperado_pct, dias_restantes, tope_item_pct):
    """Qué falta en un ítem: para la meta, para ir al día, cuánto margen queda hasta el tope."""
    meta = _d(tarjeta["meta_ajustada"])
    avance = _d(tarjeta["avance"])
    cumplimiento = _d(tarjeta["cumplimiento_pct"])
    tope = _d(tope_item_pct)

    if tarjeta.get("es_directo"):
        if avance:
            return _m(OK, "Cumplido: este ítem ya está al 100 %.")
        return _m(AVISO, "Pendiente: basta con 1 gestión aprobada en el período para cumplir este ítem.")

    if tarjeta.get("es_porcentaje"):
        if avance >= meta:
            return _m(OK, f"El tubo va en {_n(avance)} % realizado y ya supera la meta del {_n(meta)} %.")
        return _m(AVISO, f"El tubo va en {_n(avance)} % realizado; faltan {_n(meta - avance)} puntos para la meta del "
                         f"{_n(meta)} %. Cierra compromisos pendientes para subirlo.")

    # Conteo de gestiones.
    if cumplimiento >= tope:
        return _m(INFO, f"Llegaste al tope de {_n(tope, 0)} % ({_n(avance, 0)} de {_n(meta, 0)}): las gestiones nuevas de "
                        "este ítem ya no suman. Conviene enfocarse en otro ítem.")
    maximo_util = _techo(meta * tope / CIEN)
    if cumplimiento >= CIEN:
        margen = max(maximo_util - int(avance), 0)
        return _m(OK, f"Meta cumplida ({_n(avance, 0)} de {_n(meta, 0)}). Aún suman {margen} "
                      f"{_plural(margen, 'gestión', 'gestiones')} más antes del tope de {_n(tope, 0)} %.")
    faltan = max(_techo(meta) - int(avance), 0)
    partes = [f"Te {_plural(faltan, 'falta', 'faltan')} {faltan} {_plural(faltan, 'gestión aprobada', 'gestiones aprobadas')} "
              f"para la meta ({_n(avance, 0)} de {_n(meta, 0)})"]
    if dias_restantes and faltan:
        quedan = f"en los {dias_restantes} {_plural(dias_restantes, 'día hábil', 'días hábiles')} que quedan"
        if faltan >= dias_restantes:
            partes.append(f"≈ {_n(_d(faltan) / _d(dias_restantes))} por día {quedan}")
        else:
            partes.append(f"≈ 1 cada {_n(_d(dias_restantes) / _d(faltan))} días {quedan}")
    texto = "; ".join(partes) + "."
    al_dia = max(_techo(meta * _d(esperado_pct) / CIEN) - int(avance), 0)
    if al_dia:
        texto += f" Para ir al día con lo esperado ({_n(esperado_pct)} %) necesitas {al_dia} más."
    pendiente = tarjeta.get("pendiente") or 0
    if pendiente:
        texto += (f" Tienes {pendiente} {_plural(pendiente, 'pendiente')} de validar: si se aprueban, "
                  f"faltarían {max(faltan - pendiente, 0)}.")
    return _m(ALERTA if al_dia else AVISO, texto)


# --- Total del período ------------------------------------------------------------------
def mensaje_semaforo(total, esperado, semaforo, umbral_ambar_pct):
    """El semáforo siempre con texto: dónde estoy frente a lo esperado y cuánto falta para el color siguiente."""
    total, esperado = _d(total), _d(esperado)
    diferencia = total - esperado
    if semaforo == "SIN_MATRIZ":
        return _m(INFO, "Tu cargo no tiene ítems de la matriz SGR en este período: no hay semáforo de cumplimiento.")
    if semaforo == "VERDE":
        return _m(OK, f"Semáforo verde: llevas {_n(total)} % y lo esperado a hoy es {_n(esperado)} % "
                      f"({_n(diferencia)} puntos sobre lo esperado).")
    if semaforo == "AMBAR":
        return _m(AVISO, f"Semáforo ámbar: llevas {_n(total)} % y lo esperado a hoy es {_n(esperado)} %. "
                         f"Te faltan {_n(-diferencia)} puntos para volver a verde.")
    limite_ambar = esperado * _d(umbral_ambar_pct) / CIEN
    return _m(ALERTA, f"Semáforo rojo: llevas {_n(total)} % y lo esperado a hoy es {_n(esperado)} %. "
                      f"Te faltan {_n(limite_ambar - total)} puntos para pasar a ámbar ({_n(umbral_ambar_pct, 0)} % de lo "
                      f"esperado) y {_n(-diferencia)} para verde.")


def mensaje_proyeccion(total, proyeccion, dias_restantes):
    """Al ritmo actual, ¿con cuánto cierro? Y si no llego al 100 %, cuánto necesito por día."""
    if proyeccion is None:
        return _m(INFO, "Aún no hay días hábiles transcurridos para proyectar el cierre del período.")
    proyeccion, total = _d(proyeccion), _d(total)
    if proyeccion >= CIEN:
        return _m(OK, f"Al ritmo actual cerrarías el período con {_n(min(proyeccion, Decimal('999')))} %: llegas a la meta.")
    faltan = CIEN - total
    texto = f"Al ritmo actual cerrarías el período con {_n(proyeccion)} %."
    if dias_restantes:
        texto += (f" Para llegar al 100 % necesitas sumar {_n(faltan)} puntos en {dias_restantes} "
                  f"{_plural(dias_restantes, 'día hábil', 'días hábiles')} (≈ {_n(faltan / _d(dias_restantes), 2)} por día).")
    else:
        texto += " El período ya no tiene días hábiles por delante."
    return _m(ALERTA if proyeccion < 80 else AVISO, texto)


# --- Validación de una gestión ----------------------------------------------------------
def razones_no_contabilizable(gestion):
    """Por qué una gestión no suma aunque se apruebe (reglas 1, 2 y 5 de Octubre)."""
    G = type(gestion)
    razones = []
    if gestion.tipo == G.Tipo.OTRA:
        razones.append("es de tipo \"otra gestión\" (regla 1)")
    if gestion.accion != G.Accion.REALIZACION:
        razones.append("es de coordinación, no de realización (regla 2)")
    if not gestion.indicador_id:
        razones.append("no tiene ítem asociado")
    elif gestion.funcionario_id and gestion.indicador.cargo_id != gestion.funcionario.cargo_id:
        razones.append("el ítem no corresponde al cargo del funcionario")
    if gestion.usuario_es_delegado:
        razones.append("el usuario atendido es delegado (regla 5)")
    if not gestion.tarea_id and not (gestion.usuario_nombre.strip() and gestion.usuario_telefono.strip()):
        razones.append("falta el nombre o el teléfono del usuario atendido (regla 5)")
    return razones


def mensaje_validacion(gestion):
    """Estado de validación explicado: si suma, por qué no, y qué hacer."""
    E = type(gestion).EstadoValidacion
    codigo = gestion.codigo_evidencia or "Tu gestión"
    razones = razones_no_contabilizable(gestion)
    nota = f" Observación: {gestion.observacion_validacion.strip()}" if gestion.observacion_validacion.strip() else ""
    if razones:
        aviso = f" Aunque se apruebe, no suma porque {', '.join(razones)}."
    else:
        aviso = ""
    if gestion.estado_validacion == E.APROBADA:
        if razones:
            return _m(INFO, f"{codigo} está aprobada, pero no suma al avance porque {', '.join(razones)}.")
        return _m(OK, f"{codigo} está aprobada y suma 1 al ítem {gestion.indicador}.")
    if gestion.estado_validacion == E.RECHAZADA:
        return _m(ALERTA, f"{codigo} fue rechazada y no suma al avance.{nota}")
    if gestion.estado_validacion == E.CORRECCION:
        return _m(AVISO, f"{codigo} necesita corrección: corrígela y vuelve a enviarla para que se valide.{nota}{aviso}")
    return _m(INFO, f"{codigo} está pendiente de validación: no suma hasta que se apruebe.{aviso}")


# --- Tubo (resultado colectivo) ---------------------------------------------------------
def mensaje_tubo(realizados, total, umbral_pct):
    """Cuántos compromisos faltan para que el tubo llegue al umbral colectivo (regla 10)."""
    umbral = _d(umbral_pct)
    if not total:
        return _m(INFO, "El tubo no tiene compromisos en este período.")
    pct = _d(realizados) / _d(total) * CIEN
    necesarios = _techo(_d(total) * umbral / CIEN)
    faltan = max(necesarios - realizados, 0)
    if not faltan:
        return _m(OK, f"El tubo lleva {realizados} de {total} compromisos realizados ({_n(pct)} %) y cumple el "
                      f"{_n(umbral, 0)} % colectivo.")
    return _m(AVISO, f"El tubo lleva {realizados} de {total} compromisos realizados ({_n(pct)} %). "
                     f"{_plural(faltan, 'Falta', 'Faltan')} {faltan} {_plural(faltan, 'compromiso')} para llegar al "
                     f"{_n(umbral, 0)} % colectivo.")


# --- Conjunto para el panel del funcionario ------------------------------------------------
def mensajes_panel(panel, proyeccion, umbral_ambar_pct):
    """Agrega `mensaje` a cada tarjeta y devuelve los mensajes del resumen (semáforo y proyección)."""
    r = panel["resultado"]
    for t in panel["tarjetas"]:
        t["mensaje"] = mensaje_item(t, panel["esperado"], panel["dias_restantes"], panel["tope_item_pct"])
    return [
        mensaje_semaforo(r["total"], r["esperado"], r["semaforo"], umbral_ambar_pct),
        mensaje_proyeccion(r["total"], proyeccion, panel["dias_restantes"]),
    ]
