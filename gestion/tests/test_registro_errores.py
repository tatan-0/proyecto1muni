"""Los errores 500 quedan en el log del servidor (D-089). Datos ficticios."""
import logging
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse


class RegistroErroresTests(TestCase):
    def test_django_request_escribe_en_stderr(self):
        manejadores = logging.getLogger("django.request").handlers
        self.assertTrue(any(isinstance(m, logging.StreamHandler) for m in manejadores))
        self.assertFalse(logging.getLogger("django.request").propagate)

    @override_settings(DEBUG=False)
    def test_error_500_queda_registrado_con_traceback(self):
        usuario = get_user_model().objects.create_superuser("admin_log_ficticio", password="x-Clave-log-123")
        cliente = Client(raise_request_exception=False)
        cliente.force_login(usuario)
        with patch("gestion.views.tubo.servicio.puede_crear", side_effect=RuntimeError("falla ficticia")), \
                self.assertLogs("django.request", level="ERROR") as registro:
            respuesta = cliente.get(reverse("gestion:compromiso_crear"))
        self.assertEqual(respuesta.status_code, 500)
        self.assertIn("falla ficticia", "\n".join(registro.output))
        self.assertIn("Traceback", "\n".join(registro.output))
