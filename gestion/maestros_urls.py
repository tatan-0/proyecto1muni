from django.urls import path

from gestion.forms import (
    AreaApoyoForm,
    CargoForm,
    DelegacionForm,
    FuncionarioForm,
    IndicadorForm,
    OrganizacionComunitariaForm,
    ServicioForm,
    SubAtencionForm,
    TipoAtencionForm,
)
from gestion.models import (
    AreaApoyo,
    Cargo,
    Delegacion,
    Funcionario,
    Indicador,
    OrganizacionComunitaria,
    Servicio,
    SubAtencion,
    TipoAtencion,
)
from gestion.views.maestros import (
    DelegacionDetailView,
    MaestroCreateView,
    MaestroDesactivarView,
    MaestroListView,
    MaestroUpdateView,
)

app_name = "maestros"

MAESTROS = {
    "delegaciones": {
        "model": Delegacion,
        "form_class": DelegacionForm,
        "label": "Delegaciones",
        "description": "Administra la cobertura territorial de las delegaciones municipales.",
    },
    "cargos": {
        "model": Cargo,
        "form_class": CargoForm,
        "label": "Cargos",
        "description": "Mantén los cargos y áreas asociados al seguimiento de resultados.",
    },
    "funcionarios": {
        "model": Funcionario,
        "form_class": FuncionarioForm,
        "label": "Funcionarios",
        "description": "Asocia cuentas a cargos y delegaciones para organizar el equipo municipal.",
    },
    "indicadores": {
        "model": Indicador,
        "form_class": IndicadorForm,
        "label": "Indicadores y funciones",
        "description": "Define metas trimestrales y ponderadores por cargo.",
    },
    "servicios": {
        "model": Servicio,
        "form_class": ServicioForm,
        "label": "Servicios",
        "description": "Administra el catálogo de servicios municipales.",
    },
    "areas-apoyo": {
        "model": AreaApoyo,
        "form_class": AreaApoyoForm,
        "label": "Áreas de apoyo",
        "description": "Unidades municipales que apoyan los compromisos del tubo (DISERCO, Tránsito, Alumbrado…).",
    },
    "tipos-atencion": {
        "model": TipoAtencion,
        "form_class": TipoAtencionForm,
        "label": "Tipos de atención social",
        "description": "Catálogo de atención social: informes, subsidios, derivaciones y otras gestiones.",
    },
    "subatenciones": {
        "model": SubAtencion,
        "form_class": SubAtencionForm,
        "label": "Subatenciones sociales",
        "description": "Detalle de cada tipo de atención social (por ejemplo IPS, PGU, SUF o SAP).",
    },
    "organizaciones": {
        "model": OrganizacionComunitaria,
        "form_class": OrganizacionComunitariaForm,
        "label": "Organizaciones comunitarias",
        "description": "Administra organizaciones funcionales, clubes, agrupaciones y comités comunitarios.",
    },
}

urlpatterns = [
    path(
        "delegaciones/<int:pk>/",
        DelegacionDetailView.as_view(),
        name="delegaciones-detalle",
    )
]
for entity, config in MAESTROS.items():
    shared = {"entity": entity, "entity_label": config["label"]}
    urlpatterns.extend(
        [
            path(
                f"{entity}/",
                MaestroListView.as_view(model=config["model"], description=config["description"], **shared),
                name=f"{entity}-lista",
            ),
            path(
                f"{entity}/crear/",
                MaestroCreateView.as_view(model=config["model"], form_class=config["form_class"], **shared),
                name=f"{entity}-crear",
            ),
            path(
                f"{entity}/<int:pk>/editar/",
                MaestroUpdateView.as_view(model=config["model"], form_class=config["form_class"], **shared),
                name=f"{entity}-editar",
            ),
            path(
                f"{entity}/<int:pk>/desactivar/",
                MaestroDesactivarView.as_view(model=config["model"], **shared),
                name=f"{entity}-desactivar",
            ),
        ]
    )
