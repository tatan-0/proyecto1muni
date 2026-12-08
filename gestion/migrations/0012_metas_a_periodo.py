"""Crea un PeriodoMedicion por cada trimestre usado en MetaIndividual y enlaza las metas.

Los trimestres ya terminados quedan CERRADOS (sin snapshot, porque no había cálculo
versionado entonces; ver docs/decisiones.md D-010). En cada período creado se copian
los indicadores activos, igual que al crear un período desde la pantalla.
"""
from datetime import date, timedelta

from django.db import migrations


def _rango(anio, trimestre):
    mes = 3 * (trimestre - 1) + 1
    inicio = date(anio, mes, 1)
    siguiente = date(anio + 1, 1, 1) if trimestre == 4 else date(anio, mes + 3, 1)
    return inicio, siguiente - timedelta(days=1)


def metas_a_periodo(apps, schema_editor):
    MetaIndividual = apps.get_model("gestion", "MetaIndividual")
    PeriodoMedicion = apps.get_model("gestion", "PeriodoMedicion")
    Indicador = apps.get_model("gestion", "Indicador")
    IndicadorPeriodo = apps.get_model("gestion", "IndicadorPeriodo")
    hoy = date.today()
    pares = MetaIndividual.objects.values_list("anio", "trimestre").distinct()
    for anio, trimestre in sorted(set(pares)):
        inicio, termino = _rango(anio, trimestre)
        periodo, creado = PeriodoMedicion.objects.get_or_create(
            nombre=f"{anio} · T{trimestre}",
            defaults={
                "fecha_inicio": inicio,
                "fecha_termino": termino,
                "estado": "CERRADO" if termino < hoy else "ABIERTO",
            },
        )
        if creado:
            for ind in Indicador.objects.filter(activo=True):
                IndicadorPeriodo.objects.get_or_create(
                    periodo=periodo,
                    indicador=ind,
                    defaults={
                        "cargo_id": ind.cargo_id,
                        "nombre": ind.nombre,
                        "ponderador": ind.ponderador,
                        "meta": ind.meta_trimestral,
                        "tipo_calculo": ind.tipo_calculo,
                    },
                )
        MetaIndividual.objects.filter(anio=anio, trimestre=trimestre).update(periodo=periodo)


def periodo_a_metas(apps, schema_editor):
    MetaIndividual = apps.get_model("gestion", "MetaIndividual")
    for meta in MetaIndividual.objects.select_related("periodo").exclude(periodo=None):
        meta.anio = meta.periodo.fecha_inicio.year
        meta.trimestre = (meta.periodo.fecha_inicio.month - 1) // 3 + 1
        meta.save(update_fields=["anio", "trimestre"])


class Migration(migrations.Migration):
    dependencies = [("gestion", "0011_periodo_medicion")]

    operations = [migrations.RunPython(metas_a_periodo, periodo_a_metas)]
