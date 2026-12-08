from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from gestion.models import Cargo, Delegacion, Funcionario, Gestion, Indicador, PeriodoMedicion
from gestion.periodos import rango_trimestre
from gestion.services.periodos import copiar_indicadores
from gestion.views.dashboard import semaforo


class SemaforoTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin_user = User.objects.create_superuser(
            username="semaforo_admin", email="semaforo@example.com", password="test-pass-123",
        )
        delegacion = Delegacion.objects.create(nombre="Delegación semáforo")
        cargo = Cargo.objects.create(nombre="Cargo semáforo")
        self.funcionario = Funcionario.objects.create(
            usuario=self.admin_user, nombre="Administrador", cargo=cargo, delegacion=delegacion,
        )
        self.indicador = Indicador.objects.create(
            nombre="Atenciones", cargo=cargo, ponderador=Decimal("100.00"),
            meta_trimestral=1, unidad_medida="acciones",
        )

    def _contexto(self):
        request = RequestFactory().get("/semaforo/")
        request.user = self.admin_user
        with patch("gestion.views.dashboard.render") as render:
            semaforo(request)
        return render.call_args.args[2]

    def test_sin_periodo_vigente_no_calcula(self):
        contexto = self._contexto()
        self.assertIsNone(contexto["periodo"])
        self.assertEqual(contexto["resultados"], [])

    def test_avance_usa_el_periodo_vigente_y_respeta_el_tope_por_item(self):
        desde, hasta = rango_trimestre(timezone.localdate())
        periodo = PeriodoMedicion.objects.create(
            nombre="Período semáforo", fecha_inicio=desde, fecha_termino=hasta
        )
        copiar_indicadores(periodo)
        for i in range(3):
            Gestion.objects.create(
                funcionario=self.funcionario, indicador=self.indicador, fecha=desde,
                titulo=f"Atención {i}", usuario_nombre="Vecina", usuario_telefono="+56911111111",
                creado_por=self.admin_user, estado_validacion=Gestion.EstadoValidacion.APROBADA,
            )
        contexto = self._contexto()
        self.assertEqual(contexto["periodo"], periodo)
        resultado = contexto["resultados"][0]
        fila = resultado["filas"][0]
        self.assertEqual(fila["indicador_periodo"].indicador, self.indicador)
        self.assertEqual(fila["avance"], 3)
        self.assertEqual(fila["meta_ajustada"], 1)
        self.assertEqual(fila["cumplimiento_pct"], Decimal("120.00"))
        self.assertFalse(fila["meta_propia"])
        self.assertEqual(resultado["total"], Decimal("120.00"))
