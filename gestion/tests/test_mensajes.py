"""Fase 4: mensajes explícitos con números (una prueba por tipo de mensaje)."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gestion.models import Cargo, Funcionario, Gestion, Indicador
from gestion.services import mensajes as m


def tarjeta(avance, meta, cumplimiento, pendiente=0, **extra):
    return {"avance": avance, "meta_ajustada": meta, "cumplimiento_pct": Decimal(cumplimiento), "pendiente": pendiente, **extra}


class MensajeItemTests(SimpleTestCase):
    def test_falta_para_la_meta_por_dia_y_al_dia(self):
        msj = m.mensaje_item(tarjeta(20, 60, "33.33"), Decimal("50"), 10, 120)
        self.assertEqual(msj["nivel"], m.ALERTA)
        self.assertIn("Te faltan 40 gestiones aprobadas para la meta (20 de 60)", msj["texto"])
        self.assertIn("≈ 4 por día en los 10 días hábiles que quedan", msj["texto"])
        self.assertIn("Para ir al día con lo esperado (50 %) necesitas 10 más", msj["texto"])

    def test_pendientes_de_validar(self):
        msj = m.mensaje_item(tarjeta(5, 6, "83.33", pendiente=2), Decimal("50"), 4, 120)
        self.assertIn("Tienes 2 pendientes de validar: si se aprueban, faltarían 0", msj["texto"])
        self.assertIn("Te falta 1 gestión aprobada", msj["texto"])
        self.assertIn("≈ 1 cada 4 días en los 4 días hábiles que quedan", msj["texto"])

    def test_meta_cumplida_con_margen_hasta_el_tope(self):
        msj = m.mensaje_item(tarjeta(25, 24, "104.17"), Decimal("50"), 4, 120)
        self.assertEqual(msj["nivel"], m.OK)
        self.assertIn("Meta cumplida (25 de 24). Aún suman 4 gestiones más antes del tope de 120 %", msj["texto"])

    def test_tope(self):
        msj = m.mensaje_item(tarjeta(30, 24, "120"), Decimal("50"), 4, 120)
        self.assertIn("Llegaste al tope de 120 % (30 de 24)", msj["texto"])
        self.assertIn("ya no suman", msj["texto"])

    def test_directo_y_tubo(self):
        self.assertIn("basta con 1 gestión", m.mensaje_item(tarjeta(0, 1, "0", es_directo=True), 50, 4, 120)["texto"])
        msj = m.mensaje_item(tarjeta(Decimal("60"), 80, "75", es_porcentaje=True), 50, 4, 120)
        self.assertIn("El tubo va en 60 % realizado; faltan 20 puntos para la meta del 80 %", msj["texto"])


class MensajeTotalesTests(SimpleTestCase):
    def test_semaforo_con_texto_y_distancia(self):
        verde = m.mensaje_semaforo(Decimal("60"), Decimal("50"), "VERDE", 80)
        self.assertIn("Semáforo verde: llevas 60 % y lo esperado a hoy es 50 % (10 puntos sobre lo esperado)", verde["texto"])
        ambar = m.mensaje_semaforo(Decimal("45"), Decimal("50"), "AMBAR", 80)
        self.assertIn("Te faltan 5 puntos para volver a verde", ambar["texto"])
        rojo = m.mensaje_semaforo(Decimal("30"), Decimal("50"), "ROJO", 80)
        self.assertIn("Te faltan 10 puntos para pasar a ámbar (80 % de lo esperado) y 20 para verde", rojo["texto"])
        self.assertEqual(rojo["nivel"], m.ALERTA)

    def test_proyeccion(self):
        msj = m.mensaje_proyeccion(Decimal("30"), Decimal("60"), 20)
        self.assertIn("Al ritmo actual cerrarías el período con 60 %", msj["texto"])
        self.assertIn("necesitas sumar 70 puntos en 20 días hábiles (≈ 3,5 por día)", msj["texto"])
        self.assertEqual(m.mensaje_proyeccion(Decimal("80"), Decimal("110"), 5)["nivel"], m.OK)
        self.assertIn("Aún no hay días", m.mensaje_proyeccion(0, None, 60)["texto"])

    def test_tubo(self):
        msj = m.mensaje_tubo(5, 10, 80)
        self.assertIn("El tubo lleva 5 de 10 compromisos realizados (50 %). Faltan 3 compromisos para llegar al 80 %", msj["texto"])
        self.assertEqual(m.mensaje_tubo(8, 10, 80)["nivel"], m.OK)
        self.assertIn("no tiene compromisos", m.mensaje_tubo(0, 0, 80)["texto"])


class MensajeValidacionTests(SimpleTestCase):
    def gestion(self, **campos):
        cargo = Cargo(pk=1, nombre="Territorial")
        g = Gestion(codigo_evidencia="TER-0001", usuario_nombre="Ana Ficticia", usuario_telefono="+56 9 0000 0000", **campos)
        g.indicador = Indicador(pk=1, nombre="Visitas", cargo=cargo)
        g.funcionario = Funcionario(pk=1, nombre="Func Ficticio", cargo=cargo)
        return g

    def test_cada_estado(self):
        E = Gestion.EstadoValidacion
        self.assertIn("suma 1 al ítem", m.mensaje_validacion(self.gestion(estado_validacion=E.APROBADA))["texto"])
        self.assertIn("pendiente de validación: no suma hasta que se apruebe",
                      m.mensaje_validacion(self.gestion(estado_validacion=E.PENDIENTE))["texto"])
        rechazada = m.mensaje_validacion(self.gestion(estado_validacion=E.RECHAZADA, observacion_validacion="Foto ilegible"))
        self.assertIn("fue rechazada y no suma al avance. Observación: Foto ilegible", rechazada["texto"])
        self.assertIn("necesita corrección", m.mensaje_validacion(self.gestion(estado_validacion=E.CORRECCION))["texto"])

    def test_razones_por_las_que_no_suma(self):
        g = self.gestion(estado_validacion=Gestion.EstadoValidacion.APROBADA, accion=Gestion.Accion.COORDINACION,
                         usuario_es_delegado=True)
        texto = m.mensaje_validacion(g)["texto"]
        self.assertIn("aprobada, pero no suma", texto)
        self.assertIn("regla 2", texto)
        self.assertIn("regla 5", texto)


HOY = date(2026, 12, 5)


@patch("django.utils.timezone.localdate", return_value=HOY)
class MensajesEnPantallaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)

    def test_panel_del_funcionario_muestra_mensajes(self, _):
        valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        self.client.force_login(valentina.usuario)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(r, "Al ritmo actual cerrarías el período con")
        self.assertContains(r, "lo esperado a hoy es")
        self.assertContains(r, "sgr-msj")
