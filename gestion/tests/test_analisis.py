"""Fase 8: análisis y conclusiones automáticas (funciones puras + integración con datos demo)."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gestion.models import Funcionario, PeriodoMedicion, TipoCalculo
from gestion.services import analisis, calculos


def fila(nombre, cumplimiento, meta=10, avance=5, ponderador=20, tipo=TipoCalculo.CONTEO):
    ip = SimpleNamespace(nombre=nombre, ponderador=ponderador, tipo_calculo=tipo)
    return {"indicador_periodo": ip, "cumplimiento_pct": Decimal(cumplimiento), "meta_ajustada": meta, "avance": avance}


FILAS = [
    fila("Visitas", "40", meta=20, avance=8, ponderador=30),
    fila("Talleres", "120", meta=5, avance=6, ponderador=40),
    fila("Atención", "75", meta=40, avance=30, ponderador=30),
]


class FuncionarioPuroTests(SimpleTestCase):
    def test_extremos_y_tope(self):
        fuerte, debil = analisis.items_extremos(FILAS)
        self.assertEqual((fuerte["indicador_periodo"].nombre, debil["indicador_periodo"].nombre), ("Talleres", "Visitas"))
        self.assertEqual([f["indicador_periodo"].nombre for f in analisis.items_en_tope(FILAS, 120)], ["Talleres"])
        self.assertEqual(analisis.items_extremos([]), (None, None))

    def test_mejor_rendimiento_excluye_el_tope(self):
        # Talleres daría 40/5 = 8 pts, pero está en el tope; Visitas 30/20 = 1,5 > Atención 30/40 = 0,75.
        mejor = analisis.mejor_rendimiento(FILAS, 120)
        self.assertEqual(mejor["fila"]["indicador_periodo"].nombre, "Visitas")
        self.assertEqual(mejor["puntos"], Decimal("1.50"))

    def test_ritmo_y_rechazadas(self):
        r = analisis.ritmo_semanal([4, 6, 5, 5], faltantes=30, semanas_restantes=3)
        self.assertEqual((r["promedio"], r["necesario"], r["suficiente"]), (Decimal("5.00"), Decimal("10.00"), False))
        self.assertTrue(analisis.ritmo_semanal([12], 10, 2)["suficiente"])
        self.assertEqual(analisis.pct_rechazadas(3, 12), Decimal("25.00"))
        self.assertEqual(analisis.pct_rechazadas(0, 0), Decimal("0"))

    def test_conclusiones(self):
        resultado = {"filas": FILAS, "total": Decimal("62.5"), "esperado": Decimal("70")}
        a = analisis.analizar_funcionario(resultado, 120, aprobadas_por_semana=[4, 6], faltantes=30, semanas_restantes=3,
                                          rechazadas=3, validadas=12, total_previo=Decimal("58"), nombre_previo="T3")
        texto = analisis.conclusiones_funcionario(a)
        self.assertIn("El ítem más avanzado es «Talleres» (120 %) y el más rezagado «Visitas» (40 %)", texto)
        self.assertIn("Llegaste al tope en «Talleres»", texto)
        self.assertIn("cada una aprobada suma 1,5 puntos", texto)
        self.assertIn("no alcanza: se necesitan 10 por semana", texto)
        self.assertIn("25 % de tus gestiones revisadas", texto)
        self.assertIn("Frente a T3 (58 %), hoy llevas 4,5 puntos más", texto)
        self.assertIn("hoy lleva 4,5", analisis.conclusiones_funcionario(a, propio=False))


class DelegacionPuroTests(SimpleTestCase):
    def persona(self, pk, nombre, total, semaforo, items, con_matriz=True, dias=1):
        return {"funcionario": SimpleNamespace(pk=pk, nombre=nombre), "total": Decimal(total), "semaforo": semaforo,
                "con_matriz": con_matriz, "filas": items, "dias_desde_ultimo": dias}

    def test_analisis_y_conclusiones(self):
        filas = [
            self.persona(1, "Ana", "80", calculos.VERDE, [fila("Visitas", "90"), fila("Talleres", "70")]),
            self.persona(2, "Beto", "30", calculos.ROJO, [fila("Visitas", "20"), fila("Talleres", "40")], dias=9),
            self.persona(3, "Delegada", "0", calculos.SIN_MATRIZ, [], con_matriz=False, dias=None),
        ]
        resumen = {"filas": filas, "umbral_colectivo": Decimal("80"), "pct_tubo": Decimal("60"), "cumple_colectivo": False,
                   "promedio": Decimal("55"), "esperado": Decimal("70"), "semaforos": {"VERDE": 1, "AMBAR": 0, "ROJO": 1}}
        a = analisis.analizar_delegacion(resumen, proyecciones={1: Decimal("95"), 2: Decimal("40")},
                                         pendientes_validar=4, dias_pendiente_mas_antigua=6, dias_sin_ingreso=5)
        self.assertEqual([r["fila"]["funcionario"].nombre for r in a["riesgo"]], ["Beto", "Ana"])
        self.assertEqual(a["items_debiles"][0][:2], ("Talleres", Decimal("55.00")))
        self.assertEqual([f["funcionario"].nombre for f in a["sin_ingreso"]], ["Beto"])
        texto = analisis.conclusiones_delegacion(a)
        self.assertIn("El equipo promedia 55 % frente a 70 % esperado a hoy; 1 de 2 funcionarios están en verde", texto)
        self.assertIn("Requieren apoyo: Beto, Ana", texto)
        self.assertIn("faltan 20 puntos para el 80 % colectivo", texto)
        self.assertIn("Hay 4 gestiones por validar; la más antigua espera hace 6 días", texto)
        self.assertIn("1 funcionario lleva más de 5 días sin registrar", texto)


HOY = date(2026, 12, 5)


@patch("django.utils.timezone.localdate", return_value=HOY)
class AnalisisDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)

    def test_funcionario_con_periodo_anterior_cerrado(self, _):
        valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1))
        a = analisis.datos_funcionario(valentina, periodo, HOY)
        self.assertEqual(a["total"], Decimal("56.18"))
        self.assertIsNotNone(a["previo"])
        self.assertTrue(a["conclusiones"])
        self.client.force_login(valentina.usuario)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "Mi análisis del período")
        self.assertContains(r, "Ritmo semanal")

    def test_resumen_de_delegacion_con_analisis(self, _):
        from django.contrib.auth import get_user_model
        admin = get_user_model().objects.create_superuser("admin_analisis", password="x-Clave-123")
        valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        self.client.force_login(admin)
        r = self.client.get(reverse("gestion:resumen"), {"delegacion": valentina.delegacion_id})
        self.assertContains(r, "Análisis del equipo")
        self.assertContains(r, "Funcionarios en riesgo")
