import io
import tempfile
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from gestion.models import (
    Cargo, Delegacion, Funcionario, Gestion, Indicador, PerfilUsuario, PeriodoMedicion, RegistroAuditoria,
)
from gestion.services import calculos
from gestion.services.periodos import crear_periodo

User = get_user_model()
MEDIA = tempfile.mkdtemp()


def foto(nombre="mi foto personal.png", tipo="image/png"):
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buf, format="GIF" if tipo == "image/gif" else "PNG")
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type=tipo)


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password="x-Clave-123")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


@override_settings(MEDIA_ROOT=MEDIA)
@patch.object(Gestion, "periodo_semanal_abierto", return_value=True)
class ValidacionTests(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro val")
        self.rural = Delegacion.objects.create(nombre="Rural val")
        self.cargo = Cargo.objects.create(nombre="Planificación val", prefijo="PYG")
        self.ind = Indicador.objects.create(
            nombre="Solución", cargo=self.cargo, ponderador=100, meta_trimestral=8, unidad_medida="casos",
        )
        self.func = usuario("func_centro", "FUNCIONARIO", self.centro, self.cargo)
        self.func_rural = usuario("func_rural", "FUNCIONARIO", self.rural, self.cargo)
        self.verif = usuario("verif_centro", "VERIFICADOR", self.centro)
        self.delegado_rural = usuario("deleg_rural", "DELEGADO", self.rural, self.cargo)
        self.consulta = usuario("consulta_centro", "CONSULTA", self.centro)
        self.admin = User.objects.create_superuser("adm_val", password="x-Clave-123")
        self.periodo = crear_periodo(
            PeriodoMedicion(nombre="T4 val", fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31)),
            self.admin,
        )

    def registrar(self, user, **extra):
        self.client.force_login(user)
        datos = {
            "tipo": "actividad", "accion": "realizacion", "fecha": "2026-08-07", "indicador": self.ind.pk,
            "titulo": "Solución de problema", "usuario_nombre": "Vecina", "usuario_telefono": "+56911112222",
        }
        datos.update(extra)
        return self.client.post(reverse("gestion:registrar_gestion"), datos)

    # --- Código de evidencia ------------------------------------------------------
    def test_codigo_con_prefijo_mes_dia_y_correlativo_unico(self, _):
        self.registrar(self.func)
        self.registrar(self.func, fecha="2026-11-18")
        codigos = list(Gestion.objects.order_by("pk").values_list("codigo_evidencia", flat=True))
        self.assertEqual(codigos, ["PYG0807-0001", "PYG1118-0002"])

    def test_codigo_es_inmutable_y_sin_prefijo_usa_ges(self, _):
        otro = Cargo.objects.create(nombre="Sin prefijo")
        f = Funcionario.objects.create(usuario=User.objects.create_user("sp"), nombre="SP", cargo=otro, delegacion=self.centro)
        g = Gestion.objects.create(funcionario=f, fecha=date(2026, 11, 2), titulo="x", creado_por=self.func)
        self.assertEqual(g.codigo_evidencia, "GES1102-0001")
        g.titulo = "cambiado"
        g.fecha = date(2026, 11, 3)
        g.save()
        g.refresh_from_db()
        self.assertEqual(g.codigo_evidencia, "GES1102-0001")

    def test_foto_se_guarda_con_nombre_seguro_y_valida_tipo(self, _):
        self.registrar(self.func, fecha="2026-11-18", foto_evidencia=foto())
        g = Gestion.objects.get()
        self.assertIn(g.codigo_evidencia, g.foto_evidencia.name)
        self.assertNotIn("personal", g.foto_evidencia.name)
        resp = self.registrar(self.func, fecha="2026-11-19", foto_evidencia=foto("x.gif", "image/gif"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Gestion.objects.count(), 1)

    # --- Validación y avance (CA-01, CA-02) -------------------------------------------
    def test_solo_aprobada_suma_y_rechazada_conserva_observacion_hasta_corregir(self, _):
        self.registrar(self.func, fecha="2026-11-18", foto_evidencia=foto())
        g = Gestion.objects.get()
        funcionario = self.func.perfil_sgr
        avance = lambda: calculos.filas_funcionario(funcionario, self.periodo)[0]["avance"]
        self.assertEqual(g.estado_validacion, Gestion.EstadoValidacion.PENDIENTE)
        self.assertEqual(avance(), 0)

        self.client.force_login(self.verif)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "rechazar", "version": g.version})
        g.refresh_from_db()
        self.assertEqual(g.estado_validacion, Gestion.EstadoValidacion.PENDIENTE, "rechazo sin observación")
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]),
                         {"accion": "rechazar", "observacion": "La foto no muestra el lugar", "version": g.version})
        g.refresh_from_db()
        self.assertEqual(g.estado_validacion, Gestion.EstadoValidacion.RECHAZADA)
        self.assertEqual(avance(), 0)

        self.client.force_login(self.func)
        resp = self.client.get(reverse("gestion:gestion_detalle", args=[g.pk]))
        self.assertContains(resp, "La foto no muestra el lugar")
        self.client.post(reverse("gestion:gestion_corregir", args=[g.pk]), {
            "tipo": "actividad", "accion": "realizacion", "fecha": "2026-11-18", "indicador": self.ind.pk,
            "titulo": "Solución corregida", "usuario_nombre": "Vecina", "usuario_telefono": "+56911112222",
            "version": g.version,
        })
        g.refresh_from_db()
        self.assertEqual(g.titulo, "Solución corregida")
        self.assertEqual(g.estado_validacion, Gestion.EstadoValidacion.PENDIENTE)
        self.assertEqual(g.observacion_validacion, "La foto no muestra el lugar")
        self.assertEqual(avance(), 0)

        self.client.force_login(self.verif)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version})
        g.refresh_from_db()
        self.assertTrue(g.aprobada)
        self.assertEqual(avance(), 1)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version})
        self.assertEqual(avance(), 1, "aprobar dos veces no suma dos veces")
        self.assertEqual(RegistroAuditoria.objects.filter(entidad="gestion", accion="validar").count(), 2)

    def test_aprobada_es_inmutable(self, _):
        self.registrar(self.func, fecha="2026-11-18")
        g = Gestion.objects.get()
        self.client.force_login(self.verif)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version})
        g.refresh_from_db()
        g.titulo = "otro"
        with self.assertRaises(ValidationError):
            g.save()
        with self.assertRaises(ValidationError):
            g.delete()
        self.client.force_login(self.func)
        self.assertEqual(self.client.get(reverse("gestion:gestion_corregir", args=[g.pk])).status_code, 403)

    # --- Concurrencia (CA-08) -----------------------------------------------------------
    def test_edicion_concurrente_avisa_y_no_sobrescribe(self, _):
        self.registrar(self.func, fecha="2026-11-18")
        g = Gestion.objects.get()
        version_vieja = g.version
        datos = {
            "tipo": "actividad", "accion": "realizacion", "fecha": "2026-11-18", "indicador": self.ind.pk,
            "usuario_nombre": "Vecina", "usuario_telefono": "+56911112222", "version": version_vieja,
        }
        self.client.force_login(self.func)
        self.client.post(reverse("gestion:gestion_corregir", args=[g.pk]), {**datos, "titulo": "Primera pestaña"})
        resp = self.client.post(reverse("gestion:gestion_corregir", args=[g.pk]), {**datos, "titulo": "Segunda pestaña"})
        self.assertContains(resp, "Otra persona modificó esta gestión")
        g.refresh_from_db()
        self.assertEqual(g.titulo, "Primera pestaña")

        self.client.force_login(self.verif)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": version_vieja})
        g.refresh_from_db()
        self.assertEqual(g.estado_validacion, Gestion.EstadoValidacion.PENDIENTE)

    # --- Ámbito y permisos (CA-07) ----------------------------------------------------------
    def test_bandeja_respeta_delegacion_y_no_permite_validar_otra(self, _):
        self.registrar(self.func, fecha="2026-11-18")
        self.registrar(self.func_rural, fecha="2026-11-18", titulo="Rural")
        g_rural = Gestion.objects.get(titulo="Rural")
        self.client.force_login(self.verif)
        resp = self.client.get(reverse("gestion:bandeja_validacion"))
        self.assertContains(resp, "Solución de problema")
        self.assertNotContains(resp, "Rural</")
        resp = self.client.post(reverse("gestion:validar_gestion", args=[g_rural.pk]), {"accion": "aprobar"})
        self.assertEqual(resp.status_code, 403)
        g_rural.refresh_from_db()
        self.assertFalse(g_rural.aprobada)
        self.assertEqual(self.client.get(reverse("gestion:gestion_detalle", args=[g_rural.pk])).status_code, 404)

    def test_nadie_valida_su_propia_gestion(self, _):
        self.registrar(self.delegado_rural, fecha="2026-11-18")
        g = Gestion.objects.get()
        self.client.force_login(self.delegado_rural)
        resp = self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar"})
        self.assertEqual(resp.status_code, 403)

    def test_consulta_y_funcionario_no_acceden_a_la_bandeja(self, _):
        for user in (self.consulta, self.func):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("gestion:bandeja_validacion")).status_code, 403)

    def test_busqueda_por_codigo_respeta_permisos(self, _):
        self.registrar(self.func_rural, fecha="2026-11-18")
        g = Gestion.objects.get()
        self.client.force_login(self.verif)
        resp = self.client.get(reverse("gestion:buscar_gestion"), {"codigo": g.codigo_evidencia.lower()})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No se encontró")
        self.client.force_login(self.delegado_rural)
        resp = self.client.get(reverse("gestion:buscar_gestion"), {"codigo": g.codigo_evidencia})
        self.assertRedirects(resp, reverse("gestion:gestion_detalle", args=[g.pk]))

    def test_no_se_valida_en_periodo_cerrado(self, _):
        self.registrar(self.func, fecha="2026-11-18")
        g = Gestion.objects.get()
        PeriodoMedicion.objects.filter(pk=self.periodo.pk).update(estado="CERRADO")
        self.client.force_login(self.verif)
        self.client.post(reverse("gestion:validar_gestion", args=[g.pk]), {"accion": "aprobar", "version": g.version})
        g.refresh_from_db()
        self.assertFalse(g.aprobada)
