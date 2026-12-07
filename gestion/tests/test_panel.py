"""Panel del funcionario — fase 2: "Mis metas del período"."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gestion.models import Funcionario, PeriodoMedicion
from gestion.services import panel

HOY = date(2026, 12, 5)


class EstadoItemTests(SimpleTestCase):
    def test_estados(self):
        self.assertEqual(panel.estado_item(Decimal("120"), 30, Decimal("50"), 120), panel.TOPE)
        self.assertEqual(panel.estado_item(Decimal("100"), 10, Decimal("50"), 120), panel.CUMPLIDA)
        self.assertEqual(panel.estado_item(Decimal("0"), 0, Decimal("50"), 120), panel.SIN_AVANCE)
        self.assertEqual(panel.estado_item(Decimal("60"), 6, Decimal("50"), 120), panel.EN_CAMINO)
        self.assertEqual(panel.estado_item(Decimal("40"), 4, Decimal("50"), 120), panel.ATRASADO)

    def test_barra_y_dias(self):
        self.assertEqual(panel.posicion_barra(60, 120), Decimal("50.00"))
        self.assertEqual(panel.posicion_barra(200, 120), Decimal("100.00"))
        self.assertEqual(panel.posicion_barra(-5, 120), Decimal("0.00"))
        self.assertEqual(panel.dias_restantes(42, 61), 19)
        self.assertEqual(panel.dias_restantes(70, 61), 0)


@patch("django.utils.timezone.localdate", return_value=HOY)
class PanelDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)

    def setUp(self):
        self.valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        self.periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))

    def test_panel_de_valentina(self, _):
        p = panel.panel_metas(self.valentina, self.periodo, HOY)
        self.assertEqual(p["dias_restantes"], 19)
        self.assertEqual((p["dias_transcurridos"], p["dias_disponibles"]), (42, 61))
        por_nombre = {t["nombre"]: t for t in p["tarjetas"]}
        self.assertEqual(por_nombre["Gestión de talleres y actividades"]["pendiente"], 1)
        self.assertEqual(por_nombre["Conformación de organizaciones"]["estado"], panel.SIN_AVANCE)
        self.assertEqual(por_nombre["Emergencia"]["estado"], panel.CUMPLIDA)
        self.assertEqual(por_nombre["Atención usuario teléfono y presencial"]["estado"], panel.ATRASADO)
        self.assertTrue(por_nombre["Atención usuario teléfono y presencial"]["ajustada_por_ausencia"])
        self.assertEqual(p["resultado"]["total"], Decimal("56.18"))

    def test_dashboard_muestra_mis_metas_al_propio_funcionario(self, _):
        self.client.force_login(self.valentina.usuario)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "Mis metas del período")
        self.assertContains(r, "Días hábiles restantes")
        self.assertContains(r, "Atrasado")

    def test_cargo_sin_matriz_muestra_mensaje(self, _):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from gestion.models import Cargo
        u = get_user_model().objects.create_user("delegada_panel", password="x-Clave-123")
        u.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        Funcionario.objects.create(usuario=u, nombre="Delegada Panel", cargo=Cargo.objects.get(nombre="Delegado"),
                                   delegacion=self.valentina.delegacion)
        self.client.force_login(u)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "no tiene ítems de la matriz SGR")


class SinPeriodoTests(TestCase):
    def test_mensaje_sin_periodo(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from gestion.models import Cargo, Delegacion
        u = get_user_model().objects.create_user("func_sp", password="x-Clave-123")
        u.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        Funcionario.objects.create(usuario=u, nombre="Func SP", cargo=Cargo.objects.create(nombre="C sp", prefijo="CSP"),
                                   delegacion=Delegacion.objects.create(nombre="D sp"))
        self.client.force_login(u)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "No hay un período de medición vigente")

    def test_funcionario_con_ficha_parte_en_el_dashboard(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from gestion.models import Cargo, Delegacion
        from gestion.views.auth import destino_inicial
        u = get_user_model().objects.create_user("func_dest", password="x-Clave-123")
        u.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        self.assertEqual(destino_inicial(u), reverse("gestion:mis_tareas"))
        Funcionario.objects.create(usuario=u, nombre="Func D", cargo=Cargo.objects.create(nombre="C d", prefijo="CDD"),
                                   delegacion=Delegacion.objects.create(nombre="D d"))
        self.assertEqual(destino_inicial(u), reverse("gestion:dashboard"))
