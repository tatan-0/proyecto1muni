from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from gestion.forms import AusenciaForm, GestionForm
from gestion.models import (
    Cargo, Delegacion, Funcionario, Gestion, Indicador, IndicadorPeriodo, PeriodoMedicion,
    RegistroAuditoria, ResultadoPeriodo,
)
from gestion.periodos import dias_habiles
from gestion.services import periodos as servicio

User = get_user_model()


class PeriodoBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("adm_p", password="x-Clave-123")
        self.coord = User.objects.create_user("coord_p", password="x-Clave-123")
        self.coord.groups.add(Group.objects.get_or_create(name="COORDINADOR")[0])
        self.func_user = User.objects.create_user("func_p", password="x-Clave-123")
        self.func_user.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        self.cargo = Cargo.objects.create(nombre="Territorial prueba")
        self.delegacion = Delegacion.objects.create(nombre="Delegación períodos")
        self.funcionario = Funcionario.objects.create(
            usuario=self.func_user, nombre="Func períodos", cargo=self.cargo, delegacion=self.delegacion,
        )
        self.ind_a = Indicador.objects.create(
            nombre="Atención", cargo=self.cargo, ponderador=60, meta_trimestral=10, unidad_medida="acciones",
        )
        self.ind_b = Indicador.objects.create(
            nombre="Visitas", cargo=self.cargo, ponderador=40, meta_trimestral=5, unidad_medida="visitas",
        )

    def crear_periodo(self, **extra):
        datos = {"nombre": "2026 · T4", "fecha_inicio": date(2026, 10, 1), "fecha_termino": date(2026, 12, 31)}
        datos.update(extra)
        return servicio.crear_periodo(PeriodoMedicion(**datos), self.admin)


class PeriodoModeloTests(PeriodoBase):
    def test_termino_anterior_al_inicio_es_error_de_validacion(self):
        with self.assertRaises(ValidationError):
            self.crear_periodo(fecha_inicio=date(2026, 12, 1), fecha_termino=date(2026, 11, 1))

    def test_periodos_no_se_cruzan(self):
        self.crear_periodo()
        with self.assertRaises(ValidationError):
            self.crear_periodo(nombre="Otro", fecha_inicio=date(2026, 12, 1), fecha_termino=date(2027, 1, 31))

    def test_dias_computables_son_dias_habiles(self):
        periodo = self.crear_periodo()
        self.assertEqual(periodo.dias_computables, 66)
        self.assertEqual(dias_habiles(date(2026, 12, 5), date(2026, 12, 6)), 0)  # sábado y domingo
        self.assertEqual(dias_habiles(date(2026, 12, 7), date(2026, 12, 13)), 5)

    def test_parametros_tienen_valores_iniciales(self):
        periodo = self.crear_periodo()
        esperados = {
            "tope_item_pct": 120, "tope_total_pct": 150, "umbral_colectivo_pct": 80, "umbral_ambar_pct": 60,
            "valor_felicitacion_pct": 10, "max_felicitaciones": 3, "max_gestiones_diarias": 7,
            "dias_alerta_vencimiento": 3, "dias_alerta_sin_ingreso": 5,
        }
        for nombre, valor in esperados.items():
            self.assertEqual(getattr(periodo, nombre), valor, nombre)

    def test_crear_copia_indicadores_activos_y_cambios_de_catalogo_no_alteran_el_periodo(self):
        periodo = self.crear_periodo()
        self.assertEqual(periodo.indicadores.count(), 2)
        self.ind_a.ponderador = 10
        self.ind_a.meta_trimestral = 99
        self.ind_a.save()
        version = periodo.indicadores.get(indicador=self.ind_a)
        self.assertEqual(version.ponderador, Decimal("60.00"))
        self.assertEqual(version.meta, 10)
        self.assertEqual(RegistroAuditoria.objects.filter(accion="crear", entidad="periodomedicion").count(), 1)


class PonderacionTests(PeriodoBase):
    def test_rn001_suma_distinta_de_100_requiere_excepcion_con_motivo(self):
        periodo = self.crear_periodo()
        IndicadorPeriodo.objects.filter(periodo=periodo, indicador=self.ind_b).update(ponderador=25)
        fila = servicio.estado_ponderaciones(periodo)[0]
        self.assertEqual(fila["suma"], Decimal("85.00"))
        self.assertFalse(fila["valida"])
        with self.assertRaises(ValidationError):
            servicio.cerrar_periodo(periodo, self.admin)
        with self.assertRaises(ValidationError):
            servicio.registrar_excepcion(periodo, self.cargo, "  ", self.admin)
        servicio.registrar_excepcion(periodo, self.cargo, "Matriz oficial suma 85 %", self.admin)
        self.assertTrue(servicio.estado_ponderaciones(periodo)[0]["valida"])
        servicio.cerrar_periodo(periodo, self.admin)


class CierreReaperturaTests(PeriodoBase):
    def setUp(self):
        super().setUp()
        self.periodo = self.crear_periodo()
        Gestion.objects.create(
            funcionario=self.funcionario, indicador=self.ind_a, fecha=date(2026, 11, 18),
            titulo="Atención", usuario_nombre="Vecino", usuario_telefono="+56900000000", creado_por=self.func_user,
            estado_validacion=Gestion.EstadoValidacion.APROBADA,
        )

    def test_cierre_guarda_snapshot_y_auditoria(self):
        servicio.cerrar_periodo(self.periodo, self.coord)
        self.periodo.refresh_from_db()
        self.assertTrue(self.periodo.cerrado)
        self.assertEqual(ResultadoPeriodo.objects.filter(periodo=self.periodo).count(), 2)
        resultado = ResultadoPeriodo.objects.get(indicador_periodo__indicador=self.ind_a)
        self.assertEqual(resultado.avance, 1)
        self.assertEqual(resultado.meta, 10)
        self.assertEqual(resultado.cumplimiento_pct, Decimal("10.00"))
        self.assertEqual(resultado.ponderado, Decimal("6.00"))
        auditoria = RegistroAuditoria.objects.get(accion="cerrar")
        self.assertEqual(auditoria.usuario, self.coord)
        self.assertEqual(auditoria.valor_anterior["estado"], "ABIERTO")
        self.assertEqual(auditoria.valor_nuevo["estado"], "CERRADO")

    def test_periodo_cerrado_no_admite_gestiones_ausencias_ni_indicadores(self):
        servicio.cerrar_periodo(self.periodo, self.admin)
        from unittest.mock import patch

        with patch.object(Gestion, "periodo_semanal_abierto", return_value=True):
            form = GestionForm({
                "tipo": "actividad", "accion": "realizacion", "fecha": "2026-11-19",
                "indicador": self.ind_a.pk, "titulo": "Fuera de plazo",
                "usuario_nombre": "A", "usuario_telefono": "+56911111111",
            }, funcionario=self.funcionario)
            self.assertFalse(form.is_valid())
            self.assertIn("cerrado", form.errors["fecha"][0])
        ausencia = AusenciaForm({
            "funcionario": self.funcionario.pk, "tipo": "vacaciones",
            "fecha_desde": "2026-11-16", "fecha_hasta": "2026-11-17",
        }, delegacion=self.delegacion)
        self.assertFalse(ausencia.is_valid())
        version = self.periodo.indicadores.first()
        version.meta = 50
        with self.assertRaises(ValidationError):
            version.save()

    def test_solo_admin_reabre_con_motivo_y_queda_auditado(self):
        servicio.cerrar_periodo(self.periodo, self.admin)
        with self.assertRaises(PermissionDenied):
            servicio.reabrir_periodo(self.periodo, self.coord, "Quiero corregir")
        with self.assertRaises(ValidationError):
            servicio.reabrir_periodo(self.periodo, self.admin, "")
        servicio.reabrir_periodo(self.periodo, self.admin, "Error en ausencias de octubre")
        self.periodo.refresh_from_db()
        self.assertFalse(self.periodo.cerrado)
        auditoria = RegistroAuditoria.objects.get(accion="reabrir")
        self.assertEqual(auditoria.detalle, "Error en ausencias de octubre")
        self.assertEqual(auditoria.usuario, self.admin)

    def test_maximo_diario_sale_del_periodo(self):
        PeriodoMedicion.objects.filter(pk=self.periodo.pk).update(max_gestiones_diarias=1)
        from unittest.mock import patch

        with patch.object(Gestion, "periodo_semanal_abierto", return_value=True):
            form = GestionForm({
                "tipo": "actividad", "accion": "realizacion", "fecha": "2026-11-18",
                "indicador": self.ind_a.pk, "titulo": "Segunda", "usuario_nombre": "A", "usuario_telefono": "+56911111111",
            }, funcionario=self.funcionario)
            self.assertFalse(form.is_valid())
        self.assertIn("máximo de 1 gestiones", form.errors["fecha"][0])


class PeriodoVistasTests(PeriodoBase):
    def test_funcionario_no_accede_a_periodos(self):
        self.client.force_login(self.func_user)
        self.assertEqual(self.client.get(reverse("gestion:periodos_lista")).status_code, 403)

    def test_coordinador_crea_y_cierra_pero_no_reabre(self):
        self.client.force_login(self.coord)
        resp = self.client.post(reverse("gestion:periodo_crear"), {
            "nombre": "2027 · T1", "fecha_inicio": "2027-01-01", "fecha_termino": "2027-03-31",
            **{nombre: PeriodoMedicion._meta.get_field(nombre).default for nombre in PeriodoMedicion.PARAMETROS},
        })
        periodo = PeriodoMedicion.objects.get(nombre="2027 · T1")
        self.assertRedirects(resp, reverse("gestion:periodo_detalle", args=[periodo.pk]))
        self.assertEqual(periodo.indicadores.count(), 2)
        self.assertEqual(self.client.get(reverse("gestion:periodo_detalle", args=[periodo.pk])).status_code, 200)
        self.client.post(reverse("gestion:periodo_cerrar", args=[periodo.pk]))
        periodo.refresh_from_db()
        self.assertTrue(periodo.cerrado)
        resp = self.client.post(reverse("gestion:periodo_reabrir", args=[periodo.pk]), {"motivo": "x"})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.client.get(reverse("gestion:periodo_cerrar", args=[periodo.pk])).status_code, 405)

    def test_formulario_rechaza_termino_antes_de_inicio(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("gestion:periodo_crear"), {
            "nombre": "Malo", "fecha_inicio": "2027-03-01", "fecha_termino": "2027-01-01",
            **{nombre: PeriodoMedicion._meta.get_field(nombre).default for nombre in PeriodoMedicion.PARAMETROS},
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(PeriodoMedicion.objects.filter(nombre="Malo").exists())


class AuditoriaInmutableTests(PeriodoBase):
    def test_registro_de_auditoria_no_se_modifica_ni_se_borra(self):
        registro = RegistroAuditoria.objects.create(accion="x", entidad="y")
        registro.accion = "z"
        with self.assertRaises(ValidationError):
            registro.save()
        with self.assertRaises(ValidationError):
            registro.delete()
