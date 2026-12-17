import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestion.models import Cargo, Delegacion, Funcionario

USUARIOS = (
    ("api_admin", "ADMINISTRADOR", "Administrador API (demostración)"),
    ("api_delegado", "DELEGADO", "Delegado API (demostración)"),
    ("api_funcionario", "FUNCIONARIO", "Funcionario API (demostración)"),
)


class Command(BaseCommand):
    help = (
        "Crea tres cuentas de demostración (administrador, delegado y funcionario) para probar la API y Swagger. "
        "La contraseña se toma de la variable de entorno API_DEMO_PASSWORD; no se guarda en el código. "
        "Requiere haber ejecutado antes load_demo_data."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("API_DEMO_PASSWORD", "")
        if len(password) < 12:
            raise CommandError("Define API_DEMO_PASSWORD (mínimo 12 caracteres) en el entorno.")
        delegacion = Delegacion.objects.filter(activo=True).order_by("id").first()
        cargo = Cargo.objects.filter(activo=True).order_by("id").first()
        if delegacion is None or cargo is None:
            raise CommandError("Faltan delegaciones o cargos activos. Ejecuta primero: python manage.py load_demo_data")

        User = get_user_model()
        for username, rol, nombre in USUARIOS:
            grupo, _ = Group.objects.get_or_create(name=rol)
            usuario, _ = User.objects.get_or_create(username=username, defaults={"is_active": True})
            usuario.set_password(password)
            usuario.is_active = True
            usuario.save()
            usuario.groups.set([grupo])
            if rol != "ADMINISTRADOR":
                Funcionario.objects.update_or_create(
                    usuario=usuario,
                    defaults={"nombre": nombre, "cargo": cargo, "delegacion": delegacion, "activo": True},
                )
            self.stdout.write(f"Cuenta lista: {username} ({rol})")
        self.stdout.write(self.style.SUCCESS("Cuentas de demostración de la API creadas o actualizadas."))
