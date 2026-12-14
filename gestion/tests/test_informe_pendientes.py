"""Funciones del informe final que faltaban en la página (D-080 a D-082). Datos ficticios."""
import io
import tempfile
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from gestion.models import (
    Cargo, Compromiso, Delegacion, Evidencia, Funcionario, Gestion, Indicador, PerfilUsuario, PeriodoMedicion,
    Tarea,
)
from gestion.services import tubo
from gestion.services.gestiones import registrar
from gestion.services.periodos import crear_periodo

User = get_user_model()
CLAVE = "x-Clave-pendientes-123"
MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
    return buf.getvalue()


def usuario(nombre, grupo, delegacion=None, cargo=None):
    u = User.objects.create_user(nombre, password=CLAVE, email=f"{nombre}@ejemplo.invalid")
    u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


class Base(TestCase):
    def setUp(self):
        self.centro = Delegacion.objects.create(nombre="Centro pend")
        self.rural = Delegacion.objects.create(nombre="Rural pend")
        self.cargo = Cargo.objects.create(nombre="Territorial pend", prefijo="TPN")
        self.item = Indicador.objects.create(cargo=self.cargo, nombre="Ítem", ponderador=100, meta_trimestral=5,
                                             unidad_medida="u")
        hoy = timezone.localdate()
        self.admin = User.objects.create_superuser("adm_pend", password=CLAVE)
        crear_periodo(PeriodoMedicion(nombre="P pend", fecha_inicio=hoy - timedelta(days=20),
                                      fecha_termino=hoy + timedelta(days=60)), self.admin)
        self.rita = usuario("rita_pend", "FUNCIONARIO", self.rural, self.cargo)
        self.delegado_rural = usuario("deleg_rural_pend", "DELEGADO", self.rural)
        self.delegado_centro = usuario("deleg_centro_pend", "DELEGADO", self.centro)
        self.hoy = hoy


@override_settings(MEDIA_ROOT=MEDIA)
class EvidenciaProtegidaTests(Base):
    """CP-INF-023 a 028: las fotos y PDF de evidencia solo se entregan a quien puede ver el registro."""

    def setUp(self):
        super().setUp()
        self.gestion = registrar(Gestion(
            funcionario=self.rita.perfil_sgr, indicador=self.item, fecha=self.hoy, titulo="Visita ficticia",
            usuario_nombre="Vecina Ficticia", usuario_telefono="+56900000009",
        ), self.rita)
        self.gestion.foto_evidencia.save("evidencia.png", ContentFile(png()))
        self.url = reverse("gestion:archivo_evidencia", args=["gestion", self.gestion.pk])

    def test_el_funcionario_y_su_delegado_la_ven(self):
        for u in (self.rita, self.delegado_rural, self.admin):
            with self.subTest(u.username):
                self.client.force_login(u)
                r = self.client.get(self.url)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r["Content-Type"], "image/png")
                self.assertEqual(b"".join(r.streaming_content), png())
                self.assertIn("private", r["Cache-Control"])
                self.assertEqual(r["X-Content-Type-Options"], "nosniff")
                self.assertTrue(r["Content-Disposition"].startswith("inline"))

    def test_otra_delegacion_recibe_404_y_anonimo_va_al_login(self):
        self.client.force_login(self.delegado_centro)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.logout()
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("gestion:login"), r.url)

    def test_pdf_con_su_tipo(self):
        self.gestion.foto_evidencia.save("evidencia.pdf", ContentFile(PDF))
        self.client.force_login(self.rita)
        r = self.client.get(self.url)
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_sin_archivo_o_tipo_desconocido_es_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("gestion:archivo_evidencia", args=["otro", 1])).status_code, 404)
        sin = registrar(Gestion(
            funcionario=self.rita.perfil_sgr, indicador=self.item, fecha=self.hoy, titulo="Sin foto",
            usuario_nombre="Vecino Ficticio", usuario_telefono="+56900000008",
        ), self.rita)
        self.assertEqual(self.client.get(reverse("gestion:archivo_evidencia", args=["gestion", sin.pk])).status_code, 404)

    def test_las_pantallas_no_muestran_la_ruta_de_media(self):
        self.client.force_login(self.rita)
        html = self.client.get(reverse("gestion:gestion_detalle", args=[self.gestion.pk])).content.decode()
        self.assertIn(self.url, html)
        self.assertNotIn(settings.MEDIA_URL + "evidencias", html)
        self.assertNotIn(self.gestion.foto_evidencia.name, html)

    def test_evidencia_de_tarea(self):
        tarea = Tarea.objects.create(
            titulo="Tarea ficticia", descripcion="d", fecha_limite=self.hoy, creada_por=self.rita,
            profesional=self.rita, delegado=self.delegado_rural, sector=self.rural,
        )
        ev = Evidencia(tarea=tarea, subida_por=self.rita) if hasattr(Evidencia, "subida_por") else Evidencia(tarea=tarea)
        ev.imagen.save("evidencia.pdf", ContentFile(PDF))
        url = reverse("gestion:archivo_evidencia", args=["tarea", ev.pk])
        self.client.force_login(self.rita)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertIn(url, self.client.get(reverse("gestion:detalle_tarea", args=[tarea.pk])).content.decode())
        self.client.force_login(self.delegado_centro)
        self.assertEqual(self.client.get(url).status_code, 404)


class RecuperarClaveTests(Base):
    """CP-INF-029 y 030: el enlace para recuperar la contraseña vence en una hora."""

    def test_vence_en_una_hora_y_el_correo_lo_dice(self):
        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 3600)
        self.client.post(reverse("password_reset"), {"email": self.rita.email})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 hora", mail.outbox[0].body)

    def test_token_vencido_no_sirve(self):
        from django.contrib.auth.tokens import PasswordResetTokenGenerator

        class Pasado(PasswordResetTokenGenerator):
            def _now(self):
                return super()._now() - timedelta(hours=2)

        token = Pasado().make_token(self.rita)
        self.assertFalse(PasswordResetTokenGenerator().check_token(self.rita, token))


class BusquedaTuboTests(Base):
    """CP-INF-031 a 033: el tubo se busca por N°, solicitante, teléfono o actividad."""

    def setUp(self):
        super().setUp()
        base = dict(fecha_solicitud=self.hoy, delegacion=self.rural, responsable=self.rita.perfil_sgr,
                    fecha_compromiso=self.hoy + timedelta(days=5), territorio="Sector ficticio")
        self.luminaria = tubo.crear(Compromiso(actividad_solicitud_problema="Cambio de luminaria",
                                               solicitante="Vecina Ficticia Uno", telefono_solicitante="+56911111111",
                                               **base), self.rita)
        self.poda = tubo.crear(Compromiso(actividad_solicitud_problema="Poda de árboles",
                                          solicitante="Vecino Inventado Dos", telefono_solicitante="+56922222222",
                                          **base), self.rita)
        self.client.force_login(self.delegado_rural)

    def numeros(self, q):
        r = self.client.get(reverse("gestion:tubo"), {"q": q})
        self.assertEqual(r.status_code, 200)
        return {c.pk for _, items in r.context["grupos"] for c in items}, r

    def test_busca_por_texto_numero_y_telefono(self):
        self.assertEqual(self.numeros("luminaria")[0], {self.luminaria.pk})
        self.assertEqual(self.numeros("inventado")[0], {self.poda.pk})
        self.assertEqual(self.numeros(str(self.poda.numero))[0], {self.poda.pk})
        self.assertEqual(self.numeros("922222222")[0], {self.poda.pk})

    def test_campo_visible_y_filtro_aplicado(self):
        _, r = self.numeros("poda")
        self.assertContains(r, 'name="q"')
        self.assertEqual(r.context["aplicados"]["Búsqueda"], "poda")

    def test_no_salta_el_alcance_de_la_delegacion(self):
        self.client.force_login(self.delegado_centro)
        self.assertEqual(self.numeros("luminaria")[0], set())


class MenuUsuarioTests(TestCase):
    """CP-INF-034: el distintivo del usuario abre su ficha, el cambio de contraseña y la salida."""

    def test_menu_con_ficha_clave_y_salida(self):
        User.objects.create_user("menu_user", password="Clave-Prueba-2026!", first_name="Ana", last_name="Ficticia")
        self.client.login(username="menu_user", password="Clave-Prueba-2026!")
        html = self.client.get(reverse("gestion:mis_tareas")).content.decode()
        menu = html.split('class="sgr-usuario-menu"')[1].split("</details>")[0]
        self.assertIn("Ana Ficticia", menu)
        self.assertIn(f'href="{reverse("gestion:ficha")}"', menu)
        self.assertIn(f'href="{reverse("cambiar_clave")}"', menu)
        self.assertIn(f'action="{reverse("gestion:logout")}"', menu)
        self.assertIn("csrfmiddlewaretoken", menu)


class BuscarPeriodosTests(TestCase):
    """CP-INF-035 a 037: buscador en la lista de períodos de medición."""

    def setUp(self):
        from datetime import date

        coord = User.objects.create_user("coord_per", password="Clave-Prueba-2026!")
        coord.groups.add(Group.objects.get_or_create(name="COORDINADOR")[0])
        self.client.login(username="coord_per", password="Clave-Prueba-2026!")
        PeriodoMedicion.objects.create(nombre="Trimestre Julio", fecha_inicio=date(2026, 7, 10), fecha_termino=date(2026, 9, 30), estado="CERRADO")
        PeriodoMedicion.objects.create(nombre="2026 - T4", fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 12, 31))
        PeriodoMedicion.objects.create(nombre="Prueba antigua", fecha_inicio=date(2025, 1, 1), fecha_termino=date(2025, 3, 31))

    def nombres(self, **params):
        r = self.client.get(reverse("gestion:periodos_lista"), params)
        self.assertEqual(r.status_code, 200)
        return sorted(p.nombre for p in r.context["periodos"])

    def test_buscar_por_nombre(self):
        self.assertEqual(self.nombres(q="julio"), ["Trimestre Julio"])

    def test_buscar_por_anio_o_estado(self):
        self.assertEqual(self.nombres(q="2025"), ["Prueba antigua"])
        self.assertEqual(self.nombres(q="cerrado"), ["Trimestre Julio"])

    def test_sin_texto_muestra_todos_y_hay_campo(self):
        self.assertEqual(len(self.nombres()), 3)
        r = self.client.get(reverse("gestion:periodos_lista"), {"q": "zzz"})
        self.assertContains(r, 'type="search"')
        self.assertContains(r, "Ningún período coincide")
