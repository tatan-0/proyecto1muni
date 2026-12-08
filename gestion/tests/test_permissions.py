from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from gestion.models import Cargo, Delegacion, Funcionario
from gestion.permissions import funcionarios_visibles


class SGRPermissionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin_group = Group.objects.create(name="ADMINISTRADOR")
        self.delegate_group = Group.objects.create(name="DELEGADO")
        self.employee_group = Group.objects.create(name="FUNCIONARIO")
        self.admin = User.objects.create_user("admin", password="test-pass-123")
        self.admin.groups.add(self.admin_group)
        self.delegate = User.objects.create_user("delegate", password="test-pass-123")
        self.delegate.groups.add(self.delegate_group)
        self.employee = User.objects.create_user("employee", password="test-pass-123")
        self.employee.groups.add(self.employee_group)
        self.unassigned = User.objects.create_user("unassigned", password="test-pass-123")
        self.cargo = Cargo.objects.create(nombre="Gestión territorial")
        self.norte = Delegacion.objects.create(nombre="Delegación de prueba norte")
        self.sur = Delegacion.objects.create(nombre="Delegación de prueba sur")
        Funcionario.objects.create(usuario=self.delegate, nombre="Delegado ficticio", cargo=self.cargo, delegacion=self.norte)
        Funcionario.objects.create(usuario=self.employee, nombre="Funcionario ficticio", cargo=self.cargo, delegacion=self.norte)
        self.other_employee = User.objects.create_user("other", password="test-pass-123")
        self.other_employee.groups.add(self.employee_group)
        Funcionario.objects.create(usuario=self.other_employee, nombre="Otro funcionario", cargo=self.cargo, delegacion=self.sur)

    def test_anonymous_user_cannot_open_dashboard(self):
        response = self.client.get(reverse("gestion:dashboard"))

        self.assertRedirects(response, f"{reverse('gestion:login')}?next={reverse('gestion:dashboard')}", fetch_redirect_response=False)

    def test_login_view_renders_username_and_password_inputs(self):
        response = self.client.get(reverse("gestion:login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')

    def test_user_without_sgr_group_has_no_dashboard_access(self):
        self.client.force_login(self.unassigned)

        response = self.client.get(reverse("gestion:dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_coordinator_sees_every_delegation_on_dashboard(self):
        """D-001: el coordinador tiene vista de todas las delegaciones."""
        coordinator = get_user_model().objects.create_user("coordinator", password="test-pass-123")
        coordinator.groups.add(Group.objects.create(name="COORDINADOR"))
        self.client.force_login(coordinator)

        response = self.client.get(reverse("gestion:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(funcionarios_visibles(coordinator).count(), 3)

    def test_admin_sees_all_staff(self):
        visible = funcionarios_visibles(self.admin)

        self.assertEqual(visible.count(), 3)

    def test_delegate_cannot_read_other_delegation_staff(self):
        visible = funcionarios_visibles(self.delegate)

        self.assertEqual(set(visible.values_list("nombre", flat=True)), {"Delegado ficticio", "Funcionario ficticio"})
        self.assertNotIn(self.other_employee.perfil_sgr, visible)

    def test_dashboard_renders_only_current_delegation_staff(self):
        self.client.force_login(self.delegate)

        response = self.client.get(reverse("gestion:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delegado ficticio")
        self.assertContains(response, "Funcionario ficticio")
        self.assertNotContains(response, "Otro funcionario")

    def test_employee_sees_only_own_profile(self):
        visible = funcionarios_visibles(self.employee)

        self.assertEqual(list(visible.values_list("usuario_id", flat=True)), [self.employee.pk])


class RolesVerificadorConsultaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.cargo = Cargo.objects.create(nombre="Cargo roles nuevos")
        self.centro = Delegacion.objects.create(nombre="Delegación prueba Centro")
        self.rural = Delegacion.objects.create(nombre="Delegación prueba Rural")
        self.verificador = User.objects.create_user("verif", password="test-pass-123")
        self.verificador.groups.add(Group.objects.create(name="VERIFICADOR"))
        self.consulta = User.objects.create_user("consulta", password="test-pass-123")
        self.consulta.groups.add(Group.objects.create(name="CONSULTA"))
        from gestion.models import PerfilUsuario

        for user in (self.verificador, self.consulta):
            PerfilUsuario.objects.create(usuario=user, sector=self.centro)
        funcionario_group = Group.objects.create(name="FUNCIONARIO")
        for nombre, delegacion in (("Centro uno", self.centro), ("Rural uno", self.rural)):
            u = User.objects.create_user(nombre.replace(" ", "_"), password="test-pass-123")
            u.groups.add(funcionario_group)
            Funcionario.objects.create(usuario=u, nombre=nombre, cargo=self.cargo, delegacion=delegacion)

    def test_roles_de_reconoce_verificador_y_consulta(self):
        from gestion.permissions import roles_de

        self.assertEqual(roles_de(self.verificador), {"verificador"})
        self.assertEqual(roles_de(self.consulta), {"consulta"})

    def test_verificador_y_consulta_solo_ven_su_delegacion(self):
        for user in (self.verificador, self.consulta):
            with self.subTest(user=user.username):
                nombres = set(funcionarios_visibles(user).values_list("nombre", flat=True))
                self.assertEqual(nombres, {"Centro uno"})

    def test_puede_verificar_incluye_delegado_y_verificador_pero_no_consulta(self):
        from gestion.permissions import puede_verificar

        delegado = get_user_model().objects.create_user("deleg_v", password="test-pass-123")
        delegado.groups.add(Group.objects.create(name="DELEGADO"))
        self.assertTrue(puede_verificar(self.verificador))
        self.assertTrue(puede_verificar(delegado))
        self.assertFalse(puede_verificar(self.consulta))

    def test_consulta_lee_tableros_pero_no_registra_gestiones(self):
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.get(reverse("gestion:dashboard")).status_code, 200)
        self.assertNotContains(self.client.get(reverse("gestion:dashboard")), "Rural uno")
        self.assertEqual(self.client.get(reverse("gestion:registrar_gestion")).status_code, 403)

    def test_formulario_de_usuario_exige_sector_para_verificador(self):
        from gestion.forms_usuarios import UsuarioEditarForm

        form = UsuarioEditarForm(data={"first_name": "V", "last_name": "R", "rol": "VERIFICADOR", "is_active": True})
        self.assertFalse(form.is_valid())
        self.assertIn("sector", form.errors)


class CrearUsuariosDemoTests(TestCase):
    def test_crea_una_cuenta_por_rol_con_delegacion(self):
        from io import StringIO
        from unittest.mock import patch

        from django.core.management import call_command

        from gestion.management.commands.crear_usuarios_demo import CUENTAS_DEMO
        from gestion.permissions import delegacion_id_de_usuario

        with patch.dict("os.environ", {"SGR_DEMO_PASSWORD": "Demo-clave-segura-2026"}):
            call_command("crear_usuarios_demo", stdout=StringIO())
            call_command("crear_usuarios_demo", stdout=StringIO())
        User = get_user_model()
        roles = set()
        for username, rol, *_ in CUENTAS_DEMO:
            user = User.objects.get(username=username)
            self.assertEqual(list(user.groups.values_list("name", flat=True)), [rol])
            self.assertIsNotNone(delegacion_id_de_usuario(user))
            roles.add(rol)
        self.assertEqual(
            roles, {"ADMINISTRADOR", "COORDINADOR", "DELEGADO", "VERIFICADOR", "FUNCIONARIO", "CONSULTA"}
        )
