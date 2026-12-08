"""Fase 9: datos de volumen (reglas respetadas, limpieza) y rendimiento (consultas que no crecen con N)."""
from collections import Counter
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from gestion.models import Ausencia, Compromiso, Funcionario, Gestion, PeriodoMedicion, ResultadoPeriodo, Tarea
from gestion.periodos import fechas_habiles
from gestion.services import calculos, resumen

HOY = date(2026, 12, 4)


@patch("django.utils.timezone.localdate", return_value=HOY)
class CargarDatosVolumenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("load_demo_data", verbosity=0)
            call_command("cargar_datos_volumen", funcionarios=12, semilla=7, stdout=StringIO())
        cls.vol = Funcionario.objects.filter(usuario__username__startswith="vol_func_")

    def test_crea_lo_pedido_con_reglas(self, _):
        self.assertEqual(self.vol.count(), 12)
        gestiones = Gestion.objects.filter(funcionario__in=self.vol)
        self.assertGreater(gestiones.count(), 500)
        # Regla 3: nunca más del máximo diario por funcionario y fecha.
        por_dia = Counter(gestiones.values_list("funcionario_id", "fecha"))
        self.assertLessEqual(max(por_dia.values()), 7)
        # Solo días hábiles y nunca en el futuro.
        fechas = set(gestiones.values_list("fecha", flat=True))
        self.assertTrue(all(d.weekday() < 5 and d <= HOY for d in fechas))
        # No registra en días de ausencia.
        for a in Ausencia.objects.filter(funcionario__in=self.vol):
            self.assertFalse(gestiones.filter(funcionario=a.funcionario, fecha__range=(a.fecha_desde, a.fecha_hasta)).exists())
        # Hay de todo: pendientes recientes, rechazadas y no contabilizables.
        estados = set(gestiones.values_list("estado_validacion", flat=True))
        self.assertTrue({"APROBADA", "PENDIENTE", "RECHAZADA"} <= estados)
        self.assertLess(gestiones.contabilizables().count(), gestiones.count())
        self.assertEqual(len(set(gestiones.values_list("codigo_evidencia", flat=True))), gestiones.count())

    def test_tareas_y_compromisos_con_datos_completos(self, _):
        """CP-ACT-013: tareas con solicitante, responsables e indicador del cargo; algunas derivadas al tubo."""
        tareas = Tarea.objects.filter(profesional__username__startswith="vol_func_").select_related("indicador")
        self.assertGreaterEqual(tareas.count(), 24)
        cargos = dict(self.vol.values_list("usuario_id", "cargo_id"))
        for t in tareas:
            self.assertTrue(t.solicitante_nombre and t.solicitante_telefono.startswith("+56") and t.responsable_correo)
            if t.indicador_id:
                self.assertEqual(t.indicador.cargo_id, cargos[t.profesional_id])
        derivadas = tareas.filter(estado=Tarea.Estado.DERIVADA_TUBO)
        self.assertTrue(derivadas.exists())
        self.assertFalse(derivadas.filter(compromiso__isnull=True).exists())
        vol = Compromiso.objects.filter(responsable__in=self.vol)
        self.assertFalse(vol.filter(telefono_solicitante="").exists())
        self.assertFalse(vol.filter(territorio="").exists())

    def test_periodo_cerrado_tiene_foto_de_los_nuevos(self, _):
        cerrado = PeriodoMedicion.objects.get(estado=PeriodoMedicion.Estado.CERRADO)
        self.assertTrue(ResultadoPeriodo.objects.filter(periodo=cerrado, funcionario__in=self.vol).exists())

    def test_misma_semilla_mismos_datos_y_limpiar(self, _):
        antes = Gestion.objects.filter(funcionario__in=self.vol).count()
        with patch("django.utils.timezone.localdate", return_value=HOY):
            call_command("cargar_datos_volumen", limpiar=True, stdout=StringIO())
            self.assertFalse(get_user_model().objects.filter(username__startswith="vol_").exists())
            self.assertFalse(Gestion.objects.filter(codigo_evidencia__startswith="V").exists())
            self.assertFalse(Tarea.objects.filter(profesional__username__startswith="vol_").exists())
            self.assertTrue(Funcionario.objects.filter(nombre__startswith="Valentina").exists())  # no toca la demo
            call_command("cargar_datos_volumen", funcionarios=12, semilla=7, stdout=StringIO())
        nuevos = Funcionario.objects.filter(usuario__username__startswith="vol_func_")
        self.assertEqual(Gestion.objects.filter(funcionario__in=nuevos).count(), antes)

    def test_no_carga_dos_veces(self, _):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("cargar_datos_volumen", funcionarios=2, stdout=StringIO())

    # --- Rendimiento: el número de consultas no depende de cuántos funcionarios haya ----------
    def test_resultados_en_lote_usan_6_consultas_para_cualquier_n(self, _):
        periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1))
        pocos, muchos = list(self.vol[:3]), list(self.vol)
        with self.assertNumQueries(6):
            calculos.resultados_funcionarios(pocos, periodo, hoy=HOY)
        with self.assertNumQueries(6):
            r = calculos.resultados_funcionarios(muchos, periodo, hoy=HOY)
        # Y dan lo mismo que el cálculo individual.
        uno = calculos.resultado_funcionario(muchos[0], periodo, hoy=HOY)
        self.assertEqual((r[0]["total"], r[0]["esperado"], r[0]["semaforo"]), (uno["total"], uno["esperado"], uno["semaforo"]))

    def test_resumen_de_delegacion_no_crece_con_n(self, _):
        periodo = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1))
        equipo = list(Funcionario.objects.filter(activo=True).select_related("cargo", "delegacion"))
        with CaptureQueriesContext(connection) as pocos:
            resumen.resumen_delegacion(equipo[:3], periodo, HOY)
        with CaptureQueriesContext(connection) as todos:
            resumen.resumen_delegacion(equipo, periodo, HOY)
        self.assertEqual(len(pocos), len(todos))

    def test_paginas_principales_con_volumen(self, _):
        admin = get_user_model().objects.get(username="vol_admin")
        self.client.force_login(admin)
        for url in (reverse("gestion:dashboard"), reverse("gestion:resumen"), reverse("gestion:resumen_cargos")):
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(self.client.get(url).status_code, 200)
            self.assertLess(len(q), 200, f"{url} hizo {len(q)} consultas")


class FechasHabilesTests(TestCase):
    def test_helper(self):
        self.assertEqual(len(fechas_habiles(date(2026, 12, 7), date(2026, 12, 13))), 5)
