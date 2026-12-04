import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0009_tarea_funcionario_autoadscripcion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tarea",
            name="delegado",
            field=models.ForeignKey(
                limit_choices_to=(
                    models.Q(groups__name__in=("DELEGADO", "COORDINADOR", "ADMINISTRADOR"))
                    | models.Q(is_superuser=True)
                ),
                on_delete=django.db.models.deletion.PROTECT,
                related_name="tareas_a_revisar",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
