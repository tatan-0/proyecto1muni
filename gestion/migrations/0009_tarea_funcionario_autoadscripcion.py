import django.db.models
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0008_fusion_con_main"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tarea",
            name="profesional",
            field=models.ForeignKey(
                blank=True,
                limit_choices_to={"groups__name__in": ("PROFESIONAL", "FUNCIONARIO")},
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="tareas_asignadas",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
