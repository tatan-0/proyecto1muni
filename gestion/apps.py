from django.apps import AppConfig


class GestionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gestion"
    verbose_name = "Gestión SGR"

    def ready(self):
        from gestion.permissions import conectar_senales

        conectar_senales()
