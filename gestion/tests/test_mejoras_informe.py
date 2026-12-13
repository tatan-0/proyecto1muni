"""Mejoras del informe final (D-073 a D-079): sesión, evidencia PDF, accesos denegados, accesibilidad,
impresión, respaldo e integración continua. Datos ficticios."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
CLAVE = "x-Clave-mejoras-123"


class SesionTests(TestCase):
    """CP-INF-001: la sesión se cierra por inactividad y al cerrar el navegador."""

    def test_parametros_de_sesion(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 30 * 60)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)

    def test_sin_actividad_vuelve_al_login(self):
        User.objects.create_user("sesion_user", password=CLAVE)
        self.client.login(username="sesion_user", password=CLAVE)
        self.assertEqual(self.client.get(reverse("gestion:mis_tareas")).status_code, 200)
        sesion = self.client.session
        sesion.set_expiry(-1)  # equivale a superar los 30 minutos sin actividad
        sesion.save()
        r = self.client.get(reverse("gestion:mis_tareas"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("gestion:login"), r.url)

    def test_cookie_de_sesion_no_persistente(self):
        User.objects.create_user("sesion_user2", password=CLAVE)
        r = self.client.post(reverse("gestion:login"), {"username": "sesion_user2", "password": CLAVE})
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual(cookie["expires"], "")  # cookie de navegador: se borra al cerrarlo
        self.assertTrue(cookie["httponly"])


# --- CP-INF-002: evidencia en foto o PDF, comprobada por su firma -----------------------
import io
import tempfile

from django import forms as dj_forms
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from gestion.validators import tipo_por_firma, validar_evidencia, validar_foto

MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
    return buf.getvalue()


class EvidenciaPorFirmaTests(TestCase):
    def archivo(self, contenido, nombre, tipo):
        return SimpleUploadedFile(nombre, contenido, content_type=tipo)

    def test_detecta_el_tipo_real(self):
        self.assertEqual(tipo_por_firma(io.BytesIO(png())), "png")
        self.assertEqual(tipo_por_firma(io.BytesIO(PDF)), "pdf")
        self.assertIsNone(tipo_por_firma(io.BytesIO(b"MZ\x90\x00 ejecutable")))

    def test_pdf_aceptado_y_renombrado(self):
        archivo = validar_evidencia(self.archivo(PDF, "acta.pdf", "application/pdf"))
        self.assertEqual(archivo.name, "evidencia.pdf")

    def test_archivo_disfrazado_se_rechaza(self):
        for nombre, contenido, tipo in (
            ("virus.jpg", b"MZ\x90\x00 no es una foto", "image/jpeg"),
            ("falso.pdf", b"<html>no es pdf</html>", "application/pdf"),
            ("roto.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "image/png"),
        ):
            with self.subTest(nombre=nombre):
                with self.assertRaises(dj_forms.ValidationError):
                    validar_evidencia(self.archivo(contenido, nombre, tipo))

    def test_extension_sigue_al_contenido(self):
        archivo = validar_evidencia(self.archivo(png(), "foto.pdf", "application/pdf"))
        self.assertEqual(archivo.name, "evidencia.png")

    def test_tamano_maximo(self):
        grande = PDF + b"0" * (5 * 1024 * 1024)
        with self.assertRaises(dj_forms.ValidationError):
            validar_evidencia(self.archivo(grande, "g.pdf", "application/pdf"))

    def test_validar_foto_no_acepta_pdf(self):
        with self.assertRaises(dj_forms.ValidationError):
            validar_foto(self.archivo(PDF, "a.pdf", "application/pdf"))


@override_settings(MEDIA_ROOT=MEDIA)
class EvidenciaPdfEnTareaTests(TestCase):
    def test_funcionario_sube_pdf_y_el_revisor_lo_abre(self):
        from django.utils import timezone

        from gestion.models import Delegacion, PerfilUsuario, Tarea

        sector = Delegacion.objects.create(nombre="Sector PDF")
        func = User.objects.create_user("func_pdf", password=CLAVE)
        func.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        PerfilUsuario.objects.create(usuario=func, sector=sector)
        delegado = User.objects.create_user("deleg_pdf", password=CLAVE)
        delegado.groups.add(Group.objects.get_or_create(name="DELEGADO")[0])
        tarea = Tarea.objects.create(
            titulo="Tarea PDF", descripcion="d", fecha_limite=timezone.localdate(), creada_por=func,
            profesional=func, delegado=delegado, sector=sector,
        )
        self.client.login(username="func_pdf", password=CLAVE)
        r = self.client.post(reverse("gestion:subir_evidencia", args=[tarea.pk]), {
            "imagen": SimpleUploadedFile("acta.pdf", PDF, content_type="application/pdf"),
        })
        self.assertEqual(r.status_code, 302)
        evidencia = tarea.evidencias.get()
        self.assertTrue(evidencia.imagen.name.endswith(".pdf"))
        self.assertNotIn("acta", evidencia.imagen.name)
        self.client.login(username="deleg_pdf", password=CLAVE)
        self.assertContains(self.client.get(reverse("gestion:revisar_tarea", args=[tarea.pk])), "Abrir PDF de evidencia")


# --- CP-INF-003: accesos denegados en la auditoría --------------------------------------
class AccesoDenegadoAuditadoTests(TestCase):
    def setUp(self):
        self.func = User.objects.create_user("func_403", password=CLAVE)
        self.func.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        self.coord = User.objects.create_user("coord_403", password=CLAVE)
        self.coord.groups.add(Group.objects.get_or_create(name="COORDINADOR")[0])

    def test_403_queda_registrado_sin_query_string(self):
        from gestion.models import RegistroAuditoria

        self.client.login(username="func_403", password=CLAVE)
        r = self.client.get(reverse("gestion:panel_cumplimiento") + "?telefono=+56912345678")
        self.assertEqual(r.status_code, 403)
        registro = RegistroAuditoria.objects.get(accion="acceso_denegado")
        self.assertEqual(registro.usuario, self.func)
        self.assertEqual(registro.entidad_id, "panel_cumplimiento")
        self.assertIn("GET /", registro.detalle)
        self.assertNotIn("56912345678", registro.detalle)

    def test_respuesta_permitida_no_se_registra(self):
        from gestion.models import RegistroAuditoria

        self.client.login(username="coord_403", password=CLAVE)
        self.assertEqual(self.client.get(reverse("gestion:panel_cumplimiento")).status_code, 200)
        self.assertFalse(RegistroAuditoria.objects.filter(accion="acceso_denegado").exists())

    def test_se_filtra_en_la_pantalla_de_auditoria(self):
        self.client.login(username="func_403", password=CLAVE)
        self.client.get(reverse("gestion:panel_cumplimiento"))
        self.client.logout()
        self.client.login(username="coord_403", password=CLAVE)
        r = self.client.get(reverse("gestion:auditoria"), {"accion": "acceso_denegado"})
        self.assertContains(r, "panel_cumplimiento")


class AccesibilidadTests(TestCase):
    """CP-INF-004: botones de letra grande y alto contraste; por defecto nada cambia."""

    def test_botones_en_la_barra_superior(self):
        User.objects.create_user("acc_user", password=CLAVE)
        self.client.login(username="acc_user", password=CLAVE)
        r = self.client.get(reverse("gestion:mis_tareas"))
        self.assertContains(r, 'aria-label="Accesibilidad"')
        self.assertContains(r, 'data-sgr-acc="sgr-letra-grande"')
        self.assertContains(r, 'data-sgr-acc="sgr-alto-contraste"')

    def test_por_defecto_html_sin_clases_de_accesibilidad(self):
        html = self.client.get(reverse("gestion:login")).content.decode()
        self.assertNotIn('class="sgr-letra-grande', html)
        self.assertIn('localStorage.getItem(c)==="1"', html)

    def test_estilos_solo_bajo_las_clases(self):
        from pathlib import Path

        css = (Path(settings.BASE_DIR) / "gestion/static/gestion/css/sgr-pro.css").read_text(encoding="utf-8")
        bloque = css.split("Accesibilidad (D-076)")[1].split("Impresión (D-077)")[0]
        for linea in bloque.splitlines():
            if "{" in linea and not linea.strip().startswith((".sgr-accesibilidad", "@media")):
                self.assertIn("html.sgr-", linea)


class ImprimirTests(TestCase):
    """CP-INF-005: botón Imprimir en resumen, tubo y ficha; la impresión oculta menú y botones."""

    def setUp(self):
        self.coord = User.objects.create_user("coord_imp", password=CLAVE)
        self.coord.groups.add(Group.objects.get_or_create(name="COORDINADOR")[0])
        self.client.login(username="coord_imp", password=CLAVE)

    def test_boton_en_resumen_y_tubo(self):
        for nombre in ("gestion:resumen", "gestion:tubo"):
            with self.subTest(nombre):
                self.assertContains(self.client.get(reverse(nombre)), "data-sgr-imprimir")

    def test_boton_en_ficha(self):
        from pathlib import Path

        html = (Path(settings.BASE_DIR) / "gestion/templates/gestion/ficha_funcionario.html").read_text(encoding="utf-8")
        self.assertIn("data-sgr-imprimir", html)

    def test_css_de_impresion(self):
        from pathlib import Path

        css = (Path(settings.BASE_DIR) / "gestion/static/gestion/css/sgr-pro.css").read_text(encoding="utf-8")
        impresion = css.split("@media print")[-1]
        for selector in (".sgr-header", "nav", ".btn", "footer"):
            self.assertIn(selector, impresion)


class RespaldoTests(TestCase):
    """CP-INF-006: `manage.py respaldo` genera un ZIP con datos y archivos, y conserva los últimos N."""

    def setUp(self):
        import tempfile
        from pathlib import Path

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.destino = Path(self._tmp.name) / "respaldos"
        self.media = Path(self._tmp.name) / "media"
        (self.media / "evidencias").mkdir(parents=True)
        (self.media / "evidencias" / "foto-ficticia.jpg").write_bytes(b"\xff\xd8\xff demo")
        User.objects.create_user("persona_respaldo", password=CLAVE)

    def _respaldar(self, **extra):
        from io import StringIO

        from django.core.management import call_command

        salida = StringIO()
        with self.settings(MEDIA_ROOT=self.media):
            call_command("respaldo", destino=str(self.destino), stdout=salida, **extra)
        return salida.getvalue()

    def test_zip_con_datos_archivos_e_instrucciones(self):
        import json
        import zipfile

        salida = self._respaldar()
        zips = sorted(self.destino.glob("sgr-respaldo-*.zip"))
        self.assertEqual(len(zips), 1)
        self.assertIn(zips[0].name, salida)
        with zipfile.ZipFile(zips[0]) as z:
            nombres = z.namelist()
            self.assertIn("datos.json", nombres)
            self.assertIn("LEEME.txt", nombres)
            self.assertIn("media/evidencias/foto-ficticia.jpg", nombres)
            datos = json.loads(z.read("datos.json"))
            self.assertIn("persona_respaldo", [d["fields"].get("username") for d in datos])
            self.assertNotIn("sessions.session", {d["model"] for d in datos})
            self.assertIn("loaddata", z.read("LEEME.txt").decode("utf-8"))

    def test_conserva_solo_los_ultimos(self):
        import os
        import time

        self.destino.mkdir(parents=True)
        for i in range(4):
            viejo = self.destino / f"sgr-respaldo-2026010{i + 1}-000000.zip"
            viejo.write_bytes(b"PK")
            os.utime(viejo, (time.time() - 86400 * (10 - i),) * 2)
        (self.destino / "otro-archivo.zip").write_bytes(b"PK")  # no es un respaldo: no se toca
        self._respaldar(conservar=3)
        quedan = sorted(p.name for p in self.destino.glob("sgr-respaldo-*.zip"))
        self.assertEqual(len(quedan), 3)
        self.assertNotIn("sgr-respaldo-20260101-000000.zip", quedan)
        self.assertNotIn("sgr-respaldo-20260102-000000.zip", quedan)
        self.assertTrue((self.destino / "otro-archivo.zip").exists())

    def test_sin_archivos_cuando_estan_en_s3(self):
        import zipfile

        s3 = {**settings.STORAGES, "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}}
        with self.settings(STORAGES=s3):
            self._respaldar()
        with zipfile.ZipFile(next(self.destino.glob("sgr-respaldo-*.zip"))) as z:
            self.assertFalse([n for n in z.namelist() if n.startswith("media/")])
            self.assertIn("no se incluyen", z.read("LEEME.txt").decode("utf-8"))
