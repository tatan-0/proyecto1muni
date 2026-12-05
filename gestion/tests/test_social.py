"""Fase 7 — atención social: catálogo, casos, máximo 3 gestiones, enmascarado y CA-04."""
from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from gestion.models import (
    Cargo, CasoSocial, Delegacion, Funcionario, Gestion, GestionCaso, Indicador, PerfilUsuario,
    PeriodoMedicion, SubAtencion, TipoAtencion, enmascarar,
)
from gestion.services import calculos, gestiones, social
from gestion.services.periodos import cerrar_periodo, crear_periodo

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


class SocialBase(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro social")
        self.rural = Delegacion.objects.create(nombre="Rural social")
        self.cargo = Cargo.objects.create(nombre="Gestor Social prueba", prefijo="GSO")
        self.item_atencion = Indicador.objects.create(
            cargo=self.cargo, nombre="Atención social presencial", ponderador=50, meta_trimestral=10,
            unidad_medida="atenciones",
        )
        self.item_visita = Indicador.objects.create(
            cargo=self.cargo, nombre="Visitas a terreno", ponderador=50, meta_trimestral=5, unidad_medida="visitas",
        )
        self.gestor = usuario("gestor_s", "FUNCIONARIO", self.centro, self.cargo)
        self.otro_gestor = usuario("gestor_r", "FUNCIONARIO", self.rural, self.cargo)
        self.delegado = usuario("delegado_s", "DELEGADO", self.centro)
        self.verificador = usuario("verif_s", "VERIFICADOR", self.centro)
        self.consulta = usuario("consulta_s", "CONSULTA", self.centro)
        self.admin = User.objects.create_superuser("adm_s", password=CLAVE)
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="T4 social", fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31)),
            self.admin,
        )
        self.tipo = TipoAtencion.objects.get(nombre="GESTIÓN DE SUBSIDIOS")
        self.sub = SubAtencion.objects.get(tipo=self.tipo, nombre="PGU")

    def caso(self, autor=None, **extra):
        autor = autor or self.gestor
        datos = {
            "funcionario": autor.perfil_sgr, "fecha_ingreso": date(2026, 11, 2), "tipo": self.tipo,
            "subatencion": self.sub, "usuario_nombre": "Vecina Ficticia", "usuario_telefono": "900000000",
            "identificador_usuario": "11.111.111-1",
        }
        datos.update(extra)
        return social.crear_caso(CasoSocial(**datos), autor)

    def gestion_caso(self, caso, indicador=None, **extra):
        datos = {"tipo": GestionCaso.Tipo.ATENCION, "fecha_realizada": date(2026, 11, 3)}
        datos.update(extra)
        return social.agregar_gestion(caso, GestionCaso(**datos), self.gestor, indicador=indicador)


class CatalogoTests(SocialBase):
    def test_catalogo_sembrado_por_migracion(self):
        nombres = set(TipoAtencion.objects.values_list("nombre", flat=True))
        self.assertTrue({"INFORMES SOCIALES", "GESTIÓN DE SUBSIDIOS", "DERIVACIONES", "OTRAS GESTIONES SOCIALES"} <= nombres)
        self.assertEqual(
            set(SubAtencion.objects.filter(tipo=self.tipo).values_list("nombre", flat=True)), {"IPS", "PGU", "SUF", "SAP"}
        )
        self.assertEqual(SubAtencion.objects.filter(tipo__nombre="INFORMES SOCIALES").count(), 3)

    def test_mantenedor_solo_admin_y_borrado_logico(self):
        self.client.force_login(self.gestor)
        self.assertEqual(self.client.get(reverse("maestros:tipos-atencion-lista")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("maestros:subatenciones-lista")), "PGU")
        self.client.post(reverse("maestros:subatenciones-desactivar", args=[self.sub.pk]))
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.activo)
        self.assertTrue(SubAtencion.objects.filter(pk=self.sub.pk).exists())

    def test_subatencion_debe_corresponder_al_tipo(self):
        otro = TipoAtencion.objects.get(nombre="DERIVACIONES")
        with self.assertRaises(ValidationError):
            self.caso(tipo=otro)


class CasoGestionesTests(SocialBase):
    def test_maximo_tres_gestiones_numeradas(self):
        caso = self.caso()
        ordenes = [self.gestion_caso(caso).orden for _ in range(3)]
        self.assertEqual(ordenes, [1, 2, 3])
        with self.assertRaises(ValidationError):
            self.gestion_caso(caso)
        self.assertEqual(caso.gestiones_caso.count(), 3)

    def test_diferencia_de_dias(self):
        caso = self.caso()
        g = self.gestion_caso(
            caso, tipo=GestionCaso.Tipo.VISITA, fecha_programada_visita=date(2026, 11, 5), fecha_realizada=date(2026, 11, 9)
        )
        self.assertEqual(g.diferencia_dias, 4)
        sin_realizar = self.gestion_caso(
            caso, tipo=GestionCaso.Tipo.VISITA, fecha_programada_visita=date(2026, 11, 5), fecha_realizada=None
        )
        self.assertIsNone(sin_realizar.diferencia_dias)

    def test_ca04_caso_con_tres_gestiones_suma_sin_doble_conteo(self):
        """CA-04: el caso no suma por sí mismo; cada gestión vinculada suma una vez tras validarse."""
        caso = self.caso()
        self.gestion_caso(caso, indicador=self.item_atencion)
        self.gestion_caso(caso, indicador=self.item_visita, tipo=GestionCaso.Tipo.VISITA)
        self.gestion_caso(caso, tipo=GestionCaso.Tipo.DERIVACION)  # sin ítem: no suma
        generadas = Gestion.objects.filter(gestion_caso__caso=caso)
        self.assertEqual(generadas.count(), 2)
        self.assertTrue(all(g.estado_validacion == "PENDIENTE" for g in generadas))
        self.assertEqual(Gestion.objects.filter(funcionario=self.gestor.perfil_sgr).count(), 2)

        for g in generadas:
            gestiones.validar(g.pk, self.verificador, "aprobar")
        filas = {f["indicador_periodo"].nombre: f for f in calculos.filas_funcionario(self.gestor.perfil_sgr, self.periodo, date(2026, 11, 30))}
        self.assertEqual(filas["Atención social presencial"]["avance"], 1)
        self.assertEqual(filas["Visitas a terreno"]["avance"], 1)

    def test_gestion_generada_lleva_datos_del_caso(self):
        caso = self.caso()
        gc = self.gestion_caso(caso, indicador=self.item_atencion)
        g = gc.gestion
        self.assertTrue(g.codigo_evidencia.startswith("GSO1103-"))
        self.assertEqual(g.usuario_nombre, "Vecina Ficticia")
        self.assertTrue(g.contabilizable)

    def test_item_que_suma_exige_fecha_realizada(self):
        caso = self.caso()
        with self.assertRaises(ValidationError):
            self.gestion_caso(caso, indicador=self.item_atencion, fecha_realizada=None,
                              fecha_programada_visita=date(2026, 11, 10))

    def test_registrar_realizacion_posterior_genera_una_sola_gestion(self):
        caso = self.caso()
        gc = self.gestion_caso(caso, tipo=GestionCaso.Tipo.VISITA, fecha_programada_visita=date(2026, 11, 10),
                               fecha_realizada=None)
        gc.fecha_realizada = date(2026, 11, 12)
        social.actualizar_gestion(gc, self.gestor, indicador=self.item_visita)
        social.actualizar_gestion(gc, self.gestor, indicador=self.item_visita)
        self.assertEqual(Gestion.objects.filter(gestion_caso=gc).count(), 1)
        self.assertEqual(Gestion.objects.count(), 1)

    def test_gestion_aprobada_bloquea_edicion(self):
        caso = self.caso()
        gc = self.gestion_caso(caso, indicador=self.item_atencion)
        gestiones.validar(gc.gestion_id, self.verificador, "aprobar")
        gc.resultado = "Cambio tardío"
        with self.assertRaises(ValidationError):
            social.actualizar_gestion(gc, self.gestor)

    def test_periodo_cerrado_bloquea_registro(self):
        cerrar_periodo(self.periodo, self.admin)
        with self.assertRaises(ValidationError):
            self.caso()


class PrivacidadYPermisosTests(SocialBase):
    def test_enmascarar(self):
        self.assertEqual(enmascarar("11.111.111-1"), "11•••••••••1")
        self.assertEqual(enmascarar(""), "")

    def test_identificador_visible_solo_para_gestor_delegado_y_admin(self):
        caso = self.caso()
        for u in (self.gestor, self.delegado, self.admin):
            self.assertEqual(social.identificador_para(u, caso), "11.111.111-1", u.username)
        for u in (self.verificador, self.consulta):
            self.assertEqual(social.identificador_para(u, caso), "11•••••••••1", u.username)

    def test_pantalla_enmascara_para_verificador(self):
        caso = self.caso()
        self.client.force_login(self.verificador)
        r = self.client.get(reverse("gestion:caso_detalle", args=[caso.pk]))
        self.assertContains(r, "11•••••••••1")
        self.assertNotContains(r, "11.111.111-1")
        r = self.client.get(reverse("gestion:casos"))
        self.assertNotContains(r, "11.111.111-1")

    def test_acceso_horizontal_bloqueado(self):
        caso = self.caso()
        self.client.force_login(self.otro_gestor)
        self.assertEqual(self.client.get(reverse("gestion:caso_detalle", args=[caso.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("gestion:gestion_caso_crear", args=[caso.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("gestion:casos")), "Vecina Ficticia")
        with self.assertRaises(PermissionDenied):
            social.agregar_gestion(caso, GestionCaso(tipo=GestionCaso.Tipo.ATENCION), self.otro_gestor)

    def test_consulta_y_verificador_no_editan(self):
        caso = self.caso()
        for u in (self.consulta, self.verificador):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("gestion:caso_editar", args=[caso.pk])).status_code, 403)
            self.assertEqual(self.client.get(reverse("gestion:caso_crear")).status_code, 403)  # sin ficha SGR no registran casos

    def test_funcionario_no_crea_casos_para_otro(self):
        with self.assertRaises(PermissionDenied):
            social.crear_caso(CasoSocial(
                funcionario=self.otro_gestor.perfil_sgr, fecha_ingreso=date(2026, 11, 2), tipo=self.tipo,
                usuario_nombre="X",
            ), self.gestor)

    def test_flujo_web_completo(self):
        self.client.force_login(self.gestor)
        r = self.client.post(reverse("gestion:caso_crear"), {
            "funcionario": self.gestor.perfil_sgr.pk, "fecha_ingreso": "2026-11-02", "tipo": self.tipo.pk,
            "subatencion": self.sub.pk, "usuario_nombre": "Vecino Demo", "usuario_telefono": "",
            "identificador_usuario": "", "observaciones": "",
        })
        caso = CasoSocial.objects.get(usuario_nombre="Vecino Demo")
        self.assertRedirects(r, reverse("gestion:caso_detalle", args=[caso.pk]))
        r = self.client.post(reverse("gestion:gestion_caso_crear", args=[caso.pk]), {
            "tipo": "ATENCION", "unidad": "Social", "fecha_realizada": "2026-11-03", "resultado": "Orientado",
            "indicador": self.item_atencion.pk,
        })
        self.assertRedirects(r, reverse("gestion:caso_detalle", args=[caso.pk]))
        self.assertEqual(caso.gestiones_caso.get().gestion.indicador, self.item_atencion)

    def test_caso_con_tubo_redirige_a_compromiso_precargado(self):
        self.client.force_login(self.gestor)
        r = self.client.post(reverse("gestion:caso_crear"), {
            "funcionario": self.gestor.perfil_sgr.pk, "fecha_ingreso": "2026-11-02", "tipo": self.tipo.pk,
            "usuario_nombre": "Vecino Tubo", "ingreso_a_tubo": "on",
        })
        caso = CasoSocial.objects.get(usuario_nombre="Vecino Tubo")
        destino = f"{reverse('gestion:compromiso_crear')}?caso={caso.pk}"
        self.assertRedirects(r, destino)
        self.assertContains(self.client.get(destino), "Vecino Tubo")
