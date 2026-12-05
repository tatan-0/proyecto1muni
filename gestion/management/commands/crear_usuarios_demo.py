import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestion.forms_usuarios import NOMBRES_ROL, asignar_rol
from gestion.models import Cargo, Delegacion, Funcionario, PerfilUsuario

# (usuario, rol, nombre, apellido, cargo de la ficha SGR o None si no tiene ficha)
CUENTAS_DEMO = (
    ("admin_sgr", "ADMINISTRADOR", "Ana", "Administradora", None),
    ("coord_sgr", "COORDINADOR", "Carlos", "Coordinador", None),
    ("delegado_sgr", "DELEGADO", "Diana", "Delegada", "Delegado"),
    ("verificador_sgr", "VERIFICADOR", "Víctor", "Verificador", "Planificación y Control"),
    ("prof_sgr", "FUNCIONARIO", "Pedro", "Profesional", "Territorial OO.CC."),
    ("consulta_sgr", "CONSULTA", "Clara", "Consulta", None),
)


class Command(BaseCommand):
    help = "Crea los grupos de roles y una cuenta de demostración por rol, con delegación asignada."

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("SGR_DEMO_PASSWORD")
        if not password:
            raise CommandError("Define la variable de entorno SGR_DEMO_PASSWORD.")
        User = get_user_model()
        sector_demo, _ = Delegacion.objects.get_or_create(
            nombre="Delegación Rural",
            defaults={"descripcion_territorial": "Sector de demostración.", "activo": True},
        )
        for nombre in NOMBRES_ROL:
            Group.objects.get_or_create(name=nombre)

        for username, rol, nombre, apellido, cargo_nombre in CUENTAS_DEMO:
            user, creado = User.objects.get_or_create(
                username=username,
                defaults={"first_name": nombre, "last_name": apellido},
            )
            if creado:
                user.set_password(password)
                user.save()
            asignar_rol(user, rol)
            PerfilUsuario.objects.update_or_create(usuario=user, defaults={"sector": sector_demo})
            if cargo_nombre:
                cargo, _ = Cargo.objects.get_or_create(nombre=cargo_nombre, defaults={"activo": True})
                Funcionario.objects.get_or_create(
                    usuario=user,
                    defaults={
                        "nombre": f"{nombre} {apellido} (ficticio)",
                        "cargo": cargo,
                        "delegacion": sector_demo,
                        "activo": True,
                    },
                )
            self.stdout.write(self.style.SUCCESS(f"{username} -> {rol} ({sector_demo})"))
