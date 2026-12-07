"""Fase 5: alertas propias del funcionario y campana del menú."""
from datetime import date, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from gestion.models import Ausencia, Funcionario, Gestion, PeriodoMedicion
from gestion.services import alertas

HOY = date(2026, 12, 5)


def habil_siguiente(dia, n=1):
    while n:
        dia += timedelta(days=1)
        if dia.weekday() < 5:
            n -= 1
    return dia


@patch("django.utils.timezone.localdate", return_value=HOY)
class AlertasFuncionarioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)

    def setUp(self):
        cache.clear()
        self.valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        self.periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))
        # Último día hábil con gestiones; se quitan las posteriores (de fin de semana) y las ausencias desde ese día.
        self.ultima = max(d for d in Gestion.objects.filter(funcionario=self.valentina).values_list("fecha", flat=True)
                          if d.weekday() < 5)
        Gestion.objects.filter(funcionario=self.valentina, fecha__gt=self.ultima).delete()
        Ausencia.objects.filter(funcionario=self.valentina, fecha_hasta__gte=self.ultima).delete()

    def tipos(self, hoy):
        return {a["tipo"]: a for a in alertas.alertas_funcionario(self.valentina, self.periodo, hoy)}

    def test_dias_habiles_sin_ingreso_cuenta_solo_habiles(self, _):
        self.assertEqual(alertas.dias_habiles_sin_ingreso(self.valentina, self.periodo, habil_siguiente(self.ultima))[0], 0)
        dias, ultima = alertas.dias_habiles_sin_ingreso(self.valentina, self.periodo, habil_siguiente(self.ultima, 4))
        self.assertEqual((dias, ultima), (3, self.ultima))

    def test_las_ausencias_no_cuentan_como_dias_sin_ingreso(self, _):
        hoy = habil_siguiente(self.ultima, 4)
        ausente = habil_siguiente(self.ultima, 2)
        Ausencia.objects.create(funcionario=self.valentina, tipo=Ausencia.Tipo.DIA_LIBRE, fecha_desde=ausente, fecha_hasta=ausente,
                                ingresado_por=self.valentina.usuario)
        self.assertEqual(alertas.dias_habiles_sin_ingreso(self.valentina, self.periodo, hoy)[0], 2)

    def test_sin_ingreso_ayer_es_aviso_y_desde_n_dias_es_grave(self, _):
        ayer = self.tipos(habil_siguiente(self.ultima, 2))["mi_sin_ingreso"]
        self.assertIn("Ayer (día hábil) no registraste gestiones", ayer["motivo"])
        self.assertEqual(ayer["gravedad"], "warning")
        grave = self.tipos(habil_siguiente(self.ultima, self.periodo.dias_habiles_sin_ingreso + 1))["mi_sin_ingreso"]
        self.assertIn(f"Llevas {self.periodo.dias_habiles_sin_ingreso} días hábiles sin registrar", grave["motivo"])
        self.assertEqual(grave["gravedad"], "error")

    def test_lunes_cierre_semanal(self, _):
        lunes = date(2026, 12, 7)
        a = self.tipos(lunes)["cierre_semanal"]
        n = Gestion.objects.filter(funcionario=self.valentina, fecha__range=(date(2026, 11, 30), date(2026, 12, 4))).count()
        self.assertIn("Hoy lunes es el último día para registrar gestiones de la semana del 30-11 al 04-12 (regla 4)", a["motivo"])
        self.assertIn(f"Registraste {n} ", a["motivo"])
        self.assertNotIn("cierre_semanal", self.tipos(date(2026, 12, 8)))

    def test_proyeccion_bajo_100(self, _):
        a = self.tipos(date(2026, 12, 4))["proyeccion_baja"]
        self.assertIn("Al ritmo actual cerrarías el período con", a["motivo"])

    def test_sin_alerta_de_proyeccion_antes_del_minimo_de_dias(self, _):
        self.assertNotIn("proyeccion_baja", self.tipos(date(2026, 10, 2)))

    def test_fin_de_periodo_segun_parametro(self, _):
        self.assertNotIn("fin_periodo", self.tipos(date(2026, 12, 4)))
        a = self.tipos(date(2026, 12, 21))["fin_periodo"]
        self.assertIn("para el cierre del período (31-12-2026)", a["motivo"])
        self.periodo.dias_aviso_fin_periodo = 3
        self.assertNotIn("fin_periodo", self.tipos(date(2026, 12, 21)))

    def test_campana_en_el_menu(self, _):
        self.client.force_login(self.valentina.usuario)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "sgr-campana")
        self.assertContains(r, "pendiente")
