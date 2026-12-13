from django.core.management.base import BaseCommand

from gestion.services.respaldo import crear_respaldo, destino_por_defecto


class Command(BaseCommand):
    help = "Respalda datos y archivos del SGR en un ZIP y conserva solo los últimos (D-078)."

    def add_arguments(self, parser):
        parser.add_argument("--destino", help=f"Carpeta de respaldos (por defecto {destino_por_defecto()}).")
        parser.add_argument("--conservar", type=int, default=7, help="Cuántos respaldos guardar (por defecto 7).")

    def handle(self, *args, **options):
        ruta, n_archivos, borrados = crear_respaldo(options["destino"], options["conservar"])
        self.stdout.write(self.style.SUCCESS(f"Respaldo creado: {ruta}"))
        self.stdout.write(f"Archivos de evidencia incluidos: {n_archivos}")
        if borrados:
            self.stdout.write(f"Respaldos antiguos borrados: {len(borrados)}")
