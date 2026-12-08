"""Fase 9 — seguridad (guía §14.2): intentos de login, acceso horizontal, POST obligatorio, errores y archivos."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gestion.models import (
    Cargo, CasoSocial, Compromiso, Delegacion, Funcionario, Gestion, Indicador, PerfilUsuario, PeriodoMedicion,
    TipoAtencion, ruta_adjunto_ajuste, ruta_evidencia_tarea,
)
from gestion.services import social, tubo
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


@override_settings(LOGIN_MAX_INTENTOS=3, LOGIN_MAX_INTENTOS_IP=10, LOGIN_BLOQUEO_SEGUNDOS=60)
class LimiteLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = usuario("login_lim", "FUNCIONARIO")

    def tearDown(self):
        cache.clear()

    def intentar(self, clave):
        return self.client.post(reverse("gestion:login"), {"username": "login_lim", "password": clave})

    def test_bloquea_tras_intentos_fallidos_incluso_con_clave_correcta(self):
        for _ in range(3):
            self.assertEqual(self.intentar("mala").status_code, 200)
        r = self.intentar(CLAVE)
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "Demasiados intentos", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_correcto_reinicia_el_contador(self):
        self.intentar("mala")
        self.intentar("mala")
        self.assertEqual(self.intentar(CLAVE).status_code, 302)
        self.client.logout()
        self.intentar("mala")
        self.intentar("mala")
        self.assertEqual(self.intentar(CLAVE).status_code, 302)

    def test_limite_por_ip_frente_a_rociado_de_usuarios(self):
        for i in range(10):
            self.client.post(reverse("gestion:login"), {"username": f"otro{i}", "password": "x"})
        self.assertEqual(self.intentar(CLAVE).status_code, 429)


class AccesoHorizontalTests(TestCase):
    """CA-07: el delegado de Centro no ve ni edita datos de Rural."""

    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro seg")
        self.rural = Delegacion.objects.create(nombre="Rural seg")
        self.cargo = Cargo.objects.create(nombre="Territorial seg", prefijo="TSG")
        self.item = Indicador.objects.create(cargo=self.cargo, nombre="Ítem", ponderador=100, meta_trimestral=5,
                                             unidad_medida="u")
        hoy = timezone.localdate()
        self.admin = User.objects.create_superuser("adm_seg", password=CLAVE)
        crear_periodo(PeriodoMedicion(nombre="P seg", fecha_inicio=hoy - timedelta(days=20),
                                      fecha_termino=hoy + timedelta(days=60)), self.admin)
        self.delegado_centro = usuario("deleg_centro", "DELEGADO", self.centro)
        self.rita = usuario("rita_rural", "FUNCIONARIO", self.rural, self.cargo)
        self.gestion_rural = registrar(Gestion(
            funcionario=self.rita.perfil_sgr, indicador=self.item, fecha=hoy, titulo="Rural",
            usuario_nombre="X", usuario_telefono="+56900000009",
        ), self.rita)
        self.compromiso_rural = tubo.crear(Compromiso(
            fecha_solicitud=hoy, actividad_solicitud_problema="Rural", delegacion=self.rural,
            responsable=self.rita.perfil_sgr, fecha_compromiso=hoy + timedelta(days=5),
            solicitante="Vecina Ficticia", telefono_solicitante="+56900000000", territorio="Sector ficticio",
        ), self.rita)
        self.caso_rural = social.crear_caso(CasoSocial(
            funcionario=self.rita.perfil_sgr, fecha_ingreso=hoy, tipo=TipoAtencion.objects.first(),
            usuario_nombre="Vecino Rural",
        ), self.rita)
        self.client.force_login(self.delegado_centro)

    def test_no_ve_registros_de_otra_delegacion(self):
        rutas = [
            reverse("gestion:gestion_detalle", args=[self.gestion_rural.pk]),
            reverse("gestion:compromiso_detalle", args=[self.compromiso_rural.pk]),
            reverse("gestion:compromiso_editar", args=[self.compromiso_rural.pk]),
            reverse("gestion:caso_detalle", args=[self.caso_rural.pk]),
            reverse("gestion:caso_editar", args=[self.caso_rural.pk]),
        ]
        for ruta in rutas:
            self.assertIn(self.client.get(ruta).status_code, (403, 404), ruta)
        r = self.client.get(reverse("gestion:exportar", args=["ficha"]), {"funcionario": self.rita.perfil_sgr.pk})
        self.assertEqual(r.status_code, 404)

    def test_no_modifica_registros_de_otra_delegacion(self):
        self.client.post(reverse("gestion:validar_gestion", args=[self.gestion_rural.pk]), {"accion": "aprobar"})
        self.client.post(reverse("gestion:compromiso_estado", args=[self.compromiso_rural.pk]),
                         {"estado": "REALIZADO", "version": self.compromiso_rural.version})
        self.gestion_rural.refresh_from_db()
        self.compromiso_rural.refresh_from_db()
        self.assertEqual(self.gestion_rural.estado_validacion, "PENDIENTE")
        self.assertEqual(self.compromiso_rural.estado, "INGRESADO")

    def test_listados_no_filtran_datos_ajenos(self):
        for nombre in ("gestiones_lista", "tubo", "casos"):
            r = self.client.get(reverse(f"gestion:{nombre}"))
            self.assertNotContains(r, self.gestion_rural.codigo_evidencia)
            self.assertNotContains(r, "Vecino Rural")


class AccionesSoloPostTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("adm_post", password=CLAVE))

    def test_get_en_acciones_responde_405(self):
        rutas = [
            reverse("gestion:validar_gestion", args=[1]),
            reverse("gestion:compromiso_estado", args=[1]),
            reverse("gestion:compromiso_reasignar", args=[1]),
            reverse("gestion:periodo_cerrar", args=[1]),
            reverse("gestion:periodo_reabrir", args=[1]),
            reverse("gestion:alerta_revisada"),
            reverse("gestion:comentar_gestion", args=[1]),
            reverse("gestion:comentar_compromiso", args=[1]),
            reverse("gestion:metas_eliminar", args=[1]),
        ]
        for ruta in rutas:
            self.assertEqual(self.client.get(ruta).status_code, 405, ruta)


class ErroresYArchivosTests(TestCase):
    @override_settings(DEBUG=False)
    def test_404_sin_trazas_tecnicas(self):
        r = self.client.get("/no-existe-esta-ruta/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "No encontramos esta página", status_code=404)
        self.assertNotContains(r, "Traceback", status_code=404)
        self.assertNotContains(r, "urlpatterns", status_code=404)

    def test_nombres_de_archivo_no_conservan_el_original(self):
        for ruta in (ruta_evidencia_tarea(None, "RUT 12.345.678-5 Juan Perez.png"),
                     ruta_adjunto_ajuste(None, "reclamo de Juan Perez.pdf")):
            self.assertNotIn("Juan", ruta)
            self.assertNotIn("12.345", ruta)
        self.assertTrue(ruta_evidencia_tarea(None, "x.exe").endswith(".jpg"))

    def test_rutas_nuevas_exigen_sesion(self):
        for nombre in ("casos", "alertas", "auditoria", "tubo", "gestiones_lista", "bandeja_validacion"):
            r = self.client.get(reverse(f"gestion:{nombre}"))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertIn(reverse("gestion:login"), r["Location"])
