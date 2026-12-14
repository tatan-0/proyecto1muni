from django.contrib.auth.models import Group
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from gestion.forms import TareaForm
from gestion.forms_usuarios import UsuarioCrearForm
from gestion.models import PerfilUsuario

User = get_user_model()


class RecuperacionClaveTests(TestCase):
    def test_envia_correo_si_la_cuenta_existe(self):
        User.objects.create_user("u1", email="u1@example.com", password="x12345678")
        r = self.client.post(reverse("password_reset"), {"email": "u1@example.com"})
        self.assertRedirects(r, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/recuperar/", mail.outbox[0].body)

    def test_no_revela_si_el_correo_no_existe(self):
        r = self.client.post(reverse("password_reset"), {"email": "nadie@example.com"})
        self.assertRedirects(r, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)


class CambioClaveObligatorioTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u2", password="x12345678")
        PerfilUsuario.objects.create(usuario=self.user, debe_cambiar_clave=True)
        self.client.login(username="u2", password="x12345678")

    def test_cuenta_con_clave_temporal_va_a_cambiar_clave(self):
        r = self.client.get("/tareas/")
        self.assertRedirects(r, reverse("cambiar_clave"), fetch_redirect_response=False)

    def test_al_cambiar_la_clave_se_libera_la_cuenta(self):
        r = self.client.post(reverse("cambiar_clave"), {
            "old_password": "x12345678",
            "new_password1": "NuevaClave#2026x",
            "new_password2": "NuevaClave#2026x",
        })
        self.assertEqual(r.status_code, 302)
        self.assertFalse(PerfilUsuario.objects.get(usuario=self.user).debe_cambiar_clave)


class AccionClaveTemporalTests(TestCase):
    def test_admin_asigna_clave_temporal(self):
        User.objects.create_superuser("adm", "a@example.com", "x12345678")
        objetivo = User.objects.create_user("obj", password="x12345678")
        self.client.login(username="adm", password="x12345678")
        r = self.client.post(reverse("admin:auth_user_changelist"), {
            "action": "asignar_clave_temporal",
            "_selected_action": [objetivo.pk],
        })
        self.assertEqual(r.status_code, 302)
        objetivo.refresh_from_db()
        self.assertFalse(objetivo.check_password("x12345678"))
        self.assertTrue(PerfilUsuario.objects.get(usuario=objetivo).debe_cambiar_clave)


class RolesUsuariosTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "admin@example.com", "Clave123!")
        self.client.login(username="admin", password="Clave123!")

    def _form_tarea(self):
        funcionario = User.objects.create_user("func_form", password="Clave123!")
        funcionario.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        return TareaForm(funcionario=funcionario)

    def test_formulario_tarea_fija_al_funcionario_que_crea(self):
        form = self._form_tarea()

        # D-051: el funcionario a cargo es quien crea; no se elige en el formulario.
        self.assertNotIn("profesional", form.fields)
        self.assertEqual(form.instance.profesional.username, "func_form")

    def test_formulario_tarea_incluye_datos_del_responsable(self):
        form = self._form_tarea()

        self.assertIn("responsable_nombre", form.fields)
        self.assertIn("responsable_telefono", form.fields)
        self.assertIn("responsable_correo", form.fields)
        self.assertTrue(form.fields["responsable_nombre"].required)
        self.assertTrue(form.fields["responsable_telefono"].required)
        self.assertTrue(form.fields["responsable_correo"].required)  # obligatorio desde D-070
        self.assertEqual(form.fields["responsable_correo"].label, "Correo del responsable")
        self.assertEqual(form.fields["responsable_nombre"].widget.attrs["autocomplete"], "off")
        self.assertEqual(form.fields["responsable_nombre"].widget.attrs["placeholder"], "Nombre y apellido")
        self.assertEqual(form.fields["responsable_telefono"].widget.attrs["inputmode"], "tel")
        self.assertEqual(form.fields["responsable_telefono"].widget.attrs["placeholder"], "+56 9 1234 5678")

    def test_profesional_muestra_etiqueta_funcionario_y_exige_sector(self):
        form = UsuarioCrearForm(data={
            "username": "nuevo",
            "first_name": "Nuevo",
            "last_name": "Usuario",
            "email": "",
            "rol": "FUNCIONARIO",
            "sector": "",
            "password1": "ClaveNueva123!",
            "password2": "ClaveNueva123!",
        })

        opciones = dict(form.fields["rol"].choices)
        self.assertEqual(opciones["FUNCIONARIO"], "Funcionario")
        self.assertNotIn("PROFESIONAL", opciones)  # rol antiguo: ya no se ofrece (D-052)
        self.assertIn("sector", form.errors)
        self.assertIn("Un funcionario debe tener un sector asignado.", form.errors["sector"])

    def test_crear_cuenta_queda_auditada_sin_contrasena(self):
        from gestion.models import RegistroAuditoria

        clave = "Clave-Ficticia-Alta-2026!"
        respuesta = self.client.post(reverse("gestion:usuario_crear"), {
            "username": "cuenta_ficticia",
            "first_name": "Cuenta",
            "last_name": "Ficticia",
            "email": "",
            "rol": "COORDINADOR",
            "sector": "",
            "password1": clave,
            "password2": clave,
        })

        self.assertEqual(respuesta.status_code, 302)
        creado = User.objects.get(username="cuenta_ficticia")
        registro = RegistroAuditoria.objects.get(accion="crear", entidad="usuario", entidad_id=str(creado.pk))
        self.assertEqual(registro.usuario, self.admin)
        texto = " ".join(
            str(getattr(registro, campo.attname)) for campo in RegistroAuditoria._meta.concrete_fields
        )
        self.assertNotIn(clave, texto)
        self.assertNotIn(creado.password, texto)

    def test_lista_muestra_funcionario_en_lugar_del_nombre_interno(self):
        usuario = User.objects.create_user("funcionario", password="Clave123!")
        usuario.groups.add(Group.objects.create(name="PROFESIONAL"))

        response = self.client.get(reverse("gestion:usuarios_lista"))

        self.assertContains(response, "Funcionario")
        self.assertNotContains(response, "PROFESIONAL")

class RolProfesionalLegadoTests(TestCase):
    """D-052: las cuentas antiguas con PROFESIONAL siguen funcionando y al editarlas pasan a FUNCIONARIO."""

    def setUp(self):
        from gestion.models import Delegacion, PerfilUsuario
        self.admin = User.objects.create_superuser("admin_leg", "a@example.com", "Clave123!")
        self.client.login(username="admin_leg", password="Clave123!")
        self.sector = Delegacion.objects.create(nombre="Sector legado")
        self.antiguo = User.objects.create_user("antiguo", password="Clave123!")
        self.antiguo.groups.add(Group.objects.get_or_create(name="PROFESIONAL")[0])
        PerfilUsuario.objects.create(usuario=self.antiguo, sector=self.sector)

    def test_cuenta_antigua_conserva_permisos_de_funcionario(self):
        from gestion.permissions import roles_de
        self.assertEqual(roles_de(self.antiguo), {"profesional"})

    def test_editar_muestra_funcionario_y_al_guardar_migra_el_grupo(self):
        url = reverse("gestion:usuario_editar", args=[self.antiguo.pk])
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.context["form"].initial["rol"], "FUNCIONARIO")
        self.client.post(url, {
            "first_name": "Ana", "last_name": "Antigua", "email": "", "rol": "FUNCIONARIO",
            "sector": self.sector.pk, "is_active": "on",
        })
        grupos = set(self.antiguo.groups.values_list("name", flat=True))
        self.assertEqual(grupos, {"FUNCIONARIO"})

    def test_editar_no_cambia_el_estado_de_la_cuenta(self):
        """D-053: el formulario ya no tiene "Cuenta activa"; guardar no desactiva la cuenta."""
        url = reverse("gestion:usuario_editar", args=[self.antiguo.pk])
        self.assertNotIn("is_active", self.client.get(url).context["form"].fields)
        self.client.post(url, {"first_name": "Ana", "last_name": "Antigua", "email": "", "rol": "FUNCIONARIO",
                               "sector": self.sector.pk})
        self.antiguo.refresh_from_db()
        self.assertTrue(self.antiguo.is_active)
