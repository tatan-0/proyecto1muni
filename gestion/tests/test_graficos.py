"""Fase 1 — estructura de datos de gráficos y parcial accesible."""
from decimal import Decimal

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from gestion.services.graficos import datos_grafico


class DatosGraficoTests(SimpleTestCase):
    def test_convierte_decimales_y_arma_filas(self):
        d = datos_grafico(["A", "B"], [{"nombre": "Avance", "valores": [Decimal("12.5"), 3]}],
                          sufijo="%", referencias=[{"valor": Decimal("100"), "etiqueta": "Meta"}])
        self.assertEqual(d["filas"], [["A", 12.5], ["B", 3]])
        self.assertEqual(d["columnas"], ["Avance"])
        self.assertEqual(d["referencias"][0]["valor"], 100.0)

    def test_parcial_incluye_tabla_y_json(self):
        d = datos_grafico(["Visitas"], [{"nombre": "Meta", "valores": [40]}, {"nombre": "Avance", "valores": [28]}])
        html = render_to_string("gestion/_grafico.html", {"gid": "g1", "tipo": "barras-meta", "titulo": "Avance por ítem", "datos": d})
        self.assertIn('id="datos-g1"', html)
        self.assertIn("<th scope=\"row\">Visitas</th>", html)
        self.assertIn("Ver los datos", html)
        self.assertIn('data-grafico="barras-meta"', html)
