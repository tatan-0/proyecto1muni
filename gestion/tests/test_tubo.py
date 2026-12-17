from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from gestion.models import (
    Cargo, Compromiso, CompromisoHistorial, Delegacion, Funcionario, Gestion, Indicador, PerfilUsuario,
    PeriodoMedicion, TipoCalculo,
)
from gestion.services import calculos, tubo
from gestion.services.periodos import crear_periodo

User = get_user_model()


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password="x-Clave-123")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


class TuboBase(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro tubo")
        self.rural = Delegacion.objects.create(nombre="Rural tubo")
        self.cargo = Cargo.objects.create(nombre="Territorial tubo", prefijo="TOC")
        self.ana = usuario("ana", "FUNCIONARIO", self.centro, self.cargo)
        self.beto = usuario("beto", "FUNCIONARIO", self.centro, self.cargo)
        self.rita = usuario("rita", "FUNCIONARIO", self.rural, self.cargo)
        self.delegado = usuario("delegado_centro", "DELEGADO", self.centro, self.cargo)
        self.consulta = usuario("consulta_tubo", "CONSULTA", self.centro)
        self.admin = User.objects.create_superuser("adm_tubo", password="x-Clave-123")
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="T4 tubo", fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31)),
            self.admin,
        )

    def compromiso(self, responsable, **extra):
        datos = {
            "fecha_solicitud": date(2026, 11, 2), "actividad_solicitud_problema": "Poda de árbol",
            "delegacion": responsable.perfil_sgr.delegacion, "responsable": responsable.perfil_sgr,
            "fecha_compromiso": date(2026, 11, 20), "solicitante": "Vecina Ficticia",
            "telefono_solicitante": "+56900000000", "territorio": "Sector ficticio",
        }
        datos.update(extra)
        aprobado = datos.pop("aprobado", True)
        c = tubo.crear(Compromiso(**datos), responsable)
        if aprobado:
            # Estas pruebas son de reglas previas a la aprobación del delegado (D-091): parten aprobados.
            Compromiso.objects.filter(pk=c.pk).update(aprobacion=Compromiso.Aprobacion.APROBADO)
            c.refresh_from_db()
        return c


class CompromisoReglasTests(TuboBase):
    def test_numero_correlativo_por_delegacion_e_historial_inicial(self):
        a = self.compromiso(self.ana)
        b = self.compromiso(self.beto)
        r = self.compromiso(self.rita)
        self.assertEqual((a.numero, b.numero, r.numero), (1, 2, 1))
        self.assertEqual(a.periodo, self.periodo)
        self.assertEqual(a.historial.get().estado_nuevo, "INGRESADO")

    def test_responsable_debe_ser_de_la_delegacion(self):
        with self.assertRaises(ValidationError):
            tubo.crear(Compromiso(
                fecha_solicitud=date(2026, 11, 2), actividad_solicitud_problema="x", delegacion=self.centro,
                responsable=self.rita.perfil_sgr, fecha_compromiso=date(2026, 11, 20),
                solicitante="Vecina Ficticia", telefono_solicitante="+56900000000", territorio="Sector ficticio",
            ), self.ana)

    def test_transiciones_historial_y_reapertura_solo_delegado(self):
        c = self.compromiso(self.ana)
        tubo.cambiar_estado(c.pk, "EN_PROCESO", self.ana, "Coordinado con DISERCO")
        c = tubo.cambiar_estado(c.pk, "REALIZADO", self.ana, hoy=date(2026, 11, 19))
        self.assertEqual(c.fecha_realizado, date(2026, 11, 19))
        with self.assertRaises(PermissionDenied):
            tubo.cambiar_estado(c.pk, "PENDIENTE", self.ana)
        c = tubo.cambiar_estado(c.pk, "PENDIENTE", self.delegado, "Vecino reclama que no se hizo")
        self.assertIsNone(c.fecha_realizado)
        self.assertEqual(
            list(CompromisoHistorial.objects.filter(compromiso=c).values_list("estado_anterior", "estado_nuevo")),
            [("", "INGRESADO"), ("INGRESADO", "EN_PROCESO"), ("EN_PROCESO", "REALIZADO"), ("REALIZADO", "PENDIENTE")],
        )

    def test_solo_responsable_o_delegado_editan(self):
        c = self.compromiso(self.ana)
        with self.assertRaises(PermissionDenied):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.beto)
        with self.assertRaises(PermissionDenied):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.consulta)
        tubo.cambiar_estado(c.pk, "EN_PROCESO", self.delegado)

    def test_plazos_vencido_por_vencer_y_fuera_de_plazo(self):
        c = self.compromiso(self.ana)  # compromete el 20-11-2026
        self.assertEqual(tubo.situacion(c, hoy=date(2026, 11, 10), dias_alerta=3), "en_plazo")
        self.assertEqual(tubo.situacion(c, hoy=date(2026, 11, 18), dias_alerta=3), "por_vencer")
        self.assertEqual(tubo.situacion(c, hoy=date(2026, 11, 21), dias_alerta=3), "vencido")
        c = tubo.cambiar_estado(c.pk, "REALIZADO", self.ana, hoy=date(2026, 11, 25))
        self.assertEqual(tubo.situacion(c, hoy=date(2026, 11, 26), dias_alerta=3), "fuera_de_plazo")

    def test_reasignacion_por_delegado_queda_en_historial(self):
        c = self.compromiso(self.ana)
        with self.assertRaises(PermissionDenied):
            tubo.reasignar(c.pk, self.beto.perfil_sgr.pk, self.ana)
        with self.assertRaises(ValidationError):
            tubo.reasignar(c.pk, self.rita.perfil_sgr.pk, self.delegado)
        c = tubo.reasignar(c.pk, self.beto.perfil_sgr.pk, self.delegado, "Ana con licencia")
        self.assertEqual(c.responsable, self.beto.perfil_sgr)
        self.assertIn("Reasignado de Func ana a Func beto", c.historial.last().observacion)

    def test_periodo_cerrado_bloquea_cambios(self):
        c = self.compromiso(self.ana)
        PeriodoMedicion.objects.filter(pk=self.periodo.pk).update(estado="CERRADO")
        with self.assertRaises(ValidationError):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.ana)
        with self.assertRaises(ValidationError):
            self.compromiso(self.ana)


class ResumenYMedicionTests(TuboBase):
    def test_resumen_coincide_con_el_detalle_filtrado(self):
        for responsable, estado in ((self.ana, "REALIZADO"), (self.ana, "PENDIENTE"), (self.beto, "EN_PROCESO"),
                                    (self.beto, "REALIZADO"), (self.beto, None)):
            c = self.compromiso(responsable)
            if estado:
                tubo.cambiar_estado(c.pk, estado, self.delegado)
        qs = tubo.compromisos_visibles(self.delegado)
        filas, total = tubo.resumen_colectivo(qs)
        self.assertEqual(total["total"], qs.count())
        for clave in ("total", "ingresados", "pendientes", "en_proceso", "realizados"):
            self.assertEqual(total[clave], sum(f[clave] for f in filas), clave)
        ana = next(f for f in filas if f["responsable"] == self.ana.perfil_sgr)
        self.assertEqual((ana["total"], ana["realizados"], ana["pct_realizado"]), (2, 1, Decimal("50.00")))
        self.assertEqual(total["pct_realizado"], Decimal("40.00"))
        filtrado = qs.filter(responsable=self.beto.perfil_sgr)
        filas_b, total_b = tubo.resumen_colectivo(filtrado)
        self.assertEqual((total_b["total"], total_b["realizados"]), (3, 1))

    def test_item_porcentaje_tubo_usa_umbral_colectivo_como_meta(self):
        ind = Indicador.objects.create(
            nombre="Soluciones al ingreso al tubo", cargo=self.cargo, ponderador=25, meta_trimestral=80,
            unidad_medida="%", tipo_calculo=TipoCalculo.PORCENTAJE_TUBO,
        )
        from gestion.services.periodos import copiar_indicadores

        copiar_indicadores(self.periodo)
        for i in range(4):
            c = self.compromiso(self.ana)
            if i < 2:
                tubo.cambiar_estado(c.pk, "REALIZADO", self.ana)
        fila = next(f for f in calculos.filas_funcionario(self.ana.perfil_sgr, self.periodo)
                    if f["indicador_periodo"].indicador == ind)
        self.assertEqual(fila["avance"], Decimal("50.00"))
        self.assertEqual(fila["meta_ajustada"], 80)
        self.assertEqual(fila["cumplimiento_pct"], Decimal("62.50"))
        self.assertEqual(fila["ponderado"], Decimal("15.63"))


class TuboVistasTests(TuboBase):
    def test_funcionario_ve_el_tubo_de_su_delegacion_y_no_el_de_otra(self):
        c_centro = self.compromiso(self.beto, actividad_solicitud_problema="Luminaria Centro")
        c_rural = self.compromiso(self.rita, actividad_solicitud_problema="Camino Rural")
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:tubo"))
        self.assertContains(resp, "Luminaria Centro")
        self.assertNotContains(resp, "Camino Rural")
        self.assertEqual(self.client.get(reverse("gestion:compromiso_detalle", args=[c_rural.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("gestion:compromiso_editar", args=[c_centro.pk])).status_code, 403)
        resp = self.client.post(reverse("gestion:compromiso_estado", args=[c_rural.pk]), {"estado": "REALIZADO"})
        self.assertEqual(resp.status_code, 404)

    def test_vencidos_se_destacan(self):
        self.compromiso(self.ana, fecha_solicitud=date(2026, 10, 1), fecha_compromiso=date(2026, 10, 2))
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:tubo"))
        self.assertContains(resp, "ls-fila-vencido")
        self.assertContains(resp, "Vencido")

    def test_filtros_por_estado_y_fechas(self):
        self.compromiso(self.ana, actividad_solicitud_problema="Uno", fecha_compromiso=date(2026, 11, 5))
        c = self.compromiso(self.ana, actividad_solicitud_problema="Dos", fecha_compromiso=date(2026, 12, 5))
        tubo.cambiar_estado(c.pk, "EN_PROCESO", self.ana)
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:tubo"), {"estado": "EN_PROCESO"})
        self.assertContains(resp, "Dos")
        self.assertNotContains(resp, ">Uno")
        resp = self.client.get(reverse("gestion:tubo"), {"desde": "2026-11-01", "hasta": "2026-11-30"})
        self.assertContains(resp, "Uno")
        self.assertEqual(resp.context["total"]["total"], 1)

    def test_consulta_no_crea_compromisos(self):
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.get(reverse("gestion:tubo")).status_code, 200)
        self.assertEqual(self.client.get(reverse("gestion:compromiso_crear")).status_code, 403)

    @patch.object(Gestion, "periodo_semanal_abierto", return_value=True)
    def test_gestion_con_ingreso_a_tubo_ofrece_crear_y_vincula(self, _):
        ind = Indicador.objects.create(nombre="Atención", cargo=self.cargo, ponderador=100, meta_trimestral=5, unidad_medida="u")
        self.client.force_login(self.ana)
        resp = self.client.post(reverse("gestion:registrar_gestion"), {
            "tipo": "solicitud", "accion": "realizacion", "fecha": "2026-11-18", "indicador": ind.pk,
            "titulo": "Vecina pide reparar vereda", "usuario_nombre": "Vecina", "usuario_telefono": "+56 9 1111 2222",
            "ingreso_a_tubo": "on",
        })
        gestion = Gestion.objects.get()
        self.assertRedirects(resp, f"{reverse('gestion:compromiso_crear')}?gestion={gestion.pk}", fetch_redirect_response=False)
        resp = self.client.get(resp.url)
        self.assertContains(resp, gestion.codigo_evidencia)
        resp = self.client.post(reverse("gestion:compromiso_crear"), {
            "gestion": gestion.pk, "fecha_solicitud": "2026-11-18", "origen": "EXT",
            "actividad_solicitud_problema": "Reparar vereda", "responsable": self.ana.perfil_sgr.pk,
            "fecha_compromiso": "2026-11-30", "solicitante": "Vecina", "telefono_solicitante": "+56911112222",
            "territorio": "Vereda ficticia",
        })
        compromiso = Compromiso.objects.get()
        gestion.refresh_from_db()
        self.assertEqual(gestion.compromiso, compromiso)

    def test_edicion_concurrente_de_compromiso_avisa(self):
        c = self.compromiso(self.ana)
        datos = {
            "fecha_solicitud": "2026-11-02", "origen": "EXT", "actividad_solicitud_problema": "A",
            "fecha_compromiso": "2026-11-20", "version": c.version, "solicitante": "Vecina Ficticia",
            "telefono_solicitante": "+56900000000", "territorio": "Sector ficticio",
        }
        self.client.force_login(self.ana)
        self.client.post(reverse("gestion:compromiso_editar", args=[c.pk]), datos)
        resp = self.client.post(reverse("gestion:compromiso_editar", args=[c.pk]), {**datos, "actividad_solicitud_problema": "B"})
        self.assertContains(resp, "Otra persona modificó este compromiso")
        c.refresh_from_db()
        self.assertEqual(c.actividad_solicitud_problema, "A")
