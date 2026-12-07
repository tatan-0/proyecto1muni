"""Fase 9 — dataset demo: matriz real, períodos, estados y cálculos verificables."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from gestion.models import (
    AjusteDesempeno, Ausencia, Cargo, CasoSocial, Compromiso, Funcionario, Gestion, Indicador, PeriodoMedicion, Tarea,
)
from gestion.services import calculos
from gestion.services.periodos import estado_ponderaciones

HOY = date(2026, 12, 5)


@patch("django.utils.timezone.localdate", return_value=HOY)
class DemoDataTests(TestCase):
    def cargar(self):
        call_command("load_demo_data", verbosity=0)

    def test_idempotente_y_matriz_real(self, _):
        self.cargar()
        conteos = (Gestion.objects.count(), Compromiso.objects.count(), Indicador.objects.count())
        self.cargar()
        self.assertEqual(conteos, (Gestion.objects.count(), Compromiso.objects.count(), Indicador.objects.count()))
        sumas = {
            c.nombre: sum(c.indicadores.values_list("ponderador", flat=True))
            for c in Cargo.objects.filter(indicadores__isnull=False).distinct()
        }
        self.assertEqual(sumas["Planificación y Control"], 85)
        for nombre in ("Apoyo Administrativo", "Coordinador de Servicios Comunitarios", "Territorial OO.CC.",
                       "Gestor Social", "Gestor de Seguridad"):
            self.assertEqual(sumas[nombre], 100, nombre)
        self.assertEqual(Cargo.objects.get(nombre="Coordinador de Servicios Comunitarios").valor_reclamo_pct, 20)
        self.assertFalse(Cargo.objects.get(nombre="Delegado").indicadores.exists())
        self.assertFalse(Cargo.objects.get(nombre="Gestor de Compras y Proyectos").indicadores.exists())

    def test_periodos_y_estados(self, _):
        self.cargar()
        t3 = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 7, 1))
        t4 = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))
        self.assertTrue(t3.cerrado)
        self.assertFalse(t4.cerrado)
        self.assertTrue(t3.resultados.exists())
        self.assertTrue(all(f["valida"] for f in estado_ponderaciones(t4)))
        self.assertEqual(
            set(Gestion.objects.values_list("estado_validacion", flat=True)),
            {"APROBADA", "PENDIENTE", "RECHAZADA", "CORRECCION"},
        )
        self.assertEqual(set(Compromiso.objects.values_list("estado", flat=True)),
                         {"INGRESADO", "PENDIENTE", "EN_PROCESO", "REALIZADO"})
        vencidos = Compromiso.objects.exclude(estado="REALIZADO").filter(fecha_compromiso__lt=HOY)
        self.assertGreaterEqual(vencidos.count(), 2)
        self.assertEqual(Ausencia.objects.count(), 2)
        self.assertEqual(set(AjusteDesempeno.objects.values_list("tipo", flat=True)), {"FELICITACION", "RECLAMO"})
        self.assertEqual(AjusteDesempeno.objects.get(tipo="RECLAMO").valor_pct, Decimal("20"))
        self.assertEqual(CasoSocial.objects.get().gestiones_caso.count(), 3)

    def test_tareas_completas_y_una_derivada_al_tubo(self, _):
        """CP-ACT-013: la demo trae tareas con todos los datos y una derivada al tubo (D-070, D-072)."""
        self.cargar()
        tareas = Tarea.objects.all()
        self.assertEqual(tareas.count(), 3)
        for t in tareas:
            self.assertTrue(all([t.solicitante_nombre, t.solicitante_telefono, t.solicitante_origen,
                                 t.responsable_correo, t.ubicacion, t.indicador_id]))
            self.assertEqual(t.indicador.cargo_id, t.profesional.perfil_sgr.cargo_id)
        derivada = tareas.get(estado=Tarea.Estado.DERIVADA_TUBO)
        self.assertEqual(derivada.compromiso.responsable.usuario, derivada.profesional)
        self.cargar()
        self.assertEqual(Tarea.objects.count(), 3)  # idempotente

    def test_calculo_verificable_territorial_demo(self, _):
        """Valor documentado en docs/reglas-negocio.md (ejemplo con el dataset demo)."""
        self.cargar()
        t4 = PeriodoMedicion.objects.get(fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))
        toc = Funcionario.objects.get(usuario__username="demo_rural_toc")
        r = calculos.resultado_funcionario(toc, t4, hoy=HOY)
        filas = {f["indicador_periodo"].nombre: f for f in r["filas"]}
        self.assertEqual(filas["Visitas y reuniones con organizaciones"]["avance"], 12)
        self.assertEqual(filas["Atención usuario teléfono y presencial"]["avance"], 30)
        self.assertEqual(filas["Gestión de talleres y actividades"]["avance"], 1)  # la pendiente no suma
        self.assertEqual(filas["Conformación de organizaciones"]["avance"], 0)  # la rechazada no suma
        self.assertEqual(filas["Emergencia"]["avance"], 1)
        self.assertEqual(len(r["felicitaciones"]), 1)
        self.assertEqual(filas["Atención usuario teléfono y presencial"]["meta_ajustada"], 55)  # 5 días de vacaciones
        self.assertEqual(filas["Visitas y reuniones con organizaciones"]["meta_ajustada"], 22)
        self.assertEqual(filas["Soluciones al ingreso al tubo"]["avance"], Decimal("71.43"))  # 5 de 7 realizados
        self.assertEqual(r["cumplimiento_gestion"], Decimal("46.18"))
        self.assertEqual(r["felicitaciones_pct"], Decimal("10.00"))
        self.assertEqual(r["total"], Decimal("56.18"))
        self.assertEqual(r["esperado"], Decimal("68.85"))
        self.assertEqual(r["semaforo"], "AMBAR")
