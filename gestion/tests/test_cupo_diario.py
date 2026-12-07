"""Fase 6: máximo diario visible (regla 3) y su endpoint JSON."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from gestion.models import Funcionario, Gestion
from gestion.services.gestiones import cupo_diario

HOY = date(2026, 12, 3)  # jueves dentro del período demo abierto


@patch("django.utils.timezone.localdate", return_value=HOY)
class CupoDiarioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 5)):
            call_command("load_demo_data", verbosity=0)

    def setUp(self):
        cache.clear()
        self.valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        Gestion.objects.filter(funcionario=self.valentina, fecha=HOY).delete()
        self.client.force_login(self.valentina.usuario)

    def registrar(self, n, funcionario=None):
        funcionario = funcionario or self.valentina
        for i in range(n):
            Gestion.objects.create(funcionario=funcionario, fecha=HOY, titulo=f"Gestión ficticia {i}",
                                   creado_por=funcionario.usuario)

    def test_servicio_cuenta_por_fecha_y_estado(self, _):
        self.assertEqual(cupo_diario(self.valentina, HOY)["estado"], "libre")
        self.registrar(6)
        c = cupo_diario(self.valentina, HOY)
        self.assertEqual((c["registradas"], c["maximo"], c["restantes"], c["estado"]), (6, 7, 1, "casi"))
        self.registrar(1)
        self.assertEqual(cupo_diario(self.valentina, HOY)["estado"], "lleno")

    def test_con_6_aviso_ambar(self, _):
        self.registrar(6)
        r = self.client.get(reverse("gestion:registrar_gestion"))
        self.assertContains(r, "Hoy llevas 6 de 7 gestiones")
        self.assertContains(r, "sgr-cupo--casi")
        self.assertContains(r, "Te queda 1 gestión")
        self.assertNotContains(r, 'id="sgr-guardar-gestion" disabled')

    def test_con_7_boton_deshabilitado(self, _):
        self.registrar(7)
        r = self.client.get(reverse("gestion:registrar_gestion"))
        self.assertContains(r, "Hoy llevas 7 de 7 gestiones")
        self.assertContains(r, "sgr-cupo--lleno")
        self.assertContains(r, 'id="sgr-guardar-gestion" disabled')

    def test_la_octava_se_rechaza_en_el_servidor(self, _):
        self.registrar(7)
        r = self.client.post(reverse("gestion:registrar_gestion"), {
            "tipo": Gestion.Tipo.ACTIVIDAD, "accion": Gestion.Accion.REALIZACION, "fecha": HOY.isoformat(),
            "titulo": "Octava gestión ficticia",
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Ya se alcanzó el máximo de 7 gestiones para este día.")
        self.assertContains(r, "llevas 7 de 7 gestiones")
        self.assertEqual(Gestion.objects.filter(funcionario=self.valentina, fecha=HOY).count(), 7)

    def test_endpoint_json_por_fecha(self, _):
        self.registrar(6)
        r = self.client.get(reverse("gestion:cupo_diario"), {"fecha": HOY.isoformat()})
        self.assertEqual(r.json(), {"fecha": "2026-12-03", "registradas": 6, "maximo": 7, "restantes": 1, "estado": "casi"})
        otro_dia = self.client.get(reverse("gestion:cupo_diario"), {"fecha": "2026-12-01"}).json()
        self.assertEqual(otro_dia["registradas"],
                         Gestion.objects.filter(funcionario=self.valentina, fecha=date(2026, 12, 1)).count())

    def test_endpoint_solo_cuenta_las_propias(self, _):
        otro = Funcionario.objects.exclude(pk=self.valentina.pk).filter(usuario__isnull=False).first()
        Gestion.objects.filter(funcionario=otro, fecha=HOY).delete()
        self.registrar(3, funcionario=otro)
        r = self.client.get(reverse("gestion:cupo_diario"), {"fecha": HOY.isoformat(), "funcionario": otro.pk})
        self.assertEqual(r.json()["registradas"], 0)

    def test_endpoint_protegido(self, _):
        self.client.logout()
        r = self.client.get(reverse("gestion:cupo_diario"))
        self.assertEqual(r.status_code, 302)
        sin_perfil = get_user_model().objects.create_user("sin_perfil_cupo", password="x-Clave-123")
        self.client.force_login(sin_perfil)
        self.assertEqual(self.client.get(reverse("gestion:cupo_diario")).status_code, 403)
        self.client.force_login(self.valentina.usuario)
        self.assertEqual(self.client.get(reverse("gestion:cupo_diario"), {"fecha": "31-12-2026"}).status_code, 400)
        self.assertEqual(self.client.post(reverse("gestion:cupo_diario")).status_code, 405)

    def test_ayudas_de_reglas_que_no_suman(self, _):
        r = self.client.get(reverse("gestion:registrar_gestion"))
        self.assertContains(r, "(regla 1)")
        self.assertContains(r, "(regla 2)")
        self.assertContains(r, "(regla 5)")
