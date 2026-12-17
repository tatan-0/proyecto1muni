"""Evidencias con imágenes, PDF y TXT en tareas y en el tubo de trabajo (D-086).

Solo datos ficticios.
"""
import io
import tempfile
from datetime import timedelta

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from gestion.validators import es_txt, validar_evidencia

MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), "white").save(buf, format="PNG")
    return buf.getvalue()


def archivo(nombre, contenido, tipo="application/octet-stream"):
    return SimpleUploadedFile(nombre, contenido, content_type=tipo)


def txt(contenido="Carta ficticia del vecino: poste caído en calle Inventada 123.\n", codificacion="utf-8"):
    return archivo("carta.txt", contenido.encode(codificacion), "text/plain")


class ValidadorTxtTests(SimpleTestCase):
    """Parte 1: el validador acepta TXT solo cuando se pide (tareas y tubo)."""

    def test_txt_utf8_se_acepta(self):
        resultado = validar_evidencia(txt("Árbol caído en pasaje Ñandú ficticio.\n"), permitir_txt=True)
        self.assertEqual(resultado.name, "evidencia.txt")
        resultado.seek(0)
        self.assertEqual(resultado.read().decode("utf-8"), "Árbol caído en pasaje Ñandú ficticio.\n")

    def test_txt_utf8_con_bom_se_guarda_sin_bom(self):
        resultado = validar_evidencia(
            archivo("nota.txt", "﻿Hola vecino ficticio".encode("utf-8"), "text/plain"), permitir_txt=True,
        )
        resultado.seek(0)
        self.assertEqual(resultado.read(), "Hola vecino ficticio".encode("utf-8"))

    def test_txt_cp1252_se_convierte_a_utf8(self):
        texto = "Señora ficticia pide reparar la vereda; teléfono no informado.\r\n"
        resultado = validar_evidencia(txt(texto, "cp1252"), permitir_txt=True)
        resultado.seek(0)
        self.assertEqual(resultado.read().decode("utf-8"), texto)
        self.assertEqual(resultado.name, "evidencia.txt")

    def test_txt_con_bytes_nulos_se_rechaza(self):
        for nombre, contenido in (
            ("programa.txt", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff"),
            ("texto_con_nulo.txt", b"hola\x00mundo"),
            ("control.txt", b"texto con \x07 campana"),
        ):
            with self.subTest(nombre=nombre), self.assertRaises(forms.ValidationError):
                validar_evidencia(archivo(nombre, contenido, "text/plain"), permitir_txt=True)

    def test_png_renombrado_a_txt_se_trata_como_png(self):
        # La firma manda (D-074): un PNG con nombre .txt se guarda como PNG, no como texto.
        resultado = validar_evidencia(archivo("foto.txt", png_bytes(), "text/plain"), permitir_txt=True)
        self.assertEqual(resultado.name, "evidencia.png")

    def test_txt_mayor_a_1mb_se_rechaza(self):
        grande = archivo("largo.txt", b"a" * (1024 * 1024 + 1), "text/plain")
        with self.assertRaisesMessage(forms.ValidationError, "1 MB"):
            validar_evidencia(grande, permitir_txt=True)

    def test_txt_ilegible_se_rechaza_con_mensaje(self):
        # 0x81 no existe en UTF-8 ni en cp1252.
        with self.assertRaisesMessage(forms.ValidationError, "Guárdalo como UTF-8"):
            validar_evidencia(archivo("raro.txt", b"texto \x81 raro", "text/plain"), permitir_txt=True)

    def test_gestion_sigue_rechazando_txt(self):
        # Sin permitir_txt (evidencia de gestiones y ajustes) todo sigue igual que antes.
        with self.assertRaisesMessage(forms.ValidationError, "JPG, PNG, WebP o PDF"):
            validar_evidencia(txt())

    def test_es_txt(self):
        self.assertTrue(es_txt("evidencias/2026/12/abc.TXT"))
        self.assertFalse(es_txt("evidencias/2026/12/abc.pdf"))
        self.assertFalse(es_txt(None))


@override_settings(MEDIA_ROOT=MEDIA)
class GestionFormSinTxtTests(TestCase):
    """La evidencia de gestiones (foto_evidencia) sigue rechazando TXT en el formulario real."""

    def test_formulario_de_gestion_rechaza_txt(self):
        from gestion.forms import GestionForm

        campo = GestionForm.base_fields["foto_evidencia"]
        self.assertNotIn("text/plain", campo.widget.attrs.get("accept", ""))


def usuario(nombre, grupo):
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    u = get_user_model().objects.create_user(nombre, password="x-Clave-Evidencias-1")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    return u


@override_settings(MEDIA_ROOT=MEDIA)
class EntregaTxtTests(TestCase):
    """Parte 2: el TXT se ve como texto, nunca se ejecuta."""

    def test_txt_con_script_se_entrega_como_texto_plano_aislado(self):
        from django.urls import reverse

        from gestion.models import Evidencia, Tarea

        prof = usuario("prof_txt", "PROFESIONAL")
        tarea = Tarea.objects.create(
            titulo="Tarea ficticia", descripcion="d", fecha_limite="2026-12-31",
            creada_por=prof, profesional=prof, delegado=usuario("deleg_txt", "DELEGADO"),
        )
        limpio = validar_evidencia(txt("<script>alert(1)</script> ñandú"), permitir_txt=True)
        ev = Evidencia.objects.create(tarea=tarea, imagen=limpio, subida_por=prof)
        self.client.force_login(prof)

        r = self.client.get(reverse("gestion:archivo_evidencia", args=["tarea", ev.pk]))

        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["Content-Security-Policy"], "sandbox")
        self.assertTrue(r["Content-Disposition"].startswith("inline"))
        self.assertEqual(b"".join(r.streaming_content).decode("utf-8"), "<script>alert(1)</script> ñandú")

    def test_imagen_tambien_lleva_sandbox(self):
        from django.urls import reverse

        from gestion.models import Evidencia, Tarea

        prof = usuario("prof_img", "PROFESIONAL")
        tarea = Tarea.objects.create(
            titulo="Tarea ficticia", descripcion="d", fecha_limite="2026-12-31",
            creada_por=prof, profesional=prof, delegado=usuario("deleg_img", "DELEGADO"),
        )
        ev = Evidencia.objects.create(
            tarea=tarea, imagen=validar_evidencia(archivo("f.png", png_bytes(), "image/png")), subida_por=prof,
        )
        self.client.force_login(prof)
        r = self.client.get(reverse("gestion:archivo_evidencia", args=["tarea", ev.pk]))
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertEqual(r["Content-Security-Policy"], "sandbox")


@override_settings(MEDIA_ROOT=MEDIA)
class VariosArchivosTests(TestCase):
    """Parte 3: hasta 5 archivos por envío y 10 por registro; si uno falla, no se guarda ninguno."""

    def setUp(self):
        from gestion.models import Tarea

        self.prof = usuario("prof_varios", "PROFESIONAL")
        self.tarea = Tarea.objects.create(
            titulo="Tarea ficticia", descripcion="d", fecha_limite="2026-12-31",
            creada_por=self.prof, profesional=self.prof, delegado=usuario("deleg_varios", "DELEGADO"),
        )
        self.client.force_login(self.prof)

    def subir(self, archivos, descripcion="Frente ficticio"):
        from django.urls import reverse

        return self.client.post(
            reverse("gestion:subir_evidencia", args=[self.tarea.pk]), {"imagen": archivos, "descripcion": descripcion},
        )

    def test_sube_imagen_pdf_y_txt_en_un_envio(self):
        r = self.subir([archivo("a.png", png_bytes(), "image/png"), archivo("b.pdf", PDF, "application/pdf"), txt()])
        self.assertEqual(r.status_code, 302)
        nombres = sorted(n.rsplit(".", 1)[1] for n in self.tarea.evidencias.values_list("imagen", flat=True))
        self.assertEqual(nombres, ["pdf", "png", "txt"])
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "en_revision")

    def test_un_archivo_malo_rechaza_todo_el_envio(self):
        r = self.subir([archivo("a.png", png_bytes(), "image/png"), archivo("b.pdf", PDF, "application/pdf"),
                        archivo("virus.txt", b"MZ\x00\x00binario", "text/plain")])
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "El archivo 3")
        self.assertFalse(self.tarea.evidencias.exists())
        self.tarea.refresh_from_db()
        self.assertNotEqual(self.tarea.estado, "en_revision")

    def test_mas_de_5_por_envio_se_rechaza(self):
        r = self.subir([txt() for _ in range(6)])
        self.assertContains(r, "hasta 5 archivos por envío")
        self.assertFalse(self.tarea.evidencias.exists())

    def test_maximo_10_por_registro(self):
        from gestion.models import Evidencia

        for _ in range(8):
            Evidencia.objects.create(
                tarea=self.tarea, imagen=validar_evidencia(txt(), permitir_txt=True), subida_por=self.prof,
            )
        r = self.subir([txt(), txt(), txt()])
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "hasta 10 archivos")
        self.assertEqual(self.tarea.evidencias.count(), 8)


from gestion.tests.test_actividades import ActividadesBase  # noqa: E402  (datos ficticios compartidos)


@override_settings(MEDIA_ROOT=MEDIA)
class AntecedentesTareaTests(ActividadesBase):
    """Parte 4: antecedentes adjuntos al crear una tarea de corto plazo."""

    def crear(self, archivos=None, **cambios):
        from django.urls import reverse

        self.client.force_login(self.func)
        datos = self.datos_tarea(**cambios)
        if archivos is not None:
            datos["antecedentes"] = archivos
        return self.client.post(reverse("gestion:crear_tarea"), datos)

    def test_crear_tarea_con_antecedentes_guarda_archivos(self):
        from gestion.models import Evidencia, Tarea

        r = self.crear([archivo("carta.png", png_bytes(), "image/png"), archivo("oficio.pdf", PDF, "application/pdf"),
                        txt()])
        tarea = Tarea.objects.get(profesional=self.func)
        self.assertRedirects(r, f"/tareas/{tarea.pk}/", fetch_redirect_response=False)
        evidencias = tarea.evidencias.all()
        self.assertEqual(evidencias.count(), 3)
        self.assertEqual({e.tipo for e in evidencias}, {Evidencia.Tipo.ANTECEDENTE})
        self.assertEqual(sorted(str(e.imagen.name).rsplit(".", 1)[1] for e in evidencias), ["pdf", "png", "txt"])
        self.assertEqual({e.subida_por_id for e in evidencias}, {self.func.pk})

    def test_crear_tarea_sin_antecedentes_sigue_funcionando(self):
        from gestion.models import Tarea

        r = self.crear()
        tarea = Tarea.objects.get(profesional=self.func)
        self.assertEqual(r.status_code, 302)
        self.assertFalse(tarea.evidencias.exists())

    def test_antecedente_no_cambia_estado_de_la_tarea(self):
        from gestion.models import Tarea

        self.crear([txt()])
        tarea = Tarea.objects.get(profesional=self.func)
        self.assertEqual(tarea.estado, Tarea.Estado.PENDIENTE)

    def test_antecedente_invalido_no_crea_la_tarea(self):
        from gestion.models import Evidencia, Tarea

        r = self.crear([archivo("a.png", png_bytes(), "image/png"), archivo("programa.txt", b"MZ\x00\x00", "text/plain")])
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "El archivo 2")
        self.assertFalse(Tarea.objects.filter(profesional=self.func).exists())
        self.assertFalse(Evidencia.objects.exists())

    def test_detalle_agrupa_por_tipo_y_usa_la_vista_protegida(self):
        from django.urls import reverse

        from gestion.models import Tarea

        self.crear([archivo("carta.png", png_bytes(), "image/png"), txt()])
        tarea = Tarea.objects.get(profesional=self.func)
        r = self.client.get(reverse("gestion:detalle_tarea", args=[tarea.pk]))
        self.assertContains(r, "Antecedentes")
        self.assertContains(r, "Ver texto")
        self.assertContains(r, "Ver imagen")
        self.assertNotContains(r, "/media/")

    def test_supera_plazo_avisa_que_los_adjuntos_no_se_traspasan(self):
        r = self.crear([txt()], fecha_limite=(self.hoy + timedelta(days=40)).isoformat())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Los archivos adjuntos no se traspasan")
