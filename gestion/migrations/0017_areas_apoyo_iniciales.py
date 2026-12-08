from django.db import migrations

AREAS = (
    ("DISERCO", "Dirección de Servicios a la Comunidad"),
    ("Tránsito", "Dirección de Tránsito"),
    ("Alumbrado", "Alumbrado público"),
    ("OROC", "Oficina de Relaciones con Organizaciones Comunitarias"),
    ("Social", "Desarrollo social"),
    ("Seguridad", "Seguridad pública"),
)


def sembrar(apps, schema_editor):
    AreaApoyo = apps.get_model("gestion", "AreaApoyo")
    for nombre, descripcion in AREAS:
        AreaApoyo.objects.get_or_create(nombre=nombre, defaults={"descripcion": descripcion})


class Migration(migrations.Migration):
    dependencies = [("gestion", "0016_tubo_compromisos")]
    operations = [migrations.RunPython(sembrar, migrations.RunPython.noop)]
