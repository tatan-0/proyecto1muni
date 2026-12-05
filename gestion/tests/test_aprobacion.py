import io
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from gestion.models import Cargo, Evidencia, Indicador, Tarea
from gestion.periodos import rango_trimestre
from gestion.views.tareas import tareas_visibles

User = get_user_model()
MEDIA = tempfile.mkdtemp()
CLAVE = "x12345678"


def usuario(nombre, grupo):
    u = User.objects.create_user(nombre, password=CLAVE)
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    return u


def foto():
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buf, format="PNG")
    return SimpleUploadedFile("p.png", buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA)
class AprobacionTests(TestCase):
    def setUp(self):
        self.coord = usuario("coord", "COORDINADOR")
        self.deleg = usuario("deleg", "DELEGADO")
        self.prof = usuario("prof", "PROFESIONAL")
        self.tarea = Tarea.objects.create(
            titulo="T", descripcion="d", fecha_limite="2026-12-31",
            creada_por=self.coord, profesional=self.prof, delegado=self.deleg,
            estado="en_revision",
        )

    def test_funcionario_ve_asignadas_y_creadas_por_el_mismo_usuario(self):
        creada_por_funcionario = Tarea.objects.create(
            titulo="Creada por funcionario", descripcion="d", fecha_limite="2026-12-31",
            creada_por=self.prof, profesional=self.prof, delegado=self.deleg,
        )
        otra = Tarea.objects.create(
            titulo="Otra", descripcion="d", fecha_limite="2026-12-31",
            creada_por=self.coord, profesional=usuario("otro_prof", "PROFESIONAL"),
            delegado=self.deleg,
        )

        visibles = tareas_visibles(self.prof)

        self.assertIn(self.tarea, visibles)
        self.assertIn(creada_por_funcionario, visibles)
        self.assertNotIn(otra, visibles)

    def test_coordinador_ve_todas_las_tareas(self):
        otra = Tarea.objects.create(
            titulo="Otra", descripcion="d", fecha_limite="2026-12-31",
            creada_por=self.prof, profesional=self.prof, delegado=self.deleg,
        )

        visibles = tareas_visibles(self.coord)

        self.assertIn(self.tarea, visibles)
        self.assertIn(otra, visibles)

    def test_funcionario_puede_abrir_el_formulario_de_creacion(self):
        self.client.login(username="prof", password=CLAVE)

        response = self.client.get(reverse("gestion:crear_tarea"))

        self.assertEqual(response.status_code, 200)

    def test_coordinador_no_puede_abrir_el_formulario_de_creacion(self):
        self.client.login(username="coord", password=CLAVE)

        response = self.client.get(reverse("gestion:crear_tarea"))

        self.assertEqual(response.status_code, 403)

    def test_funcionario_ve_boton_nueva_tarea_sin_panel_cumplimiento(self):
        self.client.login(username="prof", password=CLAVE)

        response = self.client.get(reverse("gestion:mis_tareas"))

        self.assertContains(response, "+ Nueva tarea")
        self.assertNotContains(response, "Panel de cumplimiento")

    def test_administrador_no_puede_abrir_el_formulario_de_creacion(self):
        usuario("adm", "ADMINISTRADOR")
        self.client.login(username="adm", password=CLAVE)

        response = self.client.get(reverse("gestion:crear_tarea"))

        self.assertEqual(response.status_code, 403)

    def test_administrador_ve_todas_las_tareas(self):
        adm = usuario("adm", "ADMINISTRADOR")

        self.assertIn(self.tarea, tareas_visibles(adm))

    def test_funcionario_recibe_403_en_panel_cumplimiento(self):
        self.client.login(username="prof", password=CLAVE)

        response = self.client.get(reverse("gestion:panel_cumplimiento"))

        self.assertEqual(response.status_code, 403)

    def test_coordinador_ve_panel_y_no_ve_boton_nueva_tarea(self):
        self.client.login(username="coord", password=CLAVE)

        response = self.client.get(reverse("gestion:mis_tareas"))

        self.assertContains(response, "Panel de cumplimiento")
        self.assertNotContains(response, "+ Nueva tarea")

    def test_mas_antecedentes_exige_observacion(self):
        self.client.login(username="deleg", password=CLAVE)
        self.client.post(reverse("gestion:revisar_tarea", args=[self.tarea.pk]),
                         {"accion": "antecedentes", "observaciones": ""})
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "en_revision")

    def test_mas_antecedentes_vuelve_al_profesional(self):
        self.client.login(username="deleg", password=CLAVE)
        self.client.post(reverse("gestion:revisar_tarea", args=[self.tarea.pk]),
                         {"accion": "antecedentes", "observaciones": "Falta foto del frente"})
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "mas_antecedentes")
        self.assertFalse(self.tarea.cumplida)

        self.client.login(username="prof", password=CLAVE)
        self.client.post(reverse("gestion:subir_evidencia", args=[self.tarea.pk]),
                         {"imagen": foto(), "descripcion": "frente"})
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "en_revision")

    def test_tarea_aprobada_es_inmutable(self):
        self.client.login(username="deleg", password=CLAVE)
        self.client.post(reverse("gestion:revisar_tarea", args=[self.tarea.pk]), {"accion": "aprobar"})
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "aprobada")
        self.tarea.titulo = "Cambiado"
        with self.assertRaises(ValidationError):
            self.tarea.save()
        with self.assertRaises(ValidationError):
            self.tarea.delete()
        with self.assertRaises(ValidationError):
            Evidencia.objects.create(tarea=self.tarea, imagen=foto(), subida_por=self.prof)

    def test_puntaje_solo_cuenta_aprobadas(self):
        cargo = Cargo.objects.create(nombre="Cargo de prueba")
        ind = Indicador.objects.create(
            nombre="Ind", cargo=cargo, ponderador=100, meta_trimestral=12, unidad_medida="acciones",
        )
        for estado in ("aprobada", "en_revision", "rechazada", "mas_antecedentes"):
            Tarea.objects.create(
                titulo=estado, descripcion="d", fecha_limite="2026-12-31",
                creada_por=self.coord, profesional=self.prof, delegado=self.deleg,
                estado=estado, indicador=ind,
                cumplida=(estado == "aprobada"),
                validada_en=timezone.now() if estado == "aprobada" else None,
            )
        desde, hasta = rango_trimestre(timezone.localdate())
        self.assertEqual(ind.aprobadas(desde, hasta), 1)