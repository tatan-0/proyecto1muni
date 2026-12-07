import io
import tempfile
from datetime import date, datetime
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from gestion.models import (
    Cargo, Delegacion, Funcionario, Gestion, Indicador, PerfilUsuario, PeriodoMedicion,
)
from gestion.services import resumen as servicio_resumen
from gestion.services.periodos import crear_periodo

User = get_user_model()
HOY = date(2026, 11, 13)  # viernes: 10 de 20 días hábiles del período


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password="x-Clave-123")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


@patch("gestion.views.dashboard.timezone.localdate", return_value=HOY)
@patch("gestion.services.alertas.timezone.localdate", return_value=HOY)
class TablerosTests(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro tab")
        self.rural = Delegacion.objects.create(nombre="Rural tab")
        self.cargo = Cargo.objects.create(nombre="Gestor tab", prefijo="GTB")
        self.ind = Indicador.objects.create(nombre="Atención tab", cargo=self.cargo, ponderador=100,
                                            meta_trimestral=10, unidad_medida="u")
        self.ana = usuario("ana_tab", "FUNCIONARIO", self.centro, self.cargo)
        self.beto = usuario("beto_tab", "FUNCIONARIO", self.centro, self.cargo)
        self.rita = usuario("rita_tab", "FUNCIONARIO", self.rural, self.cargo)
        self.delegado = usuario("deleg_tab", "DELEGADO", self.centro)
        self.verif = usuario("verif_tab", "VERIFICADOR", self.centro)
        self.coord = usuario("coord_tab", "COORDINADOR")
        self.admin = User.objects.create_superuser("adm_tab", password="x-Clave-123")
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="Nov tab", fecha_inicio=date(2026, 11, 2), fecha_termino=date(2026, 11, 27)),
            self.admin,
        )

    def gestion(self, user, n=1, fecha=date(2026, 11, 3), estado="APROBADA", titulo="Atención"):
        for i in range(n):
            g = Gestion.objects.create(
                funcionario=user.perfil_sgr, indicador=self.ind, fecha=fecha, titulo=f"{titulo} {i}",
                usuario_nombre="V", usuario_telefono="9", creado_por=user, estado_validacion=estado,
            )
        return g

    # --- Ficha -----------------------------------------------------------------------
    def test_ficha_muestra_items_totales_semaforo_y_enlace_al_detalle(self, *_):
        self.gestion(self.ana, 5)
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:ficha"))
        self.assertContains(resp, "Atención tab")
        self.assertContains(resp, "Cumplimiento total ponderado")
        self.assertContains(resp, "ls-semaforo--VERDE")  # 50 % = objetivo al día 50 %
        self.assertContains(resp, f"indicador={self.ind.pk}&periodo={self.periodo.pk}")

    def test_ficha_permite_ver_periodos_anteriores(self, *_):
        anterior = crear_periodo(
            PeriodoMedicion(nombre="Oct tab", fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 10, 30)),
            self.admin,
        )
        self.gestion(self.ana, 2, fecha=date(2026, 10, 5))
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:ficha"), {"periodo": anterior.pk})
        self.assertEqual(resp.context["periodo"], anterior)
        self.assertEqual(resp.context["resultado"]["filas"][0]["avance"], 2)

    # --- Resumen de delegación (RF-030, CA-06, regla 10) ---------------------------------
    def test_resumen_delegacion_ingresos_promedios_y_colectivo(self, *_):
        with patch("django.utils.timezone.now", return_value=timezone.make_aware(datetime(2026, 11, 10, 9))):
            self.gestion(self.ana, 4)
        equipo = Funcionario.objects.filter(delegacion=self.centro)
        r = servicio_resumen.resumen_delegacion(equipo, self.periodo, HOY)
        ana = next(f for f in r["filas"] if f["funcionario"].usuario == self.ana)
        beto = next(f for f in r["filas"] if f["funcionario"].usuario == self.beto)
        self.assertEqual((ana["ultimo_ingreso"], ana["dias_desde_ultimo"], ana["ingresos"]), (date(2026, 11, 10), 3, 4))
        self.assertEqual(ana["promedio_diario"], D("0.40"))
        self.assertEqual((beto["ingresos"], beto["ultimo_ingreso"]), (0, None))
        self.assertEqual(r["total_ingresos"], sum(f["ingresos"] for f in r["filas"]))
        self.assertEqual(r["promedio"], (ana["total"] + beto["total"]) / 2)
        self.assertEqual(r["umbral_colectivo"], 80)

    def test_resumen_de_delegado_no_incluye_otra_delegacion(self, *_):
        self.client.force_login(self.delegado)
        resp = self.client.get(reverse("gestion:resumen"), {"delegacion": self.rural.pk})
        self.assertNotContains(resp, "Func rita_tab")
        resp = self.client.get(reverse("gestion:resumen"))
        self.assertContains(resp, "Func ana_tab")
        self.assertContains(resp, "Puntaje de equipo")

    # --- Vista global por cargos y rezagados ------------------------------------------------
    def test_vista_por_cargos_solo_coordinacion(self, *_):
        self.client.force_login(self.delegado)
        self.assertEqual(self.client.get(reverse("gestion:resumen_cargos")).status_code, 403)
        self.gestion(self.ana, 3)
        self.gestion(self.rita, 2)
        self.client.force_login(self.coord)
        resp = self.client.get(reverse("gestion:resumen_cargos"))
        self.assertEqual(resp.status_code, 200)
        bloque = resp.context["bloques"][0]
        self.assertEqual(bloque["items"][0]["logrado"], 5)
        self.assertEqual(bloque["items"][0]["meta"], 30)

    def test_rezagados_lista_a_quien_esta_en_rojo(self, *_):
        self.gestion(self.ana, 5)  # 50 % → verde; beto sin avance → rojo
        self.client.force_login(self.delegado)
        resp = self.client.get(reverse("gestion:rezagados"))
        nombres = [r["funcionario"].nombre for r in resp.context["filas"]]
        self.assertEqual(nombres, ["Func beto_tab"])
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("gestion:rezagados")).status_code, 403)

    # --- Dashboard según rol --------------------------------------------------------------------
    def test_dashboard_por_rol(self, *_):
        self.gestion(self.ana, 1, estado="RECHAZADA", titulo="Para corregir")
        self.gestion(self.beto, 1, estado="PENDIENTE")
        self.client.force_login(self.ana)
        resp = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(resp, "Mi semáforo")
        self.assertContains(resp, "Para corregir 0")
        self.assertNotContains(resp, "Evidencias por validar")
        self.client.force_login(self.verif)
        resp = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(resp, "Evidencias por validar")
        self.assertEqual(resp.context["pendientes_validar"], 1)
        self.client.force_login(self.coord)
        resp = self.client.get(reverse("gestion:dashboard"))
        self.assertContains(resp, "Todas las delegaciones")
        self.assertEqual({f["delegacion"] for f in resp.context["por_delegacion"]}, {self.centro, self.rural})

    # --- Filtros con ámbito (RF-032, CA-07) ------------------------------------------------------
    def test_lista_de_gestiones_filtra_y_respeta_ambito(self, *_):
        self.gestion(self.ana, 2, titulo="Centro")
        self.gestion(self.rita, 2, titulo="Rural")
        self.client.force_login(self.delegado)
        resp = self.client.get(reverse("gestion:gestiones_lista"), {"delegacion": self.rural.pk})
        self.assertEqual(resp.context["total"], 0)
        resp = self.client.get(reverse("gestion:gestiones_lista"), {"funcionario": self.ana.perfil_sgr.pk, "estado": "APROBADA"})
        self.assertEqual(resp.context["total"], 2)
        self.assertContains(resp, "volver=")


MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class CA01FlujoCompletoTests(TestCase):
    """CA-01: registro con foto → verificador aprueba → sube una vez en ficha, semáforo y resumen."""

    def test_flujo_completo(self):
        centro = Delegacion.objects.create(nombre="Centro CA01")
        cargo = Cargo.objects.create(nombre="Cargo CA01", prefijo="CAU")
        ind = Indicador.objects.create(nombre="Ítem CA01", cargo=cargo, ponderador=100, meta_trimestral=4, unidad_medida="u")
        func = usuario("func_ca01", "FUNCIONARIO", centro, cargo)
        verif = usuario("verif_ca01", "VERIFICADOR", centro)
        admin = User.objects.create_superuser("adm_ca01", password="x-Clave-123")
        hoy = timezone.localdate()
        from gestion.periodos import rango_trimestre

        desde, hasta = rango_trimestre(hoy)
        crear_periodo(PeriodoMedicion(nombre="CA01", fecha_inicio=desde, fecha_termino=hasta), admin)
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), "blue").save(buf, format="JPEG")
        self.client.force_login(func)
        with patch.object(Gestion, "periodo_semanal_abierto", return_value=True):
            self.client.post(reverse("gestion:registrar_gestion"), {
                "tipo": "actividad", "accion": "realizacion", "fecha": hoy.isoformat(), "indicador": ind.pk,
                "titulo": "Atención CA01", "usuario_nombre": "Vecino", "usuario_telefono": "+56 9 1234 5678",
                "foto_evidencia": SimpleUploadedFile("f.jpg", buf.getvalue(), content_type="image/jpeg"),
            })
        g = Gestion.objects.get()
        self.assertTrue(g.foto_evidencia)

        def avances():
            ficha = self.client.get(reverse("gestion:ficha")).context["resultado"]["filas"][0]["avance"]
            semaforo = self.client.get(reverse("gestion:semaforo")).context["resultados"][0]["filas"][0]["avance"]
            resumen = self.client.get(reverse("gestion:resumen")).context["resumen"]["filas"][0]["filas"][0]["avance"]
            return ficha, semaforo, resumen

        self.client.force_login(verif)
        self.assertEqual(avances(), (0, 0, 0))
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version})
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version + 1})
        self.assertEqual(avances(), (1, 1, 1))
