from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.routers import SimpleRouter

from api import views

app_name = "api"

router = SimpleRouter()
router.register("delegaciones", views.DelegacionViewSet, basename="delegacion")
router.register("cargos", views.CargoViewSet, basename="cargo")
router.register("funcionarios", views.FuncionarioViewSet, basename="funcionario")
router.register("indicadores", views.IndicadorViewSet, basename="indicador")
router.register("servicios", views.ServicioViewSet, basename="servicio")
router.register("organizaciones", views.OrganizacionViewSet, basename="organizacion")
router.register("gestiones", views.GestionViewSet, basename="gestion")

urlpatterns = [
    # Autenticación JWT (SimpleJWT)
    path("token/", views.SGRTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", views.SGRTokenRefreshView.as_view(), name="token_refresh"),
    path("token/verify/", views.SGRTokenVerifyView.as_view(), name="token_verify"),
    path("token/blacklist/", views.SGRTokenBlacklistView.as_view(), name="token_blacklist"),
    path("me/", views.MeView.as_view(), name="me"),
    # Documentación OpenAPI / Swagger
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="swagger-ui"),
    path("redoc/", SpectacularRedocView.as_view(url_name="api:schema"), name="redoc"),
    *router.urls,
]
