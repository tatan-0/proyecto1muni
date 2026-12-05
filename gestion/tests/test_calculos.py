"""Cálculos de cumplimiento con fechas fijas (se inyecta `hoy`)."""
from datetime import date
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gestion.models import (
    AjusteDesempeno, Ausencia, Cargo, Delegacion, Funcionario, Gestion, Indicador, PerfilUsuario,
    PeriodoMedicion, TipoCalculo,
)
from gestion.services import ajustes, calculos
from gestion.services.periodos import crear_periodo

User = get_user_model()


class FuncionesPurasTests(SimpleTestCase):
    def test_regla7_tope_por_item_120(self):
        self.assertEqual(calculos.cumplimiento_item(30, 24, 120), D("120.00"))
        self.assertEqual(calculos.cumplimiento_item(12, 24, 120), D("50.00"))
        self.assertEqual(calculos.cumplimiento_item(5, 0, 120), D("0"))

    def test_ponderado(self):
        self.assertEqual(calculos.ponderado_item(D("25"), D("62.5")), D("15.63"))

    def test_tope_total_150_y_piso_cero_guardando_el_real(self):
        self.assertEqual(calculos.cumplimiento_total(D("118"), D("30"), D("0"), 150), (D("148.00"), D("148.00")))
        self.assertEqual(calculos.cumplimiento_total(D("130"), D("30"), D("0"), 150), (D("160.00"), D("150.00")))
        self.assertEqual(calculos.cumplimiento_total(D("20"), D("0"), D("30"), 150), (D("-10.00"), D("0.00")))

    def test_esperado_al_dia_no_supera_100(self):
        self.assertEqual(calculos.esperado_al_dia(33, 66), D("50.00"))
        self.assertEqual(calculos.esperado_al_dia(70, 66), D("100.00"))
        self.assertEqual(calculos.esperado_al_dia(0, 0), D("100"))

    def test_semaforo_tres_bandas(self):
        self.assertEqual(calculos.semaforo(50, 50, 60), "VERDE")
        self.assertEqual(calculos.semaforo(30, 50, 60), "AMBAR")
        self.assertEqual(calculos.semaforo(D("29.99"), 50, 60), "ROJO")

    def test_regla9_meta_ajustada_por_ausencias(self):
        self.assertEqual(calculos.meta_ajustada(60, 66, 61), 55)
        self.assertEqual(calculos.meta_ajustada(1, 66, 61), 1)

    def test_caso_territorial_ooc_ilustrativo_con_tope(self):
        """Ponderadores y metas reales del cargo (matriz SGR); avances ILUSTRATIVOS (ver D-028)."""
        items = [  # (ponderador, meta, avance)
            (15, 60, 48),    # Atención usuario teléfono y presencial → 80 %
            (15, 24, 30),    # Visitas y reuniones con organizaciones → 125 %, queda en 120 %
            (25, 1, 0),      # Conformación de organizaciones → 0 %
            (15, 6, 6),      # Gestión de talleres y actividades → 100 %
            (5, 1, 1),       # Emergencia (cumplimiento directo) → 100 %
            (25, 80, 60),    # Soluciones al ingreso al tubo: 60 % realizado / meta 80 % → 75 %
        ]
        total = sum(calculos.ponderado_item(p, calculos.cumplimiento_item(a, m, 120)) for p, m, a in items)
        self.assertEqual(total, D("68.75"))
        sin_tope = sum(calculos.ponderado_item(p, calculos.cumplimiento_item(a, m, 10**6)) for p, m, a in items)
        self.assertEqual(sin_tope, D("69.50"), "la planilla sin tope habría dado 0,75 puntos más")


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password="x-Clave-123")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


class CalculoConDatosBase(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro calc")
        self.rural = Delegacion.objects.create(nombre="Rural calc")
        self.cargo = Cargo.objects.create(nombre="Apoyo calc", prefijo="APA")
        self.coord_ss = Cargo.objects.create(nombre="Coordinador Servicios Comunitarios calc", valor_reclamo_pct=20)
        self.ind = Indicador.objects.create(
            nombre="Atención", cargo=self.cargo, ponderador=95, meta_trimestral=10, unidad_medida="u",
        )
        self.emergencia = Indicador.objects.create(
            nombre="Emergencia", cargo=self.cargo, ponderador=5, meta_trimestral=1, unidad_medida="u",
            tipo_calculo=TipoCalculo.CUMPLIMIENTO_DIRECTO,
        )
        self.func_user = usuario("func_calc", "FUNCIONARIO", self.centro, self.cargo)
        self.func = self.func_user.perfil_sgr
        self.delegado = usuario("deleg_calc", "DELEGADO", self.centro, self.cargo)
        self.delegado_rural = usuario("deleg_rural_calc", "DELEGADO", self.rural, self.cargo)
        self.coord = usuario("coord_calc", "COORDINADOR")
        self.admin = User.objects.create_superuser("adm_calc", password="x-Clave-123")
        # Período de 4 semanas exactas: 20 días hábiles.
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="Nov calc", fecha_inicio=date(2026, 11, 2), fecha_termino=date(2026, 11, 27)),
            self.admin,
        )

    def gestiones(self, n, indicador=None, fecha=date(2026, 11, 3), estado=Gestion.EstadoValidacion.APROBADA):
        for i in range(n):
            Gestion.objects.create(
                funcionario=self.func, indicador=indicador or self.ind, fecha=fecha, titulo=f"g{i}",
                usuario_nombre="V", usuario_telefono="9", creado_por=self.func_user, estado_validacion=estado,
            )

    def ajuste(self, tipo, usuario=None, **extra):
        datos = {
            "funcionario": self.func, "periodo": self.periodo, "tipo": tipo, "fecha": date(2026, 11, 10),
            "medio": AjusteDesempeno.Medio.CORREO, "descripcion": "Correo del vecino",
            "por_mala_atencion": tipo == AjusteDesempeno.Tipo.RECLAMO,
        }
        datos.update(extra)
        return ajustes.registrar(AjusteDesempeno(**datos), usuario or self.delegado)


class ResultadoFuncionarioTests(CalculoConDatosBase):
    def test_emergencia_es_cumplimiento_directo(self):
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual(r["filas"][0]["cumplimiento_pct"], 0)  # Atención
        self.gestiones(1, indicador=self.emergencia)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        emergencia = next(f for f in r["filas"] if f["indicador_periodo"].indicador == self.emergencia)
        self.assertEqual(emergencia["cumplimiento_pct"], D("100.00"))
        self.assertEqual(r["cumplimiento_gestion"], D("5.00"))

    def test_solo_gestiones_aprobadas_suman(self):
        self.gestiones(3, estado=Gestion.EstadoValidacion.PENDIENTE)
        self.gestiones(2, estado=Gestion.EstadoValidacion.RECHAZADA)
        self.gestiones(5)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual(r["filas"][0]["avance"], 5)

    def test_semaforo_tres_bandas_con_fecha_fija_y_recalculo_al_cambiar_fecha(self):
        self.gestiones(5)  # 50 % de 10 → 47,5 puntos
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 13))  # 10 de 20 días
        self.assertEqual((r["esperado"], r["total"], r["semaforo"]), (D("50.00"), D("47.50"), "AMBAR"))
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 6))  # 5 de 20 días
        self.assertEqual((r["esperado"], r["semaforo"]), (D("25.00"), "VERDE"))
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))  # 100 %
        self.assertEqual(r["semaforo"], "ROJO")  # 47,5 < 60 % de 100
        self.gestiones(5)  # CA-05: más avance → se recalcula
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual((r["total"], r["semaforo"]), (D("95.00"), "AMBAR"))

    def test_ausencias_reducen_meta_y_objetivo_al_dia(self):
        Ausencia.objects.create(
            funcionario=self.func, tipo=Ausencia.Tipo.VACACIONES, fecha_desde=date(2026, 11, 2),
            fecha_hasta=date(2026, 11, 6), ingresado_por=self.delegado,
        )
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 13))
        self.assertEqual((r["dias_totales"], r["dias_ausencia"], r["dias_disponibles"]), (20, 5, 15))
        self.assertEqual(r["filas"][0]["meta_ajustada"], 8)  # 10 × 15/20 = 7,5 → 8
        self.assertEqual(r["esperado"], D("33.33"))  # 5 de 15 días disponibles

    def test_tope_por_item_y_total(self):
        self.gestiones(20)  # 200 % → 120 % → 114 puntos
        for _ in range(3):
            self.ajuste(AjusteDesempeno.Tipo.FELICITACION)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual(r["filas"][0]["cumplimiento_pct"], D("120.00"))
        self.assertEqual(r["cumplimiento_gestion"], D("114.00"))
        self.assertEqual(r["total_real"], D("144.00"))
        self.gestiones(1, indicador=self.emergencia)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual((r["total_real"], r["total"]), (D("149.00"), D("149.00")))
        PeriodoMedicion.objects.filter(pk=self.periodo.pk).update(tope_total_pct=140)
        self.periodo.refresh_from_db()
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual((r["total_real"], r["total"]), (D("149.00"), D("140.00")))


class FelicitacionesReclamosTests(CalculoConDatosBase):
    def test_regla8_felicitacion_numero_4_rechazada(self):
        for _ in range(3):
            self.ajuste(AjusteDesempeno.Tipo.FELICITACION)
        with self.assertRaises(ValidationError):
            self.ajuste(AjusteDesempeno.Tipo.FELICITACION)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual(r["felicitaciones_pct"], D("30.00"))

    def test_regla8_solo_delegado_de_la_delegacion_o_coordinador(self):
        with self.assertRaises(PermissionDenied):
            self.ajuste(AjusteDesempeno.Tipo.FELICITACION, usuario=self.func_user)
        with self.assertRaises(PermissionDenied):
            self.ajuste(AjusteDesempeno.Tipo.FELICITACION, usuario=self.delegado_rural)
        self.ajuste(AjusteDesempeno.Tipo.FELICITACION, usuario=self.coord)
        with self.assertRaises(ValidationError):
            ajustes.registrar(AjusteDesempeno(
                funcionario=self.delegado.perfil_sgr, periodo=self.periodo, tipo="FELICITACION",
                fecha=date(2026, 11, 10), medio="CORREO", descripcion="Autofelicitación",
            ), self.delegado)

    def test_reclamo_descuenta_segun_cargo_y_exige_mala_atencion(self):
        with self.assertRaises(ValidationError):
            self.ajuste(AjusteDesempeno.Tipo.RECLAMO, por_mala_atencion=False)
        self.gestiones(10)
        self.ajuste(AjusteDesempeno.Tipo.RECLAMO)
        r = calculos.resultado_funcionario(self.func, self.periodo, hoy=date(2026, 11, 27))
        self.assertEqual((r["cumplimiento_gestion"], r["reclamos_pct"], r["total"]), (D("95.00"), D("30.00"), D("65.00")))
        self.func.cargo = self.coord_ss
        self.func.save()
        ajuste = self.ajuste(AjusteDesempeno.Tipo.RECLAMO)
        self.assertEqual(ajuste.valor_pct, D("20"))

    def test_reclamos_dos_periodos_seguidos_alertan_rrhh(self):
        siguiente = crear_periodo(
            PeriodoMedicion(nombre="Dic calc", fecha_inicio=date(2026, 11, 30), fecha_termino=date(2026, 12, 31)),
            self.admin,
        )
        self.ajuste(AjusteDesempeno.Tipo.RECLAMO)
        self.assertFalse(ajustes.alerta_rrhh(self.func, siguiente))
        self.ajuste(AjusteDesempeno.Tipo.RECLAMO, periodo=siguiente, fecha=date(2026, 12, 2))
        self.assertTrue(ajustes.alerta_rrhh(self.func, siguiente))

    def test_vista_solo_para_delegado_o_coordinador(self):
        self.client.force_login(self.func_user)
        self.assertEqual(self.client.get(reverse("gestion:ajuste_crear")).status_code, 403)
        self.client.force_login(self.delegado)
        resp = self.client.post(reverse("gestion:ajuste_crear"), {
            "funcionario": self.func.pk, "tipo": "FELICITACION", "fecha": "2026-11-10", "medio": "LIBRO",
            "descripcion": "Vecina agradece por escrito",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(AjusteDesempeno.objects.count(), 1)


class SemaforoVistaTests(CalculoConDatosBase):
    def test_semaforo_muestra_color_y_texto(self):
        from django.utils import timezone
        from unittest.mock import patch

        self.gestiones(5)
        self.client.force_login(self.delegado)
        with patch("gestion.views.dashboard.timezone.localdate", return_value=date(2026, 11, 13)):
            resp = self.client.get(reverse("gestion:semaforo"))
        self.assertContains(resp, "ls-semaforo--AMBAR")
        self.assertContains(resp, "En riesgo")
        self.assertContains(resp, "Func func_calc")
