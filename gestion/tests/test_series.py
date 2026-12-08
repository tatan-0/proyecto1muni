"""Fase 3: series de los gráficos (avance diario, proyección, distribución e ingresos por día)."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gestion.models import Compromiso, Funcionario, Gestion, PeriodoMedicion
from gestion.services import calculos, graficos, series

HOY = date(2026, 12, 5)


class ProyeccionTests(SimpleTestCase):
    def test_formula_lineal(self):
        # 30 % en 20 de 60 días hábiles: al mismo ritmo, 90 % al cierre.
        self.assertEqual(series.proyeccion_cierre(Decimal("30"), 20, 60), Decimal("90.00"))

    def test_sin_dias_transcurridos_no_proyecta(self):
        self.assertIsNone(series.proyeccion_cierre(Decimal("0"), 0, 60))

    def test_necesario_por_dia(self):
        self.assertEqual(series.necesario_por_dia(10, 4), Decimal("2.50"))
        self.assertEqual(series.necesario_por_dia(0, 4), Decimal("0.00"))


class DatosGraficoTests(SimpleTestCase):
    def test_tabla_equivalente(self):
        d = graficos.torta([("Aprobadas", 3), ("Pendientes", 1)])
        self.assertEqual(d["filas"], [["Aprobadas", 3], ["Pendientes", 1]])
        self.assertEqual(d["columnas"], ["Gestiones"])

    def test_barras_ingresos_marca_el_maximo(self):
        d = graficos.barras_ingresos([(date(2026, 12, 1), 7), (date(2026, 12, 2), 3)], 7)
        self.assertEqual(d["series"][0]["colores"], ["ROJO", "mar"])
        self.assertEqual(d["referencias"][0]["valor"], 7)


@patch("django.utils.timezone.localdate", return_value=HOY)
class SeriesDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)

    def setUp(self):
        self.valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        self.periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))
        self.resultado = calculos.resultado_funcionario(self.valentina, self.periodo, hoy=HOY)

    def test_ultimo_valor_real_es_el_cumplimiento_de_hoy(self, _):
        s = series.serie_avance_diario(self.valentina, self.periodo, HOY, resultado=self.resultado)
        reales = [v for v in s["real"] if v is not None]
        self.assertEqual(reales[-1], self.resultado["total"])
        self.assertEqual(reales[-1], Decimal("56.18"))
        # Nunca baja sin reclamos: el acumulado es no decreciente.
        self.assertEqual(reales, sorted(reales))
        # Después de hoy no hay valores reales.
        for d, v in zip(s["fechas"], s["real"]):
            if d > HOY:
                self.assertIsNone(v)

    def test_esperado_llega_al_100_y_proyeccion_une_hoy_con_el_cierre(self, _):
        s = series.serie_avance_diario(self.valentina, self.periodo, HOY, resultado=self.resultado)
        self.assertEqual(s["esperado"][-1], Decimal("100.00"))
        esperada = series.proyeccion_cierre(self.resultado["total"], 42, 61)
        self.assertEqual(s["proyeccion_cierre"], esperada)
        self.assertEqual(s["proyeccion"][-1], esperada)
        primera = next(i for i, v in enumerate(s["proyeccion"]) if v is not None)
        self.assertEqual(s["proyeccion"][primera], s["real"][primera])

    def test_distribucion_suma_todas_las_gestiones(self, _):
        dist = series.distribucion_gestiones(self.valentina, self.periodo)
        total = Gestion.objects.filter(
            funcionario=self.valentina, fecha__gte=self.periodo.fecha_inicio, fecha__lte=self.periodo.fecha_termino
        ).count()
        self.assertEqual(sum(n for _, n in dist["por_estado"]), total)
        self.assertEqual(sum(n for _, n in dist["por_item"]), total)
        aprobadas = dict(dist["por_estado"])["Aprobadas (suman)"]
        self.assertEqual(aprobadas, Gestion.objects.que_suman().filter(
            funcionario=self.valentina, fecha__gte=self.periodo.fecha_inicio, fecha__lte=self.periodo.fecha_termino
        ).count())

    def test_ingresos_por_dia_solo_habiles_y_cuenta_por_fecha(self, _):
        pares = series.ingresos_por_dia(self.valentina, HOY, dias=10)
        self.assertEqual(len(pares), 10)
        self.assertTrue(all(d.weekday() < 5 and d <= HOY for d, _ in pares))
        for d, n in pares:
            self.assertEqual(n, Gestion.objects.filter(funcionario=self.valentina, fecha=d).count())

    def test_estado_tubo_cubre_todos_los_compromisos(self, _):
        qs = Compromiso.objects.filter(periodo=self.periodo)
        self.assertEqual(sum(n for _, n in series.estado_tubo(qs)), qs.count())

    def test_dashboard_y_ficha_muestran_graficos(self, _):
        self.client.force_login(self.valentina.usuario)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "Cómo voy avanzando")
        self.assertContains(r, 'data-grafico="medidor"')
        self.assertContains(r, "chart.umd.min")
        r = self.client.get(reverse("gestion:ficha"))
        self.assertContains(r, "Cumplimiento por ítem")

    def test_resumen_de_delegacion_muestra_graficos_de_equipo(self, _):
        from django.contrib.auth import get_user_model
        admin = get_user_model().objects.filter(is_superuser=True).first() or get_user_model().objects.create_superuser(
            "admin_series", password="x-Clave-123")
        self.client.force_login(admin)
        r = self.client.get(reverse("gestion:resumen"), {"delegacion": self.valentina.delegacion_id,
                                                         "periodo": self.periodo.pk})
        self.assertContains(r, "Funcionarios por semáforo")
        self.assertContains(r, "Estado del tubo")
        r = self.client.get(reverse("gestion:resumen"), {"periodo": self.periodo.pk})
        self.assertContains(r, "Comparación entre delegaciones")
