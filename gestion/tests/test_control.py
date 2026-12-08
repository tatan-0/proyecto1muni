"""Fase 8 — auditoría, alertas revisadas, comentarios y exportación CSV/XLSX."""
import io
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from gestion.models import (
    AlertaRevisada, Cargo, CasoSocial, Comentario, Compromiso, Delegacion, Funcionario, Gestion, Indicador,
    MetaIndividual, PerfilUsuario, PeriodoMedicion, RegistroAuditoria, TipoAtencion,
)
from gestion.services import alertas, social, tubo
from gestion.services.gestiones import registrar
from gestion.services.periodos import crear_periodo

User = get_user_model()
CLAVE = "x-Clave-123"


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password=CLAVE)
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


class ControlBase(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro control")
        self.rural = Delegacion.objects.create(nombre="Rural control")
        self.cargo = Cargo.objects.create(nombre="Territorial control", prefijo="TCT")
        self.item = Indicador.objects.create(
            cargo=self.cargo, nombre="Reuniones", ponderador=100, meta_trimestral=10, unidad_medida="reuniones"
        )
        self.ana = usuario("ana_c", "FUNCIONARIO", self.centro, self.cargo)
        self.rita = usuario("rita_c", "FUNCIONARIO", self.rural, self.cargo)
        self.delegado = usuario("delegado_c", "DELEGADO", self.centro)
        self.verificador = usuario("verif_c", "VERIFICADOR", self.centro)
        self.consulta = usuario("consulta_c", "CONSULTA", self.centro)
        self.coord = usuario("coord_c", "COORDINADOR")
        self.admin = User.objects.create_superuser("adm_c", password=CLAVE)
        hoy = timezone.localdate()
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="Vigente control", fecha_inicio=hoy - timedelta(days=30),
                            fecha_termino=hoy + timedelta(days=60)),
            self.admin,
        )
        self.hoy = hoy

    def gestion(self, autor, titulo="Reunión JJVV", **extra):
        datos = {
            "funcionario": autor.perfil_sgr, "indicador": self.item, "fecha": self.hoy, "titulo": titulo,
            "usuario_nombre": "Vecino Ficticio", "usuario_telefono": "900000000",
        }
        datos.update(extra)
        return registrar(Gestion(**datos), autor)


class AuditoriaTests(ControlBase):
    def test_solo_admin_y_coordinador_consultan(self):
        for u, esperado in ((self.admin, 200), (self.coord, 200), (self.delegado, 403), (self.ana, 403),
                            (self.consulta, 403), (self.verificador, 403)):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("gestion:auditoria")).status_code, esperado, u.username)

    def test_filtros_por_entidad_y_usuario(self):
        self.gestion(self.ana)
        self.client.force_login(self.admin)
        r = self.client.get(reverse("gestion:auditoria"), {"entidad": "gestion", "usuario": self.ana.pk})
        self.assertEqual(r.context["pagina"].paginator.count, 1)
        r = self.client.get(reverse("gestion:auditoria"), {"entidad": "periodomedicion"})
        self.assertTrue(all(x.entidad == "periodomedicion" for x in r.context["pagina"]))

    def test_registro_no_se_modifica_ni_borra(self):
        registro = RegistroAuditoria.objects.first()
        registro.detalle = "alterado"
        with self.assertRaises(ValidationError):
            registro.save()
        with self.assertRaises(ValidationError):
            registro.delete()
        self.client.force_login(self.ana)
        self.assertEqual(self.client.post(reverse("gestion:auditoria"), {"detalle": "x"}).status_code, 405)

    def test_operativo_no_modifica_auditoria_en_admin(self):
        self.client.force_login(self.delegado)
        registro = RegistroAuditoria.objects.first()
        r = self.client.post(reverse("admin:gestion_registroauditoria_change", args=[registro.pk]), {})
        self.assertIn(r.status_code, (302, 403))
        registro.refresh_from_db()
        self.assertNotEqual(registro.detalle, "x")

    def test_metas_quedan_auditadas(self):
        self.client.force_login(self.coord)
        self.client.post(reverse("gestion:metas_crear"), {
            "funcionario": self.ana.perfil_sgr.pk, "indicador": self.item.pk, "periodo": self.periodo.pk, "meta": 7,
        })
        meta = MetaIndividual.objects.get()
        registro = RegistroAuditoria.objects.get(entidad="metaindividual", accion="crear")
        self.assertEqual(registro.valor_nuevo["meta"], 7)
        self.assertEqual(registro.entidad_id, str(meta.pk))

    def test_cambio_de_clave_auditado_sin_contrasena(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("gestion:usuario_clave", args=[self.ana.pk]),
                         {"password1": "Otra-Clave-987", "password2": "Otra-Clave-987"})
        registro = RegistroAuditoria.objects.filter(entidad="usuario", accion="cambiar_clave").get()
        self.assertNotIn("Otra-Clave-987", str(registro.valor_nuevo) + registro.detalle)


class AlertasTests(ControlBase):
    def setUp(self):
        super().setUp()
        self.vencido = tubo.crear(Compromiso(
            fecha_solicitud=self.hoy - timedelta(days=10), actividad_solicitud_problema="Luminaria",
            delegacion=self.centro, responsable=self.ana.perfil_sgr, fecha_compromiso=self.hoy - timedelta(days=2),
            solicitante="Vecina Ficticia", telefono_solicitante="+56900000000", territorio="Sector ficticio",
        ), self.ana)
        self.clave = f"compromiso_vencido:{self.vencido.pk}"

    def test_marcar_revisada_la_oculta_solo_para_ese_usuario(self):
        self.assertIn(self.clave, [a["clave"] for a in alertas.alertas_para(self.delegado)])
        self.client.force_login(self.delegado)
        self.client.post(reverse("gestion:alerta_revisada"), {"clave": self.clave})
        self.assertNotIn(self.clave, [a["clave"] for a in alertas.alertas_para(self.delegado)])
        self.assertIn(self.clave, [a["clave"] for a in alertas.alertas_para(self.delegado, incluir_revisadas=True)])
        self.assertIn(self.clave, [a["clave"] for a in alertas.alertas_para(self.admin)])

    def test_clave_inexistente_o_ajena_no_se_guarda(self):
        self.client.force_login(self.delegado)
        self.client.post(reverse("gestion:alerta_revisada"), {"clave": "compromiso_vencido:99999"})
        self.assertFalse(AlertaRevisada.objects.exists())

    def test_consulta_no_marca_y_get_no_permitido(self):
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.post(reverse("gestion:alerta_revisada"), {"clave": self.clave}).status_code, 403)
        self.client.force_login(self.delegado)
        self.assertEqual(self.client.get(reverse("gestion:alerta_revisada")).status_code, 405)

    def test_vista_de_alertas_y_csrf(self):
        self.client.force_login(self.delegado)
        self.assertContains(self.client.get(reverse("gestion:alertas")), "Luminaria")
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.delegado)
        self.assertEqual(csrf.post(reverse("gestion:alerta_revisada"), {"clave": self.clave}).status_code, 403)


class CargoSinMatrizTests(ControlBase):
    """D-050: un cargo sin indicadores en el período no genera alertas de avance ni cuenta como rezagado."""

    def setUp(self):
        super().setUp()
        sin_matriz = Cargo.objects.create(nombre="Delegado sin matriz", prefijo="DSM")
        self.delegada = usuario("delegada_sm", "FUNCIONARIO", self.centro, sin_matriz).perfil_sgr

    def test_resultado_sin_matriz_no_tiene_semaforo(self):
        from gestion.services import calculos
        r = calculos.resultado_funcionario(self.delegada, self.periodo, hoy=self.hoy)
        self.assertFalse(r["con_matriz"])
        self.assertEqual(r["semaforo"], calculos.SIN_MATRIZ)
        self.assertEqual(r["semaforo_txt"], "Sin matriz SGR")

    def test_no_genera_alertas_de_avance_ni_sin_ingresos(self):
        claves = [a["clave"] for a in alertas.alertas_para(self.admin)]
        self.assertNotIn(f"avance_bajo:{self.delegada.pk}:{self.periodo.pk}", claves)
        self.assertFalse([c for c in claves if c.startswith(f"sin_ingresos:{self.delegada.pk}:")])
        self.assertIn(f"avance_bajo:{self.ana.perfil_sgr.pk}:{self.periodo.pk}", claves)

    def test_fuera_de_rezagados_promedio_y_conteo(self):
        from gestion.services import resumen
        funcionarios = Funcionario.objects.filter(delegacion=self.centro)
        self.assertNotIn(self.delegada, [r["funcionario"] for r in resumen.rezagados(funcionarios, self.periodo, self.hoy, True)])
        datos = resumen.resumen_delegacion(funcionarios, self.periodo, self.hoy)
        self.assertEqual(sum(datos["semaforos"].values()), 1)
        solo_ana = resumen.resumen_delegacion(funcionarios.exclude(pk=self.delegada.pk), self.periodo, self.hoy)
        self.assertEqual(datos["promedio"], solo_ana["promedio"])

    def test_ficha_muestra_sin_matriz(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("gestion:ficha"), {"funcionario": self.delegada.pk, "periodo": self.periodo.pk})
        self.assertContains(r, "ls-semaforo--SIN_MATRIZ")


class MenuRegistrarGestionTests(ControlBase):
    """D-054: "Registrar gestión" solo aparece a quien tiene perfil de funcionario activo."""

    def test_menu_segun_perfil(self):
        url = reverse("gestion:registrar_gestion")
        for u, ve in ((self.ana, True), (self.admin, False), (self.coord, False), (self.delegado, False),
                      (self.consulta, False)):
            self.client.force_login(u)
            r = self.client.get(reverse("gestion:dashboard"))
            self.assertEqual(f'href="{url}"' in r.content.decode(), ve, u.username)

    def test_funcionario_inactivo_no_lo_ve(self):
        perfil = self.ana.perfil_sgr
        perfil.activo = False
        perfil.save()
        self.client.force_login(self.ana)
        r = self.client.get(reverse("gestion:dashboard"))
        self.assertNotContains(r, f'href="{reverse("gestion:registrar_gestion")}"')


class ComentariosTests(ControlBase):
    def test_comentar_gestion_y_compromiso_visibles(self):
        g = self.gestion(self.ana)
        self.client.force_login(self.verificador)
        r = self.client.post(reverse("gestion:comentar_gestion", args=[g.pk]), {"texto": "Falta la foto"})
        self.assertRedirects(r, reverse("gestion:gestion_detalle", args=[g.pk]))
        self.assertEqual(g.comentarios.get().texto, "Falta la foto")
        self.assertContains(self.client.get(reverse("gestion:gestion_detalle", args=[g.pk])), "Falta la foto")
        c = tubo.crear(Compromiso(
            fecha_solicitud=self.hoy, actividad_solicitud_problema="Poda", delegacion=self.centro,
            responsable=self.ana.perfil_sgr, fecha_compromiso=self.hoy + timedelta(days=10),
            solicitante="Vecina Ficticia", telefono_solicitante="+56900000000", territorio="Sector ficticio",
        ), self.ana)
        self.client.force_login(self.ana)
        self.client.post(reverse("gestion:comentar_compromiso", args=[c.pk]), {"texto": "Coordinado con DISERCO"})
        self.assertEqual(c.comentarios.count(), 1)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="comentar", entidad="compromiso").exists())

    def test_acceso_horizontal_y_solo_lectura(self):
        g = self.gestion(self.ana)
        self.client.force_login(self.rita)
        self.assertEqual(self.client.post(reverse("gestion:comentar_gestion", args=[g.pk]), {"texto": "x"}).status_code, 404)
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.post(reverse("gestion:comentar_gestion", args=[g.pk]), {"texto": "x"}).status_code, 403)
        self.assertFalse(Comentario.objects.exists())

    def test_comentario_vacio_se_rechaza(self):
        g = self.gestion(self.ana)
        self.client.force_login(self.ana)
        self.client.post(reverse("gestion:comentar_gestion", args=[g.pk]), {"texto": "   "})
        self.assertFalse(Comentario.objects.exists())


class ExportacionTests(ControlBase):
    def _libro(self, respuesta):
        self.assertEqual(respuesta.status_code, 200)
        return load_workbook(io.BytesIO(respuesta.content)).active

    def test_gestiones_xlsx_solo_ambito_y_metadatos(self):
        propia = self.gestion(self.ana)
        ajena = self.gestion(self.rita, titulo="Rural")
        self.client.force_login(self.delegado)
        hoja = self._libro(self.client.get(reverse("gestion:exportar", args=["gestiones"]), {"formato": "xlsx"}))
        valores = [str(c.value) for fila in hoja.iter_rows() for c in fila if c.value is not None]
        self.assertIn(propia.codigo_evidencia, valores)
        self.assertNotIn(ajena.codigo_evidencia, valores)
        self.assertIn("Generado por", valores)
        self.assertIn("delegado_c", valores)
        self.assertIn("Estado de validación", valores)

    def test_csv_con_filtros_y_sin_inyeccion_de_formulas(self):
        self.gestion(self.ana, titulo="=HYPERLINK(\"http://x\")")
        self.client.force_login(self.ana)
        r = self.client.get(reverse("gestion:exportar", args=["gestiones"]),
                            {"formato": "csv", "estado": "PENDIENTE"})
        texto = r.content.decode("utf-8-sig")
        self.assertIn("attachment;", r["Content-Disposition"])
        self.assertIn("'=HYPERLINK", texto)
        self.assertIn("Filtros aplicados", texto)
        self.assertNotIn("Filtros aplicados;Ninguno", texto)

    def test_ficha_de_otra_delegacion_404(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse("gestion:exportar", args=["ficha"]), {"funcionario": self.rita.perfil_sgr.pk})
        self.assertEqual(r.status_code, 404)
        r = self.client.get(reverse("gestion:exportar", args=["ficha"]), {"formato": "xlsx"})
        self.assertEqual(r.status_code, 200)

    def test_resumen_tubo_y_formato_invalido(self):
        self.client.force_login(self.coord)
        self.assertEqual(self.client.get(reverse("gestion:exportar", args=["resumen"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("gestion:exportar", args=["tubo"]), {"formato": "csv"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("gestion:exportar", args=["tubo"]), {"formato": "pdf"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("gestion:exportar", args=["otra"])).status_code, 404)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="exportar").exists())

    def test_casos_exportan_identificador_enmascarado(self):
        social.crear_caso(CasoSocial(
            funcionario=self.ana.perfil_sgr, fecha_ingreso=self.hoy, tipo=TipoAtencion.objects.first(),
            usuario_nombre="Vecina", identificador_usuario="22.222.222-2",
        ), self.ana)
        self.client.force_login(self.verificador)
        texto = self.client.get(reverse("gestion:exportar", args=["casos"]), {"formato": "csv"}).content.decode("utf-8-sig")
        self.assertIn("22•••••••••2", texto)
        self.assertNotIn("22.222.222-2", texto)

    def test_anonimo_redirigido(self):
        r = self.client.get(reverse("gestion:exportar", args=["gestiones"]))
        self.assertEqual(r.status_code, 302)
