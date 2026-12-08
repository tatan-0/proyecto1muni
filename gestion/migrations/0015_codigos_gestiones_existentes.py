"""Asigna código de evidencia a las gestiones históricas.

Las gestiones existentes quedan PENDIENTE (valor por defecto del campo): desde esta
versión solo una gestión APROBADA suma avance (ver docs/decisiones.md D-014).
"""
from django.db import migrations


def asignar_codigos(apps, schema_editor):
    Gestion = apps.get_model("gestion", "Gestion")
    correlativos = {}
    for gestion in Gestion.objects.filter(codigo_evidencia__isnull=True).select_related(
        "funcionario__cargo"
    ).order_by("creado_en", "pk"):
        prefijo = gestion.funcionario.cargo.prefijo or "GES"
        if prefijo not in correlativos:
            existentes = Gestion.objects.filter(codigo_evidencia__startswith=prefijo).values_list(
                "codigo_evidencia", flat=True
            )
            correlativos[prefijo] = max(
                (int(c.rsplit("-", 1)[1]) for c in existentes if c.rsplit("-", 1)[-1].isdigit()),
                default=0,
            )
        correlativos[prefijo] += 1
        gestion.codigo_evidencia = f"{prefijo}{gestion.fecha:%m%d}-{correlativos[prefijo]:04d}"
        gestion.save(update_fields=["codigo_evidencia"])


class Migration(migrations.Migration):
    dependencies = [("gestion", "0014_codigo_evidencia_validacion")]

    operations = [migrations.RunPython(asignar_codigos, migrations.RunPython.noop)]
