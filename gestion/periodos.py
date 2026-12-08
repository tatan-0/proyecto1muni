from datetime import timedelta


def rango_trimestre(hoy):
    """Devuelve (primer día, último día) del trimestre al que pertenece 'hoy'."""
    mes_inicio = 3 * ((hoy.month - 1) // 3) + 1
    desde = hoy.replace(month=mes_inicio, day=1)
    primero_ultimo_mes = hoy.replace(month=mes_inicio + 2, day=1)
    hasta = (primero_ultimo_mes + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return desde, hasta

def dias_habiles(desde, hasta):
    """Días computables: lunes a viernes entre ambas fechas, inclusive."""
    if hasta < desde:
        return 0
    semanas, resto = divmod((hasta - desde).days + 1, 7)
    dias = semanas * 5
    for i in range(resto):
        if (desde + timedelta(days=semanas * 7 + i)).weekday() < 5:
            dias += 1
    return dias


def fechas_habiles(desde, hasta):
    """Conjunto de fechas hábiles (lunes a viernes) entre ambas fechas, inclusive."""
    actual, dias = desde, set()
    while actual <= hasta:
        if actual.weekday() < 5:
            dias.add(actual)
        actual += timedelta(days=1)
    return dias
