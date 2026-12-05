from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MigracionMetasAPeriodoTests(TransactionTestCase):
    """La data migration 0012 crea un período por trimestre usado y enlaza cada meta."""

    antes = [("gestion", "0011_periodo_medicion")]
    despues = [("gestion", "0013_meta_individual_periodo")]

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.antes)
        apps = executor.loader.project_state(self.antes).apps
        User = apps.get_model("auth", "User")
        Cargo = apps.get_model("gestion", "Cargo")
        Delegacion = apps.get_model("gestion", "Delegacion")
        Funcionario = apps.get_model("gestion", "Funcionario")
        Indicador = apps.get_model("gestion", "Indicador")
        MetaIndividual = apps.get_model("gestion", "MetaIndividual")
        user = User.objects.create(username="migra")
        cargo = Cargo.objects.create(nombre="Cargo migración")
        funcionario = Funcionario.objects.create(
            usuario=user, nombre="F", cargo=cargo, delegacion=Delegacion.objects.create(nombre="D migración"),
        )
        indicador = Indicador.objects.create(
            nombre="I", cargo=cargo, ponderador=100, meta_trimestral=4, unidad_medida="u",
        )
        MetaIndividual.objects.create(funcionario=funcionario, indicador=indicador, anio=2025, trimestre=1, meta=3)
        MetaIndividual.objects.create(funcionario=funcionario, indicador=indicador, anio=2099, trimestre=4, meta=5)

    def tearDown(self):
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_crea_periodos_trimestrales_y_enlaza_metas(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.despues)
        apps = executor.loader.project_state(self.despues).apps
        PeriodoMedicion = apps.get_model("gestion", "PeriodoMedicion")
        MetaIndividual = apps.get_model("gestion", "MetaIndividual")
        pasado = PeriodoMedicion.objects.get(nombre="2025 · T1")
        futuro = PeriodoMedicion.objects.get(nombre="2099 · T4")
        self.assertEqual((pasado.fecha_inicio, pasado.fecha_termino), (date(2025, 1, 1), date(2025, 3, 31)))
        self.assertEqual((futuro.fecha_inicio, futuro.fecha_termino), (date(2099, 10, 1), date(2099, 12, 31)))
        self.assertEqual(pasado.estado, "CERRADO")
        self.assertEqual(futuro.estado, "ABIERTO")
        self.assertEqual(MetaIndividual.objects.get(meta=3).periodo_id, pasado.pk)
        self.assertEqual(MetaIndividual.objects.get(meta=5).periodo_id, futuro.pk)
        self.assertEqual(apps.get_model("gestion", "IndicadorPeriodo").objects.filter(periodo=pasado).count(), 1)
