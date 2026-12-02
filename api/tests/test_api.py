import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gestion.models import Cargo, Delegacion, Funcionario, Gestion, Indicador, OrganizacionComunitaria

PASSWORD = "clave-de-prueba-2026"


def fecha_habil():
    """Día hábil de la semana actual que no sea futuro (la API solo acepta la semana abierta)."""
    hoy = timezone.localdate()
    if hoy.weekday() > 4:
        return hoy - timedelta(days=hoy.weekday() - 4)
    return hoy


class BaseAPITest(TestCase):
    def setUp(self):
        cache.clear()  # reinicia los contadores de throttling entre pruebas
        User = get_user_model()
        self.g_admin = Group.objects.create(name="ADMINISTRADOR")
        self.g_delegado = Group.objects.create(name="DELEGADO")
        self.g_funcionario = Group.objects.create(name="FUNCIONARIO")

        self.admin = User.objects.create_user("admin", email="admin@example.cl", password=PASSWORD)
        self.admin.groups.add(self.g_admin)
        self.delegado = User.objects.create_user("delegado", email="delegado@example.cl", password=PASSWORD)
        self.delegado.groups.add(self.g_delegado)
        self.func_user = User.objects.create_user("funcionario", email="func@example.cl", password=PASSWORD)
        self.func_user.groups.add(self.g_funcionario)
        self.otro_user = User.objects.create_user("otro", email="otro@example.cl", password=PASSWORD)
        self.otro_user.groups.add(self.g_funcionario)
        self.sin_rol = User.objects.create_user("sinrol", password=PASSWORD)

        self.cargo = Cargo.objects.create(nombre="Gestión territorial", area="Territorial")
        self.otro_cargo = Cargo.objects.create(nombre="Atención ciudadana")
        self.norte = Delegacion.objects.create(nombre="Delegación Norte")
        self.sur = Delegacion.objects.create(nombre="Delegación Sur")
        self.f_delegado = Funcionario.objects.create(
            usuario=self.delegado, nombre="Delegado Norte", cargo=self.cargo, delegacion=self.norte
        )
        self.f_func = Funcionario.objects.create(
            usuario=self.func_user, nombre="Funcionario Norte", cargo=self.cargo, delegacion=self.norte
        )
        self.f_otro = Funcionario.objects.create(
            usuario=self.otro_user, nombre="Funcionario Sur", cargo=self.cargo, delegacion=self.sur
        )
        self.indicador = Indicador.objects.create(
            nombre="Actividades comunitarias", cargo=self.cargo, ponderador="50.00", meta_trimestral=10, unidad_medida="acciones"
        )
        self.indicador_ajeno = Indicador.objects.create(
            nombre="Orientación", cargo=self.otro_cargo, ponderador="50.00", meta_trimestral=10, unidad_medida="acciones"
        )
        self.organizacion = OrganizacionComunitaria.objects.create(
            nombre="JJVV Las Rosas",
            tipo="funcional",
            delegacion=self.norte,
            domicilio_legal="Av. Secreta 123",
            numero_registro_pj="1234-BIS",
            observaciones_origen="dato interno",
            socios_activos=40,
        )

    def cliente(self, usuario=None):
        client = APIClient()
        if usuario is not None:
            client.force_authenticate(user=usuario)
        return client

    def payload_gestion(self, **extra):
        datos = {
            "tipo": "actividad",
            "accion": "realizacion",
            "fecha": fecha_habil().isoformat(),
            "indicador": self.indicador.pk,
            "titulo": "Reunión con directiva",
            "descripcion": "Coordinación mensual",
            "usuario_nombre": "Pedro Soto",
            "usuario_telefono": "+56 9 1234 5678",
            "usuario_es_delegado": False,
        }
        datos.update(extra)
        return datos


class JWTTests(BaseAPITest):
    def test_flujo_access_y_refresh_token(self):
        client = APIClient()
        respuesta = client.post("/api/token/", {"username": "funcionario", "password": PASSWORD}, format="json")
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["rol"], "FUNCIONARIO")
        self.assertIn("access", datos)
        self.assertIn("refresh", datos)

        client.credentials(HTTP_AUTHORIZATION=f"Bearer {datos['access']}")
        perfil = client.get("/api/me/")
        self.assertEqual(perfil.status_code, 200)
        self.assertEqual(perfil.json()["username"], "funcionario")
        self.assertNotIn("email", json.dumps(perfil.json()))

        client.credentials()
        renovado = client.post("/api/token/refresh/", {"refresh": datos["refresh"]}, format="json")
        self.assertEqual(renovado.status_code, 200)
        self.assertIn("access", renovado.json())
        self.assertNotEqual(renovado.json()["refresh"], datos["refresh"])

        # El refresh anterior fue rotado y queda en lista negra.
        reutilizado = client.post("/api/token/refresh/", {"refresh": datos["refresh"]}, format="json")
        self.assertEqual(reutilizado.status_code, 401)

    def test_credenciales_invalidas_devuelven_401_json(self):
        respuesta = APIClient().post("/api/token/", {"username": "admin", "password": "incorrecta"}, format="json")
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta.json()["error"], "no_autenticado")
        self.assertIn("mensaje", respuesta.json())

    def test_usuario_sin_rol_no_obtiene_token(self):
        respuesta = APIClient().post("/api/token/", {"username": "sinrol", "password": PASSWORD}, format="json")
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()["error"], "prohibido")

    def test_endpoints_protegidos_exigen_token(self):
        for ruta in ("/api/cargos/", "/api/funcionarios/", "/api/organizaciones/", "/api/gestiones/", "/api/me/"):
            with self.subTest(ruta=ruta):
                respuesta = APIClient().get(ruta)
                self.assertEqual(respuesta.status_code, 401)
                self.assertEqual(respuesta["Content-Type"], "application/json")
                self.assertEqual(respuesta.json()["error"], "no_autenticado")

    def test_token_invalido_devuelve_401(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer token-falso")
        self.assertEqual(client.get("/api/cargos/").status_code, 401)

    def test_usuario_sin_rol_es_rechazado_en_endpoints(self):
        respuesta = self.cliente(self.sin_rol).get("/api/cargos/")
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()["error"], "prohibido")

    def test_logout_invalida_el_refresh_token(self):
        client = APIClient()
        datos = client.post("/api/token/", {"username": "admin", "password": PASSWORD}, format="json").json()
        self.assertEqual(client.post("/api/token/blacklist/", {"refresh": datos["refresh"]}, format="json").status_code, 200)
        self.assertEqual(client.post("/api/token/refresh/", {"refresh": datos["refresh"]}, format="json").status_code, 401)


class CatalogosTests(BaseAPITest):
    def test_admin_crud_completo_con_baja_logica(self):
        admin = self.cliente(self.admin)
        creado = admin.post("/api/cargos/", {"nombre": "Nuevo cargo", "area": "Prueba"}, format="json")
        self.assertEqual(creado.status_code, 201)
        pk = creado.json()["id"]

        self.assertEqual(admin.get(f"/api/cargos/{pk}/").status_code, 200)
        reemplazo = admin.put(f"/api/cargos/{pk}/", {"nombre": "Cargo editado", "area": "Otra"}, format="json")
        self.assertEqual(reemplazo.status_code, 200)
        self.assertEqual(reemplazo.json()["nombre"], "Cargo editado")
        parcial = admin.patch(f"/api/cargos/{pk}/", {"area": "Solo área"}, format="json")
        self.assertEqual(parcial.json()["area"], "Solo área")

        self.assertEqual(admin.delete(f"/api/cargos/{pk}/").status_code, 204)
        self.assertFalse(Cargo.objects.get(pk=pk).activo)  # baja lógica, el registro se conserva
        self.assertEqual(admin.get(f"/api/cargos/{pk}/").status_code, 200)

    def test_datos_invalidos_devuelven_400_descriptivo(self):
        respuesta = self.cliente(self.admin).post(
            "/api/indicadores/",
            {"nombre": "X", "cargo": self.cargo.pk, "ponderador": "150", "meta_trimestral": 0, "unidad_medida": "u"},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 400)
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo["error"], "validacion")
        self.assertIn("ponderador", cuerpo["detalle"])
        self.assertIn("meta_trimestral", cuerpo["detalle"])

    def test_nombre_duplicado_devuelve_400(self):
        respuesta = self.cliente(self.admin).post("/api/cargos/", {"nombre": "Gestión territorial"}, format="json")
        self.assertEqual(respuesta.status_code, 400)

    def test_indicador_duplicado_en_cargo_devuelve_400(self):
        respuesta = self.cliente(self.admin).post(
            "/api/indicadores/",
            {"nombre": "Actividades comunitarias", "cargo": self.cargo.pk, "ponderador": "10", "meta_trimestral": 1, "unidad_medida": "u"},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("nombre", respuesta.json()["detalle"])

    def test_json_malformado_devuelve_400(self):
        respuesta = self.cliente(self.admin).post("/api/cargos/", "{no es json", content_type="application/json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"], "json_invalido")

    def test_no_admin_no_puede_escribir(self):
        for usuario in (self.delegado, self.func_user):
            with self.subTest(usuario=usuario.username):
                cliente = self.cliente(usuario)
                respuesta = cliente.post("/api/cargos/", {"nombre": "Intruso"}, format="json")
                self.assertEqual(respuesta.status_code, 403)
                self.assertEqual(respuesta.json()["error"], "prohibido")
                self.assertEqual(cliente.delete(f"/api/cargos/{self.cargo.pk}/").status_code, 403)
        self.assertTrue(Cargo.objects.get(pk=self.cargo.pk).activo)

    def test_no_admin_solo_ve_registros_activos(self):
        Cargo.objects.create(nombre="Cargo inactivo", activo=False)
        publico = self.cliente(self.func_user).get("/api/cargos/").json()["results"]
        self.assertNotIn("Cargo inactivo", [c["nombre"] for c in publico])
        admin = self.cliente(self.admin).get("/api/cargos/").json()["results"]
        self.assertIn("Cargo inactivo", [c["nombre"] for c in admin])

    def test_recurso_inexistente_devuelve_404_json(self):
        respuesta = self.cliente(self.admin).get("/api/cargos/99999/")
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()["error"], "no_encontrado")

    def test_ruta_inexistente_devuelve_404_json(self):
        respuesta = self.client.get("/api/no-existe/")
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()["error"], "no_encontrado")

    def test_metodo_no_permitido_devuelve_405_json(self):
        respuesta = self.cliente(self.admin).put("/api/cargos/", {}, format="json")
        self.assertEqual(respuesta.status_code, 405)
        self.assertEqual(respuesta.json()["error"], "metodo_no_permitido")

    def test_filtro_entero_invalido_devuelve_400(self):
        respuesta = self.cliente(self.admin).get("/api/indicadores/?cargo=abc")
        self.assertEqual(respuesta.status_code, 400)


class DatosSensiblesTests(BaseAPITest):
    def test_funcionarios_admin_ve_cuenta_y_correo(self):
        resultados = self.cliente(self.admin).get("/api/funcionarios/").json()["results"]
        self.assertEqual(len(resultados), 3)
        self.assertIn("usuario_email", resultados[0])
        self.assertIn("usuario_username", resultados[0])

    def test_funcionarios_usuario_no_ve_correo_ni_cuenta(self):
        resultados = self.cliente(self.func_user).get("/api/funcionarios/").json()["results"]
        self.assertEqual([r["nombre"] for r in resultados], ["Funcionario Norte"])  # solo él mismo
        texto = json.dumps(resultados)
        for prohibido in ("usuario_email", "usuario_username", "func@example.cl", "usuario"):
            self.assertNotIn(prohibido, texto)

    def test_delegado_ve_solo_su_delegacion_sin_datos_sensibles(self):
        resultados = self.cliente(self.delegado).get("/api/funcionarios/").json()["results"]
        self.assertEqual({r["nombre"] for r in resultados}, {"Delegado Norte", "Funcionario Norte"})
        self.assertNotIn("@example.cl", json.dumps(resultados))

    def test_organizacion_campos_sensibles_solo_para_admin(self):
        admin = self.cliente(self.admin).get(f"/api/organizaciones/{self.organizacion.pk}/").json()
        self.assertEqual(admin["domicilio_legal"], "Av. Secreta 123")
        self.assertEqual(admin["numero_registro_pj"], "1234-BIS")

        usuario = self.cliente(self.func_user).get(f"/api/organizaciones/{self.organizacion.pk}/").json()
        for campo in ("domicilio_legal", "numero_registro_pj", "observaciones_origen", "numero_registro_directiva"):
            self.assertNotIn(campo, usuario)
        self.assertEqual(usuario["nombre"], "JJVV Las Rosas")

    def test_busqueda_no_filtra_por_campos_sensibles(self):
        resultados = self.cliente(self.func_user).get("/api/organizaciones/?q=Secreta").json()["results"]
        self.assertEqual(resultados, [])
        resultados_admin = self.cliente(self.admin).get("/api/organizaciones/?q=Secreta").json()["results"]
        self.assertEqual(len(resultados_admin), 1)

    def test_usuario_no_puede_modificar_organizaciones(self):
        respuesta = self.cliente(self.func_user).patch(
            f"/api/organizaciones/{self.organizacion.pk}/", {"domicilio_legal": "Hackeado"}, format="json"
        )
        self.assertEqual(respuesta.status_code, 403)
        self.organizacion.refresh_from_db()
        self.assertEqual(self.organizacion.domicilio_legal, "Av. Secreta 123")

    def test_organizacion_duplicada_devuelve_400(self):
        respuesta = self.cliente(self.admin).post(
            "/api/organizaciones/",
            {"nombre": "JJVV Las Rosas", "tipo": "funcional", "delegacion": self.norte.pk},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 400)

    def test_fecha_futura_de_constitucion_rechazada(self):
        manana = (timezone.localdate() + timedelta(days=2)).isoformat()
        respuesta = self.cliente(self.admin).post(
            "/api/organizaciones/",
            {"nombre": "Nueva", "tipo": "comite", "fecha_constitucion": manana},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha_constitucion", respuesta.json()["detalle"])


class GestionTests(BaseAPITest):
    def test_funcionario_registra_gestion_sin_exponer_datos_personales(self):
        respuesta = self.cliente(self.func_user).post("/api/gestiones/", self.payload_gestion(), format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        cuerpo = respuesta.json()
        self.assertNotIn("usuario_telefono", cuerpo)
        self.assertNotIn("usuario_nombre", cuerpo)
        self.assertTrue(cuerpo["contabilizable"])
        gestion = Gestion.objects.get(pk=cuerpo["id"])
        self.assertEqual(gestion.funcionario, self.f_func)  # el responsable es el usuario autenticado
        self.assertEqual(gestion.creado_por, self.func_user)
        self.assertEqual(gestion.usuario_telefono, "+56 9 1234 5678")  # se guardó, pero no se devuelve

    def test_funcionario_no_puede_suplantar_a_otro(self):
        respuesta = self.cliente(self.func_user).post(
            "/api/gestiones/", self.payload_gestion(funcionario=self.f_otro.pk), format="json"
        )
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(Gestion.objects.get(pk=respuesta.json()["id"]).funcionario, self.f_func)

    def test_admin_ve_telefono_y_nombre(self):
        self.cliente(self.func_user).post("/api/gestiones/", self.payload_gestion(), format="json")
        lista = self.cliente(self.admin).get("/api/gestiones/").json()["results"]
        self.assertEqual(lista[0]["usuario_telefono"], "+56 9 1234 5678")
        self.assertEqual(lista[0]["usuario_nombre"], "Pedro Soto")

    def test_admin_crea_gestion_para_un_funcionario(self):
        respuesta = self.cliente(self.admin).post(
            "/api/gestiones/", self.payload_gestion(funcionario=self.f_func.pk), format="json"
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(Gestion.objects.get(pk=respuesta.json()["id"]).creado_por, self.admin)

    def test_admin_debe_indicar_funcionario(self):
        respuesta = self.cliente(self.admin).post("/api/gestiones/", self.payload_gestion(), format="json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("funcionario", respuesta.json()["detalle"])

    def test_semana_cerrada_es_rechazada(self):
        antigua = (timezone.localdate() - timedelta(days=21)).isoformat()
        respuesta = self.cliente(self.func_user).post("/api/gestiones/", self.payload_gestion(fecha=antigua), format="json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha", respuesta.json()["detalle"])

    def test_indicador_de_otro_cargo_es_rechazado(self):
        respuesta = self.cliente(self.func_user).post(
            "/api/gestiones/", self.payload_gestion(indicador=self.indicador_ajeno.pk), format="json"
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("indicador", respuesta.json()["detalle"])

    def test_organizacion_de_otra_delegacion_es_rechazada(self):
        ajena = OrganizacionComunitaria.objects.create(nombre="Club Sur", tipo="deportiva", delegacion=self.sur)
        respuesta = self.cliente(self.func_user).post(
            "/api/gestiones/", self.payload_gestion(organizacion=ajena.pk), format="json"
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("organizacion", respuesta.json()["detalle"])

    def test_telefono_invalido_es_rechazado(self):
        respuesta = self.cliente(self.func_user).post(
            "/api/gestiones/", self.payload_gestion(usuario_telefono="abc<script>"), format="json"
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("usuario_telefono", respuesta.json()["detalle"])

    def test_maximo_siete_gestiones_por_dia(self):
        cliente = self.cliente(self.func_user)
        for numero in range(7):
            ok = cliente.post("/api/gestiones/", self.payload_gestion(titulo=f"Gestión {numero}"), format="json")
            self.assertEqual(ok.status_code, 201, ok.content)
        octava = cliente.post("/api/gestiones/", self.payload_gestion(titulo="Octava"), format="json")
        self.assertEqual(octava.status_code, 400)
        self.assertIn("fecha", octava.json()["detalle"])

    def test_usuario_delegado_se_registra_como_otra_gestion_sin_avance(self):
        respuesta = self.cliente(self.func_user).post(
            "/api/gestiones/", self.payload_gestion(usuario_es_delegado=True), format="json"
        )
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["tipo"], "otra")
        self.assertFalse(respuesta.json()["contabilizable"])

    def test_alcance_de_lectura_por_rol(self):
        Gestion.objects.create(
            funcionario=self.f_func, indicador=self.indicador, tipo="actividad", accion="realizacion",
            fecha=fecha_habil(), titulo="Propia", creado_por=self.func_user,
        )
        Gestion.objects.create(
            funcionario=self.f_otro, indicador=self.indicador, tipo="actividad", accion="realizacion",
            fecha=fecha_habil(), titulo="Otra delegación", creado_por=self.otro_user,
        )
        titulos = lambda usuario: {g["titulo"] for g in self.cliente(usuario).get("/api/gestiones/").json()["results"]}
        self.assertEqual(titulos(self.func_user), {"Propia"})
        self.assertEqual(titulos(self.delegado), {"Propia"})  # delegación Norte
        self.assertEqual(titulos(self.admin), {"Propia", "Otra delegación"})

    def test_no_se_puede_ver_gestion_ajena(self):
        ajena = Gestion.objects.create(
            funcionario=self.f_otro, tipo="otra", accion="realizacion", fecha=fecha_habil(),
            titulo="Ajena", creado_por=self.otro_user,
        )
        self.assertEqual(self.cliente(self.func_user).get(f"/api/gestiones/{ajena.pk}/").status_code, 404)

    def test_autor_modifica_y_elimina_su_gestion(self):
        cliente = self.cliente(self.func_user)
        pk = cliente.post("/api/gestiones/", self.payload_gestion(), format="json").json()["id"]
        editado = cliente.patch(f"/api/gestiones/{pk}/", {"titulo": "Título corregido"}, format="json")
        self.assertEqual(editado.status_code, 200, editado.content)
        self.assertEqual(editado.json()["titulo"], "Título corregido")
        self.assertEqual(cliente.delete(f"/api/gestiones/{pk}/").status_code, 204)
        self.assertFalse(Gestion.objects.filter(pk=pk).exists())

    def test_delegado_no_modifica_gestion_de_su_equipo(self):
        gestion = Gestion.objects.create(
            funcionario=self.f_func, tipo="otra", accion="realizacion", fecha=fecha_habil(),
            titulo="Del equipo", creado_por=self.func_user,
        )
        respuesta = self.cliente(self.delegado).patch(f"/api/gestiones/{gestion.pk}/", {"titulo": "X"}, format="json")
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.cliente(self.delegado).delete(f"/api/gestiones/{gestion.pk}/").status_code, 403)

    def test_autor_no_modifica_gestion_de_semana_cerrada(self):
        gestion = Gestion.objects.create(
            funcionario=self.f_func, tipo="otra", accion="realizacion",
            fecha=timezone.localdate() - timedelta(days=30), titulo="Antigua", creado_por=self.func_user,
        )
        respuesta = self.cliente(self.func_user).patch(f"/api/gestiones/{gestion.pk}/", {"titulo": "X"}, format="json")
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.cliente(self.admin).patch(f"/api/gestiones/{gestion.pk}/", {"titulo": "Corregida"}, format="json").status_code, 200)

    def test_cuenta_sin_perfil_de_funcionario_no_puede_registrar(self):
        User = get_user_model()
        huerfano = User.objects.create_user("huerfano", password=PASSWORD)
        huerfano.groups.add(self.g_funcionario)
        respuesta = self.cliente(huerfano).post("/api/gestiones/", self.payload_gestion(), format="json")
        self.assertEqual(respuesta.status_code, 403)

    def test_filtros_de_fecha_invalidos(self):
        respuesta = self.cliente(self.admin).get("/api/gestiones/?desde=ayer")
        self.assertEqual(respuesta.status_code, 400)


class DocumentacionTests(BaseAPITest):
    def test_esquema_openapi_incluye_jwt_y_endpoints(self):
        respuesta = self.client.get("/api/schema/?format=json")
        self.assertEqual(respuesta.status_code, 200)
        esquema = json.loads(respuesta.content)
        self.assertIn("jwtAuth", esquema["components"]["securitySchemes"])
        self.assertEqual(esquema["components"]["securitySchemes"]["jwtAuth"]["scheme"], "bearer")
        for ruta in ("/api/token/", "/api/token/refresh/", "/api/funcionarios/", "/api/organizaciones/", "/api/gestiones/"):
            self.assertIn(ruta, esquema["paths"])

    def test_swagger_ui_esta_disponible(self):
        respuesta = self.client.get("/api/docs/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"swagger", respuesta.content.lower())
