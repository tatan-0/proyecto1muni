"""Exportación CSV/XLSX (RF-033): encabezados legibles, filtros aplicados, fecha, usuario y solo datos del ámbito.

Cada función `tabla_*` recibe querysets ya acotados al ámbito del usuario (las vistas los obtienen
con los mismos servicios que usan las pantallas), así que exportar nunca muestra más que la pantalla.
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify

from gestion.services import social as servicio_social
from gestion.services import tubo as servicio_tubo

FORMATOS = ("csv", "xlsx")
PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class Tabla:
    titulo: str
    columnas: list
    filas: list
    filtros: dict = field(default_factory=dict)


def _celda(valor):
    """Texto seguro para planillas: evita la inyección de fórmulas (CSV injection)."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, (int, float, Decimal)):
        return valor
    if isinstance(valor, datetime):
        return timezone.localtime(valor).strftime("%d-%m-%Y %H:%M") if timezone.is_aware(valor) else valor.strftime("%d-%m-%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d-%m-%Y")
    texto = str(valor)
    if texto.startswith(PELIGROSOS):
        texto = "'" + texto
    return texto


def _cabecera(tabla, usuario):
    lineas = [
        [tabla.titulo],
        ["Generado el", timezone.localtime().strftime("%d-%m-%Y %H:%M")],
        ["Generado por", usuario.get_username()],
    ]
    if tabla.filtros:
        lineas.append(["Filtros aplicados", "; ".join(f"{k}: {v}" for k, v in tabla.filtros.items())])
    else:
        lineas.append(["Filtros aplicados", "Ninguno"])
    return lineas


def respuesta(tabla, usuario, formato):
    nombre = f"{slugify(tabla.titulo)}-{timezone.localdate():%Y%m%d}"
    cabecera = [[_celda(v) for v in fila] for fila in _cabecera(tabla, usuario)]
    filas = [[_celda(v) for v in fila] for fila in tabla.filas]
    if formato == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        libro = Workbook()
        hoja = libro.active
        hoja.title = tabla.titulo[:31]
        for fila in cabecera:
            hoja.append(fila)
        hoja["A1"].font = Font(bold=True, size=14)
        hoja.append([])
        hoja.append(list(tabla.columnas))
        fila_titulos = hoja.max_row
        for celda in hoja[fila_titulos]:
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill("solid", fgColor="003D7C")
        for fila in filas:
            hoja.append(fila)
        hoja.freeze_panes = hoja.cell(row=fila_titulos + 1, column=1)
        for i, titulo in enumerate(tabla.columnas, start=1):
            ancho = max([len(str(titulo))] + [len(str(f[i - 1])) for f in filas[:200] if i - 1 < len(f)])
            hoja.column_dimensions[hoja.cell(row=fila_titulos, column=i).column_letter].width = min(max(ancho + 2, 10), 60)
        salida = io.BytesIO()
        libro.save(salida)
        resp = HttpResponse(
            salida.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        salida = io.StringIO()
        escritor = csv.writer(salida, delimiter=";")
        escritor.writerows(cabecera)
        escritor.writerow([])
        escritor.writerow(tabla.columnas)
        escritor.writerows(filas)
        # BOM para que Excel en español abra bien los acentos.
        resp = HttpResponse("﻿" + salida.getvalue(), content_type="text/csv; charset=utf-8")
        formato = "csv"
    resp["Content-Disposition"] = f'attachment; filename="{nombre}.{formato}"'
    return resp


# --- Tablas -----------------------------------------------------------------------------
def tabla_ficha(resultado, filtros):
    f = resultado["funcionario"]
    filas = [
        [ip["indicador_periodo"].nombre, ip["indicador_periodo"].ponderador, ip["meta_base"], ip["meta_ajustada"],
         ip["avance"], ip["cumplimiento_pct"], ip["ponderado"]]
        for ip in resultado["filas"]
    ]
    filas += [
        [],
        ["Cumplimiento de gestión", "", "", "", "", "", resultado["cumplimiento_gestion"]],
        [f"Felicitaciones ({resultado['felicitaciones']})", "", "", "", "", "", resultado["felicitaciones_pct"]],
        [f"Reclamos ({resultado['reclamos']})", "", "", "", "", "", -resultado["reclamos_pct"]],
        ["Cumplimiento total", "", "", "", "", "", resultado["total"]],
        ["Esperado al día", "", "", "", "", "", resultado["esperado"]],
        ["Semáforo", "", "", "", "", "", resultado["semaforo_txt"]],
    ]
    return Tabla(
        f"Ficha {f.nombre} · {resultado['periodo']}",
        ["Ítem", "Ponderador %", "Meta base", "Meta ajustada", "Avance", "Cumplimiento %", "Aporte ponderado %"],
        filas,
        {"Funcionario": f.nombre, "Cargo": f.cargo, "Delegación": f.delegacion, **filtros},
    )


def tabla_resumen(resumen, periodo, filtros):
    filas = [
        [r["funcionario"].nombre, r["funcionario"].cargo.nombre, r["funcionario"].delegacion.nombre,
         r["ingresos"], r["ultimo_ingreso"], r["promedio_diario"], r["cumplimiento_gestion"],
         r["felicitaciones_pct"], r["reclamos_pct"], r["total"], r["esperado"], r["semaforo_txt"],
         r["alerta_rrhh"]]
        for r in resumen["filas"]
    ]
    filas += [
        [],
        ["Promedio de la delegación", "", "", resumen["total_ingresos"], "", "", "", "", "", resumen["promedio"]],
        ["% del tubo realizado", "", "", "", "", "", "", "", "", resumen["pct_tubo"]],
        ["Umbral colectivo", "", "", "", "", "", "", "", "", resumen["umbral_colectivo"]],
    ]
    return Tabla(
        f"Resumen de delegación · {periodo}",
        ["Funcionario", "Cargo", "Delegación", "N° ingresos", "Último ingreso", "Promedio diario",
         "Cumplimiento gestión %", "Felicitaciones %", "Reclamos %", "Total %", "Esperado al día %",
         "Semáforo", "Informar a RRHH"],
        filas, filtros,
    )


def tabla_resumen_delegaciones(filas_delegacion, periodo, filtros):
    filas = [
        [d["delegacion"].nombre, len(d["filas"]), d["total_ingresos"], d["promedio"], d["pct_tubo"],
         d["semaforos"]["VERDE"], d["semaforos"]["AMBAR"], d["semaforos"]["ROJO"]]
        for d in filas_delegacion
    ]
    return Tabla(
        f"Resumen por delegación · {periodo}",
        ["Delegación", "Funcionarios", "N° ingresos", "Promedio %", "% tubo realizado",
         "En meta", "En riesgo", "Bajo lo esperado"],
        filas, filtros,
    )


def tabla_tubo(compromisos, filtros, hoy=None):
    hoy = hoy or timezone.localdate()
    filas = []
    for c in compromisos.select_related("delegacion", "responsable", "area_apoyo", "organizacion"):
        sit = servicio_tubo.situacion(c, hoy)
        filas.append([
            c.numero, c.delegacion.nombre, c.fecha_solicitud, c.get_origen_display(), c.actividad_solicitud_problema,
            c.solicitante, c.territorio, c.responsable.nombre, c.fecha_compromiso, c.area_apoyo,
            c.get_estado_display(), c.fecha_realizado, servicio_tubo.ETIQUETAS_SITUACION[sit], c.observaciones_avance,
        ])
    return Tabla(
        "Tubo de trabajo",
        ["N°", "Delegación", "Fecha solicitud", "Origen", "Actividad / solicitud / problema", "Solicitante",
         "Territorio", "Responsable", "Fecha compromiso", "Área de apoyo", "Estado", "Fecha realizado",
         "Situación de plazo", "Observaciones de avance"],
        filas, filtros,
    )


def tabla_gestiones(gestiones, filtros):
    filas = [
        [g.codigo_evidencia, g.fecha, g.funcionario.nombre, g.funcionario.cargo.nombre, g.funcionario.delegacion.nombre,
         g.indicador.nombre if g.indicador_id else "", g.titulo, g.usuario_nombre, g.get_estado_validacion_display(),
         g.validada_por.get_username() if g.validada_por_id else "", g.validada_en, g.creado_en]
        for g in gestiones.select_related(
            "funcionario__cargo", "funcionario__delegacion", "indicador", "validada_por"
        )
    ]
    return Tabla(
        "Gestiones",
        ["Código", "Fecha", "Funcionario", "Cargo", "Delegación", "Ítem", "Acción realizada", "Usuario atendido",
         "Estado de validación", "Validada por", "Validada el", "Registrada el"],
        filas, filtros,
    )


def tabla_casos(casos, usuario, filtros):
    """El identificador sale enmascarado salvo para quien puede verlo (D-037); el teléfono no se exporta."""
    filas = []
    for caso in casos.prefetch_related("gestiones_caso"):
        filas.append([
            caso.pk, caso.fecha_ingreso, caso.funcionario.nombre, caso.funcionario.delegacion.nombre, caso.tipo.nombre,
            caso.subatencion.nombre if caso.subatencion_id else "", caso.usuario_nombre,
            servicio_social.identificador_para(usuario, caso), caso.requiere_visita, caso.ingreso_a_tubo,
            len(caso.gestiones_caso.all()),
        ])
    return Tabla(
        "Atención social",
        ["N° caso", "Fecha ingreso", "Gestor social", "Delegación", "Tipo de atención", "Subatención", "Usuario",
         "Identificador", "Requiere visita", "Ingresa al tubo", "N° gestiones"],
        filas, filtros,
    )

