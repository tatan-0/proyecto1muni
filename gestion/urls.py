from django.urls import path

from gestion.views import (
    crear_tarea, dashboard, detalle_tarea, ficha, health_check, login_view,
    cupo_diario, logout_view, mis_tareas, panel_cumplimiento, registrar_gestion, resumen, tomar_tarea,
    revisar_tarea, semaforo, subir_evidencia,
)
from gestion.views import ajustes as ajustes_views
from gestion.views.dashboard import resumen_cargos, rezagados
from gestion.views import gestiones as gestiones_views
from gestion.views import mensajeria as mensajeria_views
from gestion.views import periodos as periodos_views
from gestion.views import control as control_views
from gestion.views.archivos import archivo_evidencia
from gestion.views import social as social_views
from gestion.views import tubo as tubo_views
from gestion.views import actividades as actividades_views
from gestion.views.metas import metas_crear, metas_editar, metas_eliminar, metas_lista
from gestion.views.usuarios import usuario_clave, usuario_crear, usuario_editar, usuarios_lista

app_name = "gestion"

urlpatterns = [
    path("health/", health_check, name="health"),
    path("login/", login_view, name="login"),
    path("logout/", logout_view, name="logout"),
    path("", dashboard, name="dashboard"),
    path("ficha/", ficha, name="ficha"),
    path("gestiones/nueva/", registrar_gestion, name="registrar_gestion"),
    path("gestiones/cupo-diario/", cupo_diario, name="cupo_diario"),
    path("mensajes/", mensajeria_views.mensajes, name="mensajes"),
    path("mensajes/nuevo/", mensajeria_views.mensaje_nuevo, name="mensaje_nuevo"),
    path("mensajes/<int:pk>/", mensajeria_views.mensaje_detalle, name="mensaje_detalle"),
    path("gestiones/", gestiones_views.gestiones_lista, name="gestiones_lista"),
    path("gestiones/buscar/", gestiones_views.buscar_gestion, name="buscar_gestion"),
    path("gestiones/<int:pk>/", gestiones_views.gestion_detalle, name="gestion_detalle"),
    path("gestiones/<int:pk>/corregir/", gestiones_views.gestion_corregir, name="gestion_corregir"),
    path("gestiones/<int:pk>/validar/", gestiones_views.validar_gestion, name="validar_gestion"),
    path("validacion/", gestiones_views.bandeja_validacion, name="bandeja_validacion"),
    path("auditoria/", control_views.auditoria, name="auditoria"),
    path("alertas/", control_views.alertas, name="alertas"),
    path("alertas/revisada/", control_views.alerta_revisada, name="alerta_revisada"),
    path("gestiones/<int:pk>/comentar/", control_views.comentar_gestion, name="comentar_gestion"),
    path("agenda/<int:pk>/comentar/", control_views.comentar_compromiso, name="comentar_compromiso"),
    path("exportar/<slug:que>/", control_views.exportar, name="exportar"),
    path("archivos/<slug:tipo>/<int:pk>/", archivo_evidencia, name="archivo_evidencia"),
    path("social/", social_views.casos_lista, name="casos"),
    path("social/nuevo/", social_views.caso_crear, name="caso_crear"),
    path("social/<int:pk>/", social_views.caso_detalle, name="caso_detalle"),
    path("social/<int:pk>/editar/", social_views.caso_editar, name="caso_editar"),
    path("social/<int:pk>/gestiones/nueva/", social_views.gestion_caso_crear, name="gestion_caso_crear"),
    path("social/<int:pk>/gestiones/<int:orden>/", social_views.gestion_caso_editar, name="gestion_caso_editar"),
    path("agenda/", tubo_views.agenda, name="tubo"),
    path("agenda/nuevo/", tubo_views.compromiso_crear, name="compromiso_crear"),
    path("agenda/<int:pk>/", tubo_views.compromiso_detalle, name="compromiso_detalle"),
    path("agenda/<int:pk>/editar/", tubo_views.compromiso_editar, name="compromiso_editar"),
    path("agenda/<int:pk>/evidencia/", tubo_views.compromiso_evidencia, name="compromiso_evidencia"),
    path("agenda/<int:pk>/estado/", tubo_views.compromiso_estado, name="compromiso_estado"),
    path("agenda/<int:pk>/aprobacion/", tubo_views.compromiso_aprobacion, name="compromiso_aprobacion"),
    path("agenda/<int:pk>/reasignar/", tubo_views.compromiso_reasignar, name="compromiso_reasignar"),
    path("semaforo/", semaforo, name="semaforo"),
    path("ajustes/nuevo/", ajustes_views.ajuste_crear, name="ajuste_crear"),
    path("resumen/", resumen, name="resumen"),
    path("resumen/cargos/", resumen_cargos, name="resumen_cargos"),
    path("rezagados/", rezagados, name="rezagados"),
    # Tareas y evidencias
    path("tareas/", mis_tareas, name="mis_tareas"),
    path("tareas/nueva/", crear_tarea, name="crear_tarea"),
    path("tareas/<int:pk>/", detalle_tarea, name="detalle_tarea"),
    path("tareas/<int:pk>/tomar/", tomar_tarea, name="tomar_tarea"),
    path("tareas/<int:pk>/evidencia/", subir_evidencia, name="subir_evidencia"),
    path("tareas/<int:pk>/revisar/", revisar_tarea, name="revisar_tarea"),
    path("tareas/<int:pk>/pasar-al-tubo/", actividades_views.pasar_al_tubo, name="pasar_al_tubo"),
    path("actividades/nueva/", actividades_views.nueva_actividad, name="nueva_actividad"),
    path("cumplimiento/", panel_cumplimiento, name="panel_cumplimiento"),
    # Metas individuales (administrador y coordinador)
    path("metas/", metas_lista, name="metas_lista"),
    path("metas/nueva/", metas_crear, name="metas_crear"),
    path("metas/<int:pk>/", metas_editar, name="metas_editar"),
    path("metas/<int:pk>/eliminar/", metas_eliminar, name="metas_eliminar"),
    # Períodos de medición (administrador y coordinador; reabrir solo administrador)
    path("periodos/", periodos_views.periodos_lista, name="periodos_lista"),
    path("periodos/nuevo/", periodos_views.periodo_crear, name="periodo_crear"),
    path("periodos/<int:pk>/", periodos_views.periodo_detalle, name="periodo_detalle"),
    path("periodos/<int:pk>/editar/", periodos_views.periodo_editar, name="periodo_editar"),
    path("periodos/<int:pk>/cerrar/", periodos_views.periodo_cerrar, name="periodo_cerrar"),
    path("periodos/<int:pk>/reabrir/", periodos_views.periodo_reabrir, name="periodo_reabrir"),
    path("periodos/<int:pk>/excepcion/", periodos_views.periodo_excepcion, name="periodo_excepcion"),
    # Administración de usuarios (solo administrador)
    path("usuarios/", usuarios_lista, name="usuarios_lista"),
    path("usuarios/nuevo/", usuario_crear, name="usuario_crear"),
    path("usuarios/<int:pk>/", usuario_editar, name="usuario_editar"),
    path("usuarios/<int:pk>/clave/", usuario_clave, name="usuario_clave"),
]
