import os
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

CLAVE = "ClaveDemo-Test-2026!"


class RolesYDatosSensiblesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_demo_data")
        with mock.patch.dict(os.environ, {"API_DEMO_PASSWORD": CLAVE}):
            call_command("crear_usuarios_api")

    def _cliente(self, username):
        cliente = APIClient()
        respuesta = cliente.post(
            "/api/token/",
            {"username": username, "password": CLAVE},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {respuesta.json()['access']}")
        return cliente

    def test_funcionario_no_ve_campos_sensibles_en_funcionarios(self):
        respuesta = self._cliente("api_funcionario").get("/api/funcionarios/")
        self.assertEqual(respuesta.status_code, 200)
        resultados = respuesta.json()["results"]
        self.assertTrue(resultados)
        for item in resultados:
            self.assertNotIn("usuario_email", item)
            self.assertNotIn("usuario_username", item)

    def test_administrador_si_ve_campos_sensibles_en_funcionarios(self):
        respuesta = self._cliente("api_admin").get("/api/funcionarios/")
        self.assertEqual(respuesta.status_code, 200)
        resultados = respuesta.json()["results"]
        self.assertTrue(resultados)
        self.assertIn("usuario_email", resultados[0])
        self.assertIn("usuario_username", resultados[0])

    def test_funcionario_no_puede_crear_funcionarios(self):
        respuesta = self._cliente("api_funcionario").post(
            "/api/funcionarios/", {"nombre": "Prueba"}, format="json"
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()["error"], "prohibido")

    def test_delegado_no_puede_crear_funcionarios(self):
        respuesta = self._cliente("api_delegado").post(
            "/api/funcionarios/", {"nombre": "Prueba"}, format="json"
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_sin_token_recibe_401_al_crear_funcionarios(self):
        respuesta = APIClient().post(
            "/api/funcionarios/", {"nombre": "Prueba"}, format="json"
        )
        self.assertEqual(respuesta.status_code, 401)
