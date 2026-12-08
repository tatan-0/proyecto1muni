from django.db import migrations

CATALOGO = {
    "INFORMES SOCIALES": ["Informe aporte económico", "Informe aporte material", "Informe institución"],
    "GESTIÓN DE SUBSIDIOS": ["IPS", "PGU", "SUF", "SAP"],
    "DERIVACIONES": [],
    "OTRAS GESTIONES SOCIALES": [],
}


def sembrar(apps, schema_editor):
    TipoAtencion = apps.get_model("gestion", "TipoAtencion")
    SubAtencion = apps.get_model("gestion", "SubAtencion")
    for tipo, subs in CATALOGO.items():
        t, _ = TipoAtencion.objects.get_or_create(nombre=tipo)
        for nombre in subs:
            SubAtencion.objects.get_or_create(tipo=t, nombre=nombre)


class Migration(migrations.Migration):
    dependencies = [("gestion", "0019_atencion_social")]
    operations = [migrations.RunPython(sembrar, migrations.RunPython.noop)]
