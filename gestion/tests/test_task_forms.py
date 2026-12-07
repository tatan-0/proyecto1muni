from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from gestion.forms import TareaForm
from gestion.models import Cargo, Delegacion, Funcionario, Indicador

User = get_user_model()


class TareaFormTests(TestCase):
    def test_indicador_es_obligatorio_y_solo_activos_del_cargo(self):
        cargo = Cargo.objects.create(nombre="Coordinación")
        otro = Cargo.objects.create(nombre="Otro cargo")
        activo = Indicador.objects.create(
            nombre="Indicador activo", cargo=cargo, ponderador=Decimal("50.00"),
            meta_trimestral=1, unidad_medida="acciones",
        )
        inactivo = Indicador.objects.create(
            nombre="Indicador inactivo", cargo=cargo, ponderador=Decimal("50.00"),
            meta_trimestral=1, unidad_medida="acciones", activo=False,
        )
        de_otro_cargo = Indicador.objects.create(
            nombre="Indicador de otro cargo", cargo=otro, ponderador=Decimal("50.00"),
            meta_trimestral=1, unidad_medida="acciones",
        )
        usuario = User.objects.create_user("func_tf", password="x")
        usuario.groups.add(Group.objects.get_or_create(name="FUNCIONARIO")[0])
        Funcionario.objects.create(
            usuario=usuario, nombre="Func TF", cargo=cargo, delegacion=Delegacion.objects.create(nombre="D TF"),
        )

        form = TareaForm(funcionario=usuario)

        self.assertTrue(form.fields["indicador"].required)
        self.assertEqual(form.fields["indicador"].label, "Indicador al que aporta")
        self.assertEqual(list(form.fields["indicador"].queryset), [activo])
        self.assertNotIn(inactivo, form.fields["indicador"].queryset)
        self.assertNotIn(de_otro_cargo, form.fields["indicador"].queryset)
