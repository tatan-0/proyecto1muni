# API RESTful del SGR

Base: `http://<IP_o_DNS_EC2>/api/` · Documentación interactiva: **`/api/docs/`** (Swagger UI) · Esquema: `/api/schema/` · ReDoc: `/api/redoc/`

Todas las respuestas son JSON. Autenticación: **JWT (SimpleJWT)** con cabecera `Authorization: Bearer <access_token>`.

## Autenticación JWT

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/api/token/` | Entrega `access`, `refresh` y `rol` a partir de usuario y contraseña (10 intentos/min). |
| POST | `/api/token/refresh/` | Renueva el access token. Con rotación activa entrega también un refresh nuevo e invalida el anterior. |
| POST | `/api/token/verify/` | Verifica un token. |
| POST | `/api/token/blacklist/` | Cierra sesión: invalida el refresh token. |
| GET | `/api/me/` | Endpoint protegido de ejemplo: usuario, rol y perfil público. |

Vida de los tokens: access 15 min, refresh 1 día (configurable con `JWT_ACCESS_MINUTES` y `JWT_REFRESH_DAYS`).

```bash
curl -X POST http://IP/api/token/ -H "Content-Type: application/json" \
     -d '{"username":"api_admin","password":"..."}'
curl http://IP/api/me/ -H "Authorization: Bearer <access>"
```

**En Swagger:** `POST /api/token/` → copiar `access` → botón **Authorize** → pegar el token (sin escribir "Bearer") → *Authorize*.

## Recursos

| Recurso | Ruta | Mantenedor / transacción | Escritura |
|---|---|---|---|
| Funcionarios | `/api/funcionarios/` | **Mantenedor N°1** | Solo ADMINISTRADOR |
| Organizaciones comunitarias | `/api/organizaciones/` | **Mantenedor N°2** | Solo ADMINISTRADOR |
| Gestiones | `/api/gestiones/` | **Transacción del negocio** (involucra funcionarios, indicadores y organizaciones) | Según rol (ver abajo) |
| Delegaciones, Cargos, Indicadores, Servicios | `/api/delegaciones/`, `/api/cargos/`, `/api/indicadores/`, `/api/servicios/` | Catálogos de apoyo | Solo ADMINISTRADOR |

Cada recurso implementa `GET` (lista y detalle), `POST`, `PUT`, `PATCH` y `DELETE`. Las listas están paginadas (`?page=`, `?page_size=` máx. 100) y admiten `?q=` y filtros documentados en Swagger.

`DELETE` en catálogos y mantenedores realiza **baja lógica** (`activo=false`), igual que la aplicación web, para no romper el historial (las relaciones usan `PROTECT`). `DELETE` en gestiones elimina definitivamente.

## Roles y datos sensibles

| | ADMINISTRADOR | DELEGADO | FUNCIONARIO |
|---|---|---|---|
| Catálogos y mantenedores | CRUD completo, ve registros inactivos | Solo lectura de registros activos | Solo lectura de registros activos |
| Funcionarios visibles | Todos | Los de su delegación | Solo él mismo |
| Gestiones visibles | Todas | Las de su delegación | Solo las propias |
| Crear gestión | Para cualquier funcionario activo | Propia | Propia |
| Modificar/eliminar gestión | Siempre | Solo si es autor y la semana sigue abierta | Solo si es autor y la semana sigue abierta |

Campos que **solo ve el Administrador** (serializers diferenciados):

| Recurso | Campos protegidos |
|---|---|
| Funcionario | `usuario`, `usuario_username`, `usuario_email` |
| Organización | `domicilio_legal`, `numero_registro_pj`, `fecha_inscripcion_registro`, `numero_registro_directiva`, `observaciones_origen` |
| Gestión | `usuario_nombre`, `usuario_telefono`, `creado_por`, `creado_por_username` (los demás roles pueden enviarlos al registrar, pero **nunca se devuelven**) |

La búsqueda `?q=` también respeta el rol: un usuario no puede deducir valores de campos protegidos buscando en ellos.

## Reglas de validación (transacción de gestiones)

Son las mismas del formulario web: semana abierta (la anterior cierra el lunes), indicador del mismo cargo del funcionario, organización de su delegación, máximo 7 gestiones por funcionario y día, teléfono con formato válido y, si el usuario atendido es delegado, la gestión se registra como "otra" sin avance. El registro corre dentro de `transaction.atomic()` bloqueando la fila del funcionario para respetar el tope diario con solicitudes simultáneas.

## Formato de errores

```json
{
  "status": 400,
  "error": "validacion",
  "mensaje": "Los datos enviados no son válidos.",
  "detalle": {"fecha": ["Solo se puede ingresar la semana actual; la semana anterior cierra el lunes."]}
}
```

| Código | `error` | Cuándo |
|---|---|---|
| 200 / 201 / 204 | — | Lectura o modificación OK / creación / eliminación |
| 400 | `validacion`, `json_invalido` | Datos inválidos o JSON mal formado |
| 401 | `no_autenticado` | Token ausente, inválido o expirado; credenciales incorrectas |
| 403 | `prohibido` | Sin rol o sin permiso para la operación |
| 404 | `no_encontrado` | No existe o está fuera de tu alcance |
| 405 | `metodo_no_permitido` | Método HTTP no soportado |
| 409 | `conflicto` | Conflicto de integridad |
| 429 | `limite_excedido` | Demasiadas solicitudes |
| 500 | `error_interno` | Error inesperado (sin detalles internos; se registra en el log) |

## Cuentas de demostración

```bash
export API_DEMO_PASSWORD='una-clave-larga-de-12+'
python manage.py load_demo_data
python manage.py crear_usuarios_api     # api_admin, api_delegado, api_funcionario
```
